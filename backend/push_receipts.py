"""Expo's delivery reports ("receipts") for the push notifications sent (backend/push.py).

Expo answers a push at once with a ticket: accepted or not. Whether Apple or Google then
delivered it comes later, in a receipt. Each accepted push's ticket id is kept in
wasl_push_tickets (migration 0060); about once a minute, check_receipts reads the receipts
of those sent 15 minutes ago or more (up to 1,000 at a time), then:
  - a phone whose app is gone ("DeviceNotRegistered") is removed;
  - any other failure (such as "InvalidCredentials": Apple's or Google's keys in the Expo
    account are wrong or expired) is logged with how many, as push_not_delivered;
  - a receipt not ready yet is asked for again 15 minutes later, until Expo no longer keeps
    it (about a day).

Nothing here logs a push token or a customer's details.
"""

import json
import urllib.error
import urllib.request
from collections import Counter

from backend.database import open_database
from backend.observability import log_event, logger

EXPO_RECEIPTS_URL = "https://exp.host/--/api/v2/push/getReceipts"
TIMEOUT_SECONDS = 10
# Expo answers for at most 1,000 tickets at a time.
MOST_TICKETS = 1000
# Receipts are usually ready within 15 minutes; Expo keeps them about a day.
WAIT_MINUTES = 15
KEEP_HOURS = 24


def remember_tickets(batch: list[dict], tickets: list) -> None:
    """Keep the ticket id of each message Expo accepted, to read its receipt later."""
    accepted = [
        (ticket["id"], sent["to"])
        for sent, ticket in zip(batch, tickets, strict=False)
        if isinstance(ticket, dict)
        and ticket.get("status") == "ok"
        and isinstance(ticket.get("id"), str)
        and 0 < len(ticket["id"]) <= 100
    ]
    if not accepted:
        return
    try:
        with open_database() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO wasl_push_tickets (id, token)
                    SELECT * FROM unnest(%s::text[], %s::text[])
                    ON CONFLICT DO NOTHING
                    """,
                    ([ticket for ticket, _ in accepted], [token for _, token in accepted]),
                )
    except Exception:
        # The pushes went out anyway; only their delivery report is missed.
        logger.exception("Push tickets not kept", extra={"fields": {"event": "push_failed"}})


def check_receipts(headers: dict, forget_devices) -> None:
    """Read the receipts that are due (see the module's notes). `forget_devices(tokens)`
    removes phones whose app is gone."""
    with open_database() as connection:
        with connection.cursor() as cursor:
            # Taken off the list while being read, so two copies of the API can't both
            # read them; put back below when not answered yet.
            cursor.execute(
                """
                DELETE FROM wasl_push_tickets
                WHERE id IN (
                    SELECT id FROM wasl_push_tickets
                    WHERE check_after <= now()
                    ORDER BY check_after
                    LIMIT %s
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING id, token, sent_at
                """,
                (MOST_TICKETS,),
            )
            due = cursor.fetchall()
    if not due:
        return
    try:
        receipts = fetch_receipts([ticket for ticket, _, _ in due], headers)
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        logger.warning(
            "Push delivery reports not read",
            extra={"fields": {"event": "push_failed", "error": type(error).__name__}},
        )
        put_back(due)
        return

    delivered, gone, problems, not_ready = 0, set(), Counter(), []
    for ticket, token, sent_at in due:
        receipt = receipts.get(ticket)
        if not isinstance(receipt, dict):
            not_ready.append((ticket, token, sent_at))
        elif receipt.get("status") == "ok":
            delivered += 1
        else:
            reason = (receipt.get("details") or {}).get("error") or "unknown"
            if reason == "DeviceNotRegistered":
                gone.add(token)
            else:
                problems[str(reason)[:40]] += 1
    if gone:
        forget_devices(sorted(gone))
    put_back(not_ready)
    log_event(
        "push_receipts_read",
        "Push delivery reports read",
        delivered=delivered,
        removedPhones=len(gone),
        failed=sum(problems.values()),
        notReady=len(not_ready),
    )
    if problems:
        logger.warning(
            "Push notifications not delivered",
            extra={"fields": {"event": "push_not_delivered", "reasons": dict(problems)}},
        )


def fetch_receipts(ticket_ids: list[str], headers: dict) -> dict:
    """Expo's receipts for these tickets: {ticket id: receipt}; a ticket missing from it
    isn't ready yet (or no longer kept)."""
    request = urllib.request.Request(
        EXPO_RECEIPTS_URL,
        data=json.dumps({"ids": ticket_ids}).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        answer = json.loads(response.read())
    receipts = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(receipts, dict):
        raise ValueError("No receipts in Expo's answer.")
    return receipts


def put_back(tickets: list[tuple]) -> None:
    """Ask again for these tickets' receipts in 15 minutes, while Expo still keeps them."""
    if not tickets:
        return
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO wasl_push_tickets (id, token, sent_at, check_after)
                SELECT t.id, t.token, t.sent_at, now() + make_interval(mins => %s)
                FROM unnest(%s::text[], %s::text[], %s::timestamptz[]) AS t (id, token, sent_at)
                WHERE t.sent_at > now() - make_interval(hours => %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    WAIT_MINUTES,
                    [ticket for ticket, _, _ in tickets],
                    [token for _, token, _ in tickets],
                    [sent_at for _, _, sent_at in tickets],
                    KEEP_HOURS,
                ),
            )

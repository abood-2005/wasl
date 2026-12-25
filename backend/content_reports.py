"""Reporting in the app: a review, or an answer of the shopping assistant. The app stores
require it. The admin sees the reports on the Comments page (backend/admin_rating_comments.py
and the routes at the end here), and an alert is emailed (backend/security_watch.py).

POST   /api/customer/reviews/report     {productId, reviewId, reason, hidePerson}
                                        Also for guests, except hidePerson: from then on this
                                        customer sees no review of the person who wrote it.
DELETE /api/customer/hidden-reviewers   Shows the people this customer hid again.
POST   /api/customer/ai/report          {reason, question, answer}: signed in, like the chat.
GET    /api/admin/answer-reports        The assistant's reported answers still open.
POST   /api/admin/answer-reports/{id}/close

Everyone gets the same answer whoever wrote the review: who that is, is never sent. Reports
are deleted after KEEP_DAYS.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.admin_activity import record_mooda_activity
from backend.auth import require_admin
from backend.customer_auth import require_customer
from backend.customer_push import optional_customer
from backend.customer_reviews import store_of
from backend.database import open_database
from backend.login_limits import address_key, client_ip
from backend.observability import log_event
from backend.security_watch import note_report, send_alerts

router = APIRouter(tags=["customer"])

KEEP_DAYS = 90
# Reports in 24 hours: from one address, and of assistant answers from one customer.
REVIEWS_PER_ADDRESS = 30
ANSWERS_PER_CUSTOMER = 20
# Open reports kept for one review; more say nothing new.
REPORTS_PER_REVIEW = 50
SHOWN = 100

NO_REVIEW = "This review is no longer shown."
TOO_MANY = "You've sent many reports today. Try again tomorrow."
SIGN_IN_TO_HIDE = "Sign in to hide a person's reviews."

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ReviewReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    productId: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    reviewId: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    reason: Literal["offensive", "photo", "private", "spam", "other"]
    hidePerson: bool = False


class AnswerReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["offensive", "unsafe", "wrong", "other"]
    question: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    answer: Annotated[Text, StringConstraints(max_length=8000)]


def forget_old_reports(cursor) -> None:
    for table in ("wasl_review_reports", "wasl_answer_reports"):
        cursor.execute(
            f"DELETE FROM {table} WHERE at < now() - make_interval(days => %s)", (KEEP_DAYS,)
        )


@router.post("/api/customer/reviews/report")
def report_review(
    request: ReviewReport,
    http_request: Request,
    customer: Annotated[dict | None, Depends(optional_customer)] = None,
):
    if request.hidePerson and customer is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_TO_HIDE)
    customer_id = customer["id"] if customer else None
    address = address_key(client_ip(http_request))[:64]
    alerts: list = []
    with open_database() as connection:
        with connection.cursor() as cursor:
            store_id = store_of(cursor, request.productId)
            cursor.execute(
                """
                SELECT o.customer_id
                FROM wasl_product_reviews AS r
                JOIN wasl_orders AS o
                  ON o.store_id = r.store_id AND o.reference = r.order_reference
                WHERE r.store_id = %s AND r.product_id = %s AND r.order_reference = %s
                  AND o.deleted_at IS NULL
                """,
                (store_id, request.productId, request.reviewId),
            )
            row = cursor.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail=NO_REVIEW)
            writer = row[0]
            cursor.execute(
                "SELECT count(*) FROM wasl_review_reports"
                " WHERE address = %s AND at > now() - interval '1 day'",
                (address,),
            )
            if cursor.fetchone()[0] >= REVIEWS_PER_ADDRESS:
                raise HTTPException(status_code=429, detail=TOO_MANY)
            forget_old_reports(cursor)
            # How many open reports it has, and whether this person sent one of them: the
            # same customer, or a guest at the same address.
            cursor.execute(
                """
                SELECT count(*),
                       count(*) FILTER (WHERE customer_id IS NOT DISTINCT FROM %s::text
                                          AND (customer_id IS NOT NULL OR address = %s))
                FROM wasl_review_reports
                WHERE store_id = %s AND order_reference = %s AND closed_at IS NULL
                """,
                (customer_id, address, store_id, request.reviewId),
            )
            already, own = cursor.fetchone()
            if not own and already < REPORTS_PER_REVIEW:
                cursor.execute(
                    """
                    INSERT INTO wasl_review_reports
                        (store_id, order_reference, product_id, reason, customer_id, address)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        store_id,
                        request.reviewId,
                        request.productId,
                        request.reason,
                        customer_id,
                        address,
                    ),
                )
                if already == 0:
                    alerts = note_report(cursor, "review")
            # Not for a review whose writer deleted their account, or the customer's own.
            hidden = bool(request.hidePerson and writer and writer != customer_id)
            if hidden:
                cursor.execute(
                    """
                    INSERT INTO wasl_hidden_reviewers (customer_id, hidden_id) VALUES (%s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (customer_id, writer),
                )
    send_alerts(alerts)
    log_event("review_reported", "A review was reported", reportReason=request.reason)
    return {"personHidden": hidden}


@router.delete("/api/customer/hidden-reviewers", status_code=status.HTTP_204_NO_CONTENT)
def show_hidden_people(customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM wasl_hidden_reviewers WHERE customer_id = %s", (customer["id"],)
            )


@router.post("/api/customer/ai/report", status_code=status.HTTP_204_NO_CONTENT)
def report_answer(request: AnswerReport, customer: dict = Depends(require_customer)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM wasl_answer_reports"
                " WHERE customer_id = %s AND at > now() - interval '1 day'",
                (customer["id"],),
            )
            if cursor.fetchone()[0] >= ANSWERS_PER_CUSTOMER:
                raise HTTPException(status_code=429, detail=TOO_MANY)
            forget_old_reports(cursor)
            cursor.execute(
                """
                INSERT INTO wasl_answer_reports (customer_id, reason, question, answer)
                VALUES (%s, %s, %s, %s)
                """,
                (customer["id"], request.reason, request.question, request.answer),
            )
            alerts = note_report(cursor, "answer")
    send_alerts(alerts)
    log_event("ai_answer_reported", "An AI answer was reported", reportReason=request.reason)


@router.get("/api/admin/answer-reports", tags=["admin"])
def list_answer_reports(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            forget_old_reports(cursor)
            cursor.execute(
                """
                SELECT id, at, reason, question, answer FROM wasl_answer_reports
                WHERE closed_at IS NULL ORDER BY at DESC, id DESC LIMIT %s
                """,
                (SHOWN,),
            )
            rows = cursor.fetchall()
    return {
        "items": [
            {
                "id": report_id,
                "at": at.isoformat(),
                "reason": reason,
                "question": question,
                "answer": answer,
            }
            for report_id, at, reason, question, answer in rows
        ]
    }


@router.post(
    "/api/admin/answer-reports/{report_id}/close",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["admin"],
)
def close_answer_report(report_id: int, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_answer_reports SET closed_at = now(), closed_by = %s
                WHERE id = %s AND closed_at IS NULL RETURNING id
                """,
                (admin, report_id),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="This report is already closed.")
            record_mooda_activity(
                cursor, admin, "Assistant answer report closed", f"Report {report_id}"
            )

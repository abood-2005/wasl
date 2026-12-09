"""Email addresses no mail can reach: example.com, example.org and example.net (kept for
examples), and the .example, .test, .invalid, .localhost and .local endings (RFC 2606 and
6761). Resend refuses an email with any of them among its recipients (422, "Invalid `to`
field"), so one such address on a store's account used to stop the whole store's email.

New store accounts can't use them (backend/admin_stores.py), and store emails skip them
(backend/order_reminders.py, store_recipients). For a test account, use a real inbox, or
Resend's test address delivered@resend.dev.
"""

RESERVED_DOMAINS = ("example.com", "example.org", "example.net")
RESERVED_ENDINGS = ("example", "test", "invalid", "localhost", "local")
NOT_DELIVERABLE = (
    "Use a real email address: example.com, .test and similar addresses can't receive email."
)


def undeliverable(email: str) -> bool:
    """Whether the address is on a domain no mail can reach (see the module's notes)."""
    domain = email.rpartition("@")[2].strip().lower().rstrip(".")
    if not domain:
        return True
    if any(domain == reserved or domain.endswith("." + reserved) for reserved in RESERVED_DOMAINS):
        return True
    return domain.rpartition(".")[2] in RESERVED_ENDINGS

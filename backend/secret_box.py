"""Two-step sign-in keys, encrypted in the database.

The key an authenticator app shares with Wasl (totp_secret, totp_pending_secret) makes
sign-in codes, so it is never saved as it is: it is encrypted (AES-256-GCM) with the
TWO_FACTOR_KEY Railway variable, which is not in the database. A copy of the database
alone can't make codes.

TWO_FACTOR_KEY is 32 random bytes in base64, made once per environment with:
    python -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
Keep it safe and never change it: with another key the saved keys can't be read, and
everyone with two-step sign-in can't sign in until it is reset for them.

Saved form: "v1:" then base64 of a random 12-byte nonce followed by the encrypted key.
"""

import base64
import binascii
import hashlib
import hmac
import os
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "v1:"
# Ties the encrypted text to what it is, so it can't be passed off as anything else.
PURPOSE = b"wasl two-step sign-in key"


def _cipher() -> AESGCM:
    text = os.getenv("TWO_FACTOR_KEY", "").strip()
    if not text:
        raise RuntimeError("TWO_FACTOR_KEY is not set: two-step sign-in keys can't be read.")
    try:
        key = base64.urlsafe_b64decode(text)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise RuntimeError("TWO_FACTOR_KEY must be 32 bytes in base64 (44 characters).")
    return AESGCM(key)


def phone_fingerprint(phone: str) -> str:
    """A fingerprint of a phone number (HMAC-SHA256 with TWO_FACTOR_KEY): the same number
    always gives the same text, but without the key it can't be turned back into the number
    (a plain hash could: every Iraqi number can be tried in minutes). For remembering a
    number after its account is deleted (backend/first_order_nudge.py). On this computer,
    without the key, a fixed stand-in key is used; on Railway the key must be set."""
    text = os.getenv("TWO_FACTOR_KEY", "").strip()
    if not text and os.getenv("RAILWAY_ENVIRONMENT_NAME"):
        raise RuntimeError("TWO_FACTOR_KEY is not set: phone fingerprints can't be made.")
    key = (text or "local-only").encode("utf-8")
    message = b"wasl first-order phone:" + phone.encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def encrypt_secret(secret: str) -> str:
    nonce = secrets.token_bytes(12)
    sealed = _cipher().encrypt(nonce, secret.encode("ascii"), PURPOSE)
    return PREFIX + base64.urlsafe_b64encode(nonce + sealed).decode("ascii")


def decrypt_secret(saved: str | None) -> str | None:
    """The key as the authenticator app has it; None stays None (two-step sign-in off)."""
    if saved is None:
        return None
    if not saved.startswith(PREFIX):
        raise RuntimeError("A two-step sign-in key in the database is not encrypted.")
    try:
        data = base64.urlsafe_b64decode(saved[len(PREFIX) :])
        return _cipher().decrypt(data[:12], data[12:], PURPOSE).decode("ascii")
    except (InvalidTag, binascii.Error, ValueError):
        raise RuntimeError(
            "A two-step sign-in key can't be read: TWO_FACTOR_KEY is not the one it was saved with."
        ) from None


def check_key() -> None:
    """Raise now, with a clear message, when TWO_FACTOR_KEY is missing or malformed."""
    _cipher()

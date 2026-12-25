"""Seller and admin passwords, saved only as scrypt hashes.

Saved form: "scrypt$N$r$p$salt$digest" (salt and digest in hex), so the strength can be raised
again later: an account's hash is made anew at its next sign-in, when its password is known
(needs_upgrade; backend/auth.py). Hashes from before 2026-12 are "scrypt$salt$digest", with P 1.

The strength is raised with P (more work), not N: N 131072 would need 128 MB for each sign-in,
and many at once would fill the API's memory. N 16384 with P 5 needs 16 MB.
"""

import hashlib
import secrets

N, R, P = 16384, 8, 5
OLD_P = 1


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters")

    salt = secrets.token_bytes(16)
    return f"scrypt${N}${R}${P}${salt.hex()}${_scrypt(password, salt, N, R, P).hex()}"


def _parts(stored: str) -> tuple[int, int, int, bytes, bytes]:
    """(N, r, p, salt, digest). ValueError when it isn't a saved password."""
    method, *strength, salt, digest = stored.split("$")
    if method != "scrypt" or len(strength) not in (0, 3):
        raise ValueError("Not a saved password")
    n, r, p = (int(number) for number in strength) if strength else (N, R, OLD_P)
    if len(digest) != 64:
        raise ValueError("Not a saved password")
    return n, r, p, bytes.fromhex(salt), bytes.fromhex(digest)


def verify_password(password: str, stored: str | None) -> bool:
    try:
        n, r, p, salt, expected = _parts(stored)
        right = secrets.compare_digest(_scrypt(password, salt, n, r, p), expected)
    except (AttributeError, TypeError, ValueError):
        p, right = 0, False
    if p < P:
        # The rest of the work a new hash takes: an old hash, or an account with no password
        # yet, must not answer faster than an unknown email does (backend/auth.py).
        _scrypt("", b"the same time", N, R, P - p)
    return right


def needs_upgrade(stored: str) -> bool:
    """Whether a saved password is weaker than new ones are."""
    return _parts(stored)[:3] != (N, R, P)

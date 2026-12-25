"""Time-based one-time codes (TOTP, RFC 6238), as authenticator apps make them.

Any authenticator app works: Google Authenticator, Microsoft Authenticator,
1Password, and so on. Used for two-step sign-in of platform admins and
store accounts.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

import qrcode
import qrcode.image.svg

from backend.digits import ascii_digits

ISSUER = "Mooda Admin"
STEP_SECONDS = 30
DIGITS = 6
# Codes one step either side of now still count, for phone clocks a little off.
ALLOWED_DRIFT = 1

WRONG_CODE = "The code is wrong or has expired. Enter the newest code from your app."


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def matching_step(secret: str, code: str | None, last_step: int | None) -> int | None:
    """The time step `code` belongs to, when it is current and newer than last_step.

    Saving the returned step as the new last_step stops the same code from
    working twice.
    """
    code = ascii_digits(code or "").replace(" ", "")
    if len(code) != DIGITS or not (code.isascii() and code.isdigit()):
        return None
    now = int(time.time()) // STEP_SECONDS
    for step in range(now - ALLOWED_DRIFT, now + ALLOWED_DRIFT + 1):
        if (last_step is None or step > last_step) and hmac.compare_digest(
            code_at(secret, step), code
        ):
            return step
    return None


def setup_link(secret: str, account: str, issuer: str = ISSUER) -> str:
    """The otpauth:// link an authenticator app reads from the QR code.

    The app lists the code under `issuer` and `account`.
    """
    return (
        f"otpauth://totp/{quote(f'{issuer}:{account}')}?secret={secret}"
        f"&issuer={quote(issuer)}&digits={DIGITS}&period={STEP_SECONDS}"
    )


def qr_svg(text: str) -> str:
    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathFillImage, border=2)
    return image.to_string(encoding="unicode")

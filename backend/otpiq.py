"""Sign-in codes sent through OTPIQ (otpiq.com), an Iraqi service that delivers them by
WhatsApp or SMS from its own verified senders, so Mooda needs no WhatsApp account of its own.

Railway variables, never in code or git:
  OTPIQ_API_KEY       the project's API key from the OTPIQ dashboard (sk_live_... or, for
                      testing, a dev key sk_dev_..., which sends every code to the one phone
                      chosen when the key was made)
Optional:
  OTPIQ_WHATSAPP_PROVIDER  how a code asked for by WhatsApp goes out: "whatsapp-sms" (the
                           default: WhatsApp, then SMS if WhatsApp can't deliver it) or
                           "whatsapp" (WhatsApp only, never the dearer SMS)

Without OTPIQ_API_KEY, configured() is False and Meta's API is used if it is set up
(backend/whatsapp.py). Nothing here logs a phone number, a code or the key; only OTPIQ's HTTP
status, if any.
"""

import json
import os
import urllib.error
import urllib.request

SEND_URL = "https://api.otpiq.com/api/sms"
TIMEOUT_SECONDS = 10
WHATSAPP_PROVIDERS = {"whatsapp-sms", "whatsapp"}


class OtpiqError(Exception):
    """OTPIQ refused the code, or couldn't be reached. `status` is its HTTP status, when it
    answered (400 bad request or no credit, 401 wrong key, 429 too many for this phone)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def configured() -> bool:
    return bool(os.getenv("OTPIQ_API_KEY", "").strip())


def provider_for(channel: str) -> str:
    """OTPIQ's "provider" for the channel the customer chose in the app."""
    if channel == "sms":
        return "sms"
    chosen = os.getenv("OTPIQ_WHATSAPP_PROVIDER", "").strip()
    return chosen if chosen in WHATSAPP_PROVIDERS else "whatsapp-sms"


def send_code(phone: str, code: str, channel: str) -> None:
    """Send `code` to `phone` ("+9647...") by `channel` ("whatsapp" or "sms").
    Raises OtpiqError when it wasn't sent."""
    body = json.dumps(
        {
            "phoneNumber": phone.lstrip("+"),
            "smsType": "verification",
            "verificationCode": code,
            "provider": provider_for(channel),
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        SEND_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {os.environ['OTPIQ_API_KEY'].strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # OTPIQ's firewall (Cloudflare) answers 403 to Python's default
            # "Python-urllib" User-Agent, so the API names itself.
            "User-Agent": "Mooda-API/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            response.read()
    except urllib.error.HTTPError as error:
        error.close()
        raise OtpiqError(f"OTPIQ refused the code (status {error.code}).", error.code) from None
    except urllib.error.URLError as error:
        raise OtpiqError(f"Could not reach OTPIQ: {error.reason}") from None
    except TimeoutError:
        raise OtpiqError("OTPIQ did not answer in time.") from None

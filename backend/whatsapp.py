"""Sign-in codes sent by WhatsApp, through Meta's Cloud API.

Needs three Railway variables, never in code or git:
  WHATSAPP_PHONE_NUMBER_ID  the sending number's id, from Meta's app dashboard
  WHATSAPP_ACCESS_TOKEN     a permanent access token for that app
  WHATSAPP_TEMPLATE_NAME    the name of the approved Authentication template to send
Optional: WHATSAPP_TEMPLATE_LANGUAGE (the template's language code; "en_US" if not set).

Without all three, configured() is False and no attempt is made to send; the caller falls
back to test-code mode (backend/customer_auth.py). The template must be Meta's standard
one-time-password layout: a body with the code as its only variable, and a "Copy code"
button. Approve it first in Meta's WhatsApp Manager, under Message Templates.

Nothing here logs a phone number or a code; only Meta's numeric error code, if any.
"""

import json
import os
import urllib.error
import urllib.request

API_VERSION = "v23.0"
TIMEOUT_SECONDS = 10


class WhatsAppError(Exception):
    """Meta refused the message, or it couldn't be reached. `meta_code` is Meta's numeric
    error code (https://developers.facebook.com/docs/whatsapp/cloud-api/support/error-codes),
    when the refusal gave one."""

    def __init__(self, message: str, meta_code: int | None = None):
        super().__init__(message)
        self.meta_code = meta_code


def configured() -> bool:
    return bool(
        os.getenv("WHATSAPP_PHONE_NUMBER_ID")
        and os.getenv("WHATSAPP_ACCESS_TOKEN")
        and os.getenv("WHATSAPP_TEMPLATE_NAME")
    )


def send_code(phone: str, code: str) -> None:
    """Send `code` to `phone` ("+9647...") with the approved authentication template.
    Raises WhatsAppError when it wasn't sent; raises KeyError if not configured() first."""
    body = json.dumps(
        {
            "messaging_product": "whatsapp",
            "to": phone.lstrip("+"),
            "type": "template",
            "template": {
                "name": os.environ["WHATSAPP_TEMPLATE_NAME"],
                "language": {"code": os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en_US")},
                "components": [
                    {"type": "body", "parameters": [{"type": "text", "text": code}]},
                    {
                        "type": "button",
                        "sub_type": "copy_code",
                        "index": "0",
                        "parameters": [{"type": "coupon_code", "coupon_code": code}],
                    },
                ],
            },
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        f"https://graph.facebook.com/{API_VERSION}"
        f"/{os.environ['WHATSAPP_PHONE_NUMBER_ID']}/messages",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {os.environ['WHATSAPP_ACCESS_TOKEN']}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            response.read()
    except urllib.error.HTTPError as error:
        raise WhatsAppError(
            f"Meta refused the message (status {error.code}).", _meta_error_code(error)
        ) from None
    except urllib.error.URLError as error:
        raise WhatsAppError(f"Could not reach Meta: {error.reason}") from None
    except TimeoutError:
        raise WhatsAppError("Meta did not answer in time.") from None


def _meta_error_code(error: urllib.error.HTTPError) -> int | None:
    try:
        return json.loads(error.read()).get("error", {}).get("code")
    except (ValueError, OSError):
        return None

"""Mooda's own contact details, for the app's Profile page and the seller site's header: today
its WhatsApp number, for "Contact us on WhatsApp".

Railway variable SUPPORT_WHATSAPP: the number in international form, such as 9647701234567 or
+964 770 123 4567 (an Iraqi 0770 123 4567 is read as +964 too). Without it, or when it isn't a
phone number, the answer is {"whatsapp": null} and no button is shown.
"""

import os
import re

from fastapi import APIRouter, Response

router = APIRouter(prefix="/api", tags=["contact"])


def support_whatsapp() -> str | None:
    """The number as WhatsApp's links want it: digits only, with the country code."""
    digits = re.sub(r"[\s\-().+]", "", os.getenv("SUPPORT_WHATSAPP", ""))
    if digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("07") and len(digits) == 11:
        digits = "964" + digits[1:]
    return digits if re.fullmatch(r"[0-9]{8,15}", digits) else None


@router.get("/contact")
def contact(response: Response):
    response.headers["Cache-Control"] = "public, max-age=300"
    return {"whatsapp": support_whatsapp()}

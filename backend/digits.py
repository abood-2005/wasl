"""Digits as typed on an Arabic keyboard."""

import unicodedata


def ascii_digits(text: str) -> str:
    """Arabic-Indic and other digits as 0-9, so '٠٧٧٠…' is the same number as '0770…'."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)

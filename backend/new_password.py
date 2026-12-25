"""What a seller or an admin may choose as a new password, besides its length: not one that is
mostly their email, the store's name or a common word, and not one known from a leak.

Leaks are looked up in Have I Been Pwned (haveibeenpwned.com/Passwords, free, no key). The
password is never sent: only the first 5 characters of its SHA-1 are, the service answers with
every leaked one that starts so, and the rest is compared here. When it can't be reached the
password is accepted, so nobody is stuck.
"""

import hashlib
import logging
import re
import urllib.error
import urllib.request

logger = logging.getLogger("wasl")

RANGE_URL = "https://api.pwnedpasswords.com/range/"
TIMEOUT = 3
COMMON = ("mooda", "wasl", "password", "مودة", "مودا")
# Letters that must be left once those words, digits and signs are taken out.
LETTERS_LEFT = 4

LEAKED = "This password was found in a leak from another site. Choose a different one."
EASY = (
    "This password is too easy to guess: it is mostly your email, the store's name or a common "
    "word. Choose a different one."
)


def _plain(text: str) -> str:
    return "".join(character for character in text.casefold() if character.isalnum())


def easy_to_guess(password: str, email: str, store_name: str = "") -> bool:
    name = email.split("@")[0]
    own = [name, *re.split(r"[\W_]+", name), store_name, *re.split(r"[\W_]+", store_name)]
    # The longest first, so "sunnyshop" goes before "sunny". Very short ones say nothing.
    words = sorted({_plain(word) for word in (*COMMON, *own)}, key=len, reverse=True)
    typed = _plain(password)
    left = typed
    for word in words:
        if len(word) >= 4:
            left = left.replace(word, " ")
    letters = sum(character.isalpha() for character in left)
    return left != typed and letters < LETTERS_LEFT


def leaked(password: str) -> bool:
    """Whether the password is in a known leak. False when the service can't be asked."""
    digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()
    request = urllib.request.Request(
        RANGE_URL + digest[:5],
        # Add-Padding: made-up lines (count 0) hide how many real ones the answer has.
        headers={"User-Agent": "mooda-api", "Add-Padding": "true"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            lines = response.read(2_000_000).decode("ascii").splitlines()
    except (urllib.error.URLError, OSError, ValueError) as error:
        logger.warning("Leaked passwords could not be checked: %s", type(error).__name__)
        return False
    for line in lines:
        ending, _, count = line.partition(":")
        if ending == digest[5:]:
            return count.strip() != "0"
    return False

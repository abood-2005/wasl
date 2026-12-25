"""Finding products by the words a customer types, in Arabic or English (the app's product
search now, the AI's searches later).

People type Arabic without caring which alef, ta marbuta or ya they use: أحمر, احمر and
آحمر must all find the same product. So the words typed and the product's text are made
plain the same way, here in Python and in SQL:
  أ إ آ ٱ -> ا,  ة -> ه,  ى -> ي,  tashkeel, tatweel and hyphens removed,  ٠-٩ -> 0-9,  lower case.
Every word must appear in the product's name or description, its category's name (Arabic or
English) or its store's name, in any order: "sunglasses" finds everything in Sunglasses,
whatever the store called it.
"""

import string

from backend.customer_stores import like_pattern

# Each character of CHANGED becomes the one at the same place in INTO; REMOVED are dropped.
CHANGED = "أإآٱةى٠١٢٣٤٥٦٧٨٩"
INTO = "ااااهي0123456789"
# Hyphens too, so "t-shirt", "tshirt" and "T-Shirt" are the same word.
REMOVED = "ـ-" + "".join(chr(code) for code in range(0x064B, 0x0653))
PLAIN = str.maketrans(CHANGED, INTO, REMOVED)
# Postgres translate() drops the characters past the end of its third argument, as above.
# For a query with `p` (wasl_products) and `s` (its wasl_stores).
PLAIN_PRODUCT_TEXT = (
    "translate(lower(concat_ws(' ', p.name, coalesce(p.data ->> 'description', ''), s.name, "
    "coalesce((SELECT c.name_en || ' ' || c.name_ar FROM wasl_categories AS c "
    "WHERE c.id = p.category_id), ''))), "
    f"'{CHANGED}{REMOVED}', '{INTO}')"
)
# Taken off the ends of each word: «قميص؟» finds قميص.
PUNCTUATION = string.punctuation + "؟،؛«»“”‘’…"
MOST_WORDS = 8


def plain(text: str) -> str:
    return text.lower().translate(PLAIN)


def search_words(text: str) -> list[str]:
    """The words worth searching for, plain, without repeats, at most MOST_WORDS.
    «القمصان» also finds «قمصان»: "ال" is taken off the front of longer words."""
    words: list[str] = []
    for word in plain(text).split():
        word = word.strip(PUNCTUATION)
        if word.startswith("ال") and len(word) >= 5:
            word = word[2:]
        if len(word) >= 2 and word not in words:
            words.append(word)
    return words[:MOST_WORDS]


def text_condition(text: str) -> tuple[str, list] | None:
    """A WHERE condition on `p` (wasl_products) and `s` (its wasl_stores) matching every word
    of `text`, with its values; None when there is nothing to search for."""
    words = search_words(text)
    if not words:
        return None
    return f"{PLAIN_PRODUCT_TEXT} LIKE ALL(%s)", [[like_pattern(word) for word in words]]

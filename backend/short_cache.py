"""Answers that are the same for every customer, kept in memory for a short time.

The API runs as one process, so a plain dictionary is enough: an answer is worked out at most
once per period instead of on every request. Only for public answers that may be a little old
(the Home filter's categories, Trending); never for orders, sign-in or anything a seller sees.
"""

import threading
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

# At most this many answers are kept; the oldest goes first, so memory stays small
# however many different filters customers use.
MAX_ANSWERS = 300

_lock = threading.Lock()
_answers: dict[str, tuple[float, object]] = {}


def remembered(key: str, seconds: float, work_out: Callable[[], T]) -> T:
    """The answer kept under `key` if it is younger than `seconds`; otherwise work_out()'s, kept."""
    with _lock:
        kept = _answers.get(key)
    if kept is not None and time.monotonic() - kept[0] < seconds:
        return kept[1]  # type: ignore[return-value]
    answer = work_out()
    with _lock:
        _answers[key] = (time.monotonic(), answer)
        while len(_answers) > MAX_ANSWERS:
            oldest = min(_answers, key=lambda name: _answers[name][0])
            del _answers[oldest]
    return answer


def forget_all() -> None:
    """Forgets every kept answer (for tests)."""
    with _lock:
        _answers.clear()

"""Answers that are the same for every customer, kept in memory for a short time.

The API runs as one process, so a plain dictionary is enough: an answer is worked out at most
once per period instead of on every request. Only for public answers that may be a little old
(the Home filter's categories, Trending); never for orders, sign-in or anything a seller sees.
"""

import logging
import threading
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

# At most this many answers are kept; the oldest goes first, so memory stays small
# however many different filters customers use.
MAX_ANSWERS = 300
# An answer up to this many periods old is still given at once while one request works out the
# new one (and when working it out fails), so nobody waits for it.
STALE_PERIODS = 2

logger = logging.getLogger("wasl")

_lock = threading.Lock()
_answers: dict[str, tuple[float, object]] = {}
# One lock per answer, so it is worked out by one request at a time: when it runs out, the
# others wait for that one (or get the previous answer) instead of all asking the database at
# once (a "cache stampede"). Kept only as long as the answer: when there is none (a store that
# doesn't exist), the lock goes too, or made-up addresses would fill the memory.
_working: dict[str, threading.Lock] = {}


def remembered(key: str, seconds: float, work_out: Callable[[], T]) -> T:
    """The answer kept under `key` if it is younger than `seconds`; otherwise work_out()'s, kept.

    Only one request works out an answer at a time. Meanwhile the others get the previous
    answer if it is less than STALE_PERIODS periods old, or wait for the new one."""
    now = time.monotonic()
    with _lock:
        kept = _answers.get(key)
        working = _working.setdefault(key, threading.Lock())
    if kept is not None and now - kept[0] < seconds:
        return kept[1]  # type: ignore[return-value]
    previous = kept if kept is not None and now - kept[0] < seconds * STALE_PERIODS else None
    if previous is not None:
        if not working.acquire(blocking=False):
            # Another request is working it out: the previous answer, at once.
            return previous[1]  # type: ignore[return-value]
    else:
        working.acquire()
    try:
        with _lock:
            newer = _answers.get(key)
        if newer is not None and newer is not kept:
            # Worked out by the request this one waited for.
            return newer[1]  # type: ignore[return-value]
        try:
            answer = work_out()
        except Exception:
            if previous is None:
                raise
            logger.warning(
                "Previous answer given: working out a new one failed",
                exc_info=True,
                extra={"fields": {"event": "cache_refresh_failed", "cache": key.split(":")[0]}},
            )
            return previous[1]  # type: ignore[return-value]
        with _lock:
            _answers[key] = (time.monotonic(), answer)
            while len(_answers) > MAX_ANSWERS:
                oldest = min(_answers, key=lambda name: _answers[name][0])
                del _answers[oldest]
                _working.pop(oldest, None)
        return answer
    finally:
        with _lock:
            if key not in _answers and _working.get(key) is working:
                del _working[key]
        working.release()


def forget_all() -> None:
    """Forgets every kept answer (for tests)."""
    with _lock:
        _answers.clear()
        _working.clear()

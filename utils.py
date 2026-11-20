import traceback
from collections import defaultdict
from functools import wraps
from time import monotonic as time_monotonic

import sublime


def on_main_thread(func):
    """Execute function on Sublime's main thread."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        def run():
            try:
                return func(*args, **kwargs)
            except Exception:
                traceback.print_exc()

        sublime.set_timeout(run, 0)
        return None  # fire-and-forget

    return wrapper


def on_new_thread(func):
    """Execute function asynchronously on Sublime's worker thread."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        def run():
            try:
                return func(*args, **kwargs)
            except Exception:
                traceback.print_exc()

        sublime.set_timeout_async(run, 0)
        return None  # fire-and-forget

    return wrapper


_NEXT_DEBOUNCE_TIME_MAP = defaultdict(lambda: 0)


def debounce(interval: float = 0.5):
    """Debounce function call"""

    def inner_fn(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            _now = time_monotonic()
            if _now < _NEXT_DEBOUNCE_TIME_MAP[func]:
                return None

            _NEXT_DEBOUNCE_TIME_MAP[func] = _now + interval
            return func(*args, **kwargs)

        return wrapper

    return inner_fn

import traceback
from collections import defaultdict
from functools import wraps
from queue import Queue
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


def on_main_thread_then_return(func):
    """Execute function on Sublime's main thread then return."""

    ret_queue = Queue()

    @wraps(func)
    def wrapper(*args, **kwargs):
        def run():
            try:
                ret_queue.put(func(*args, **kwargs))
            except Exception as err:
                ret_queue.put(err)

        sublime.set_timeout(run, 0)
        # Get return
        ret = ret_queue.get()
        if isinstance(ret, Exception):
            raise ret
        return ret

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

"""A short, readable trace of what the agent is doing, for the logs and the /status page.

Each step is one line ("understand", "search", "decide", "memory", ...). Nothing personal is kept:
users appear only as the first characters of their scrambled id.
"""
import collections
import logging
import threading
import time

log = logging.getLogger("wafir")
_events = collections.deque(maxlen=60)
_lock = threading.Lock()
_tl = threading.local()  # per-thread listener: the web demo shows each step of its own request
STARTED = time.time()


def step(name, detail):
    """Record one agent step and print it to the server log."""
    with _lock:
        _events.append({"t": time.time(), "step": name, "detail": detail})
    log.info("[agent] %-10s %s", name, detail)
    fn = getattr(_tl, "listener", None)
    if fn:
        try:
            fn(name, detail)
        except Exception:
            pass


class listen:
    """with agent_trace.listen(fn): fn(step, detail) is called for every step made in this thread."""

    def __init__(self, fn):
        self.fn = fn

    def __enter__(self):
        self.prev = getattr(_tl, "listener", None)
        _tl.listener = self.fn
        return self

    def __exit__(self, *exc):
        _tl.listener = self.prev
        return False


def recent(n=40):
    with _lock:
        return list(_events)[-n:][::-1]


class Timer:
    def __init__(self):
        self.t0 = time.time()

    def s(self):
        return round(time.time() - self.t0, 1)

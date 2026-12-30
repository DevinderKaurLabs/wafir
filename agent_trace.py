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
STARTED = time.time()


def step(name, detail):
    """Record one agent step and print it to the server log."""
    with _lock:
        _events.append({"t": time.time(), "step": name, "detail": detail})
    log.info("[agent] %-10s %s", name, detail)


def recent(n=40):
    with _lock:
        return list(_events)[-n:][::-1]


class Timer:
    def __init__(self):
        self.t0 = time.time()

    def s(self):
        return round(time.time() - self.t0, 1)

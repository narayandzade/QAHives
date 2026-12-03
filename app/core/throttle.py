import math
import threading
import time
from collections import deque


class FailureThrottle:
    """In-memory sliding-window limiter for failed attempts.

    State is per process. With several workers each one keeps its own counts,
    so use a shared store (e.g. Redis) if you need a hard global limit.
    """

    def __init__(self, limit, window_seconds, max_keys=10000):
        self.limit = limit
        self.window = window_seconds
        self.max_keys = max_keys
        self._hits = {}
        self._lock = threading.Lock()

    def _prune(self, hits, now):
        cutoff = now - self.window
        while hits and hits[0] <= cutoff:
            hits.popleft()

    def _sweep(self, now):
        for key in list(self._hits):
            hits = self._hits[key]
            self._prune(hits, now)
            if not hits:
                del self._hits[key]
        while len(self._hits) >= self.max_keys:
            self._hits.pop(next(iter(self._hits)))

    def retry_after(self, key):
        """Seconds until `key` may try again, or 0 if it is allowed now."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits.get(key)
            if not hits:
                return 0
            self._prune(hits, now)
            if not hits:
                del self._hits[key]
                return 0
            if len(hits) >= self.limit:
                return max(1, math.ceil(hits[0] + self.window - now))
            return 0

    def hit(self, key):
        now = time.monotonic()
        with self._lock:
            if key not in self._hits and len(self._hits) >= self.max_keys:
                self._sweep(now)
            hits = self._hits.setdefault(key, deque())
            self._prune(hits, now)
            hits.append(now)
            while len(hits) > self.limit:
                hits.popleft()

    def reset(self, key):
        with self._lock:
            self._hits.pop(key, None)
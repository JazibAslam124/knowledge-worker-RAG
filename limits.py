"""Small in-memory rate limiter: a per-IP hourly cap and a global daily cap."""

import threading
import time
from collections import deque

HOUR = 60 * 60
DAY = 24 * HOUR


class RateLimiter:
    def __init__(self, per_ip=20, per_day=300, clock=time.monotonic):
        self.per_ip = per_ip
        self.per_day = per_day
        self.clock = clock
        self._by_ip = {}       # ip -> times of its requests in the last hour
        self._all = deque()    # times of all requests in the last 24 hours
        self._lock = threading.Lock()  # Gradio handles requests in parallel

    @staticmethod
    def _drop_old(times, cutoff):
        while times and times[0] <= cutoff:
            times.popleft()

    def allow(self, ip):
        """Return (allowed, message). Only allowed requests are counted."""
        with self._lock:
            now = self.clock()

            self._drop_old(self._all, now - DAY)
            if len(self._all) >= self.per_day:
                return False, "The demo has reached its daily limit. Please try again tomorrow."

            # forget visitors with nothing in the last hour, so memory stays small
            for key in list(self._by_ip):
                self._drop_old(self._by_ip[key], now - HOUR)
                if not self._by_ip[key]:
                    del self._by_ip[key]

            times = self._by_ip.get(ip, deque())
            if len(times) >= self.per_ip:
                return False, "You've reached the hourly question limit. Please try again later."

            times.append(now)
            self._by_ip[ip] = times
            self._all.append(now)
            return True, ""
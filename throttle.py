import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    """Per-visitor limit inside a sliding window, plus a global daily cap as a backstop."""

    def __init__(self, per_ip=20, window=3600, per_day=300):
        self.per_ip, self.window, self.per_day = per_ip, window, per_day
        self.hits = defaultdict(deque)
        self.day_start, self.day_count = time.time(), 0
        self.lock = threading.Lock()

    def allow(self, key):
        now = time.time()
        with self.lock:
            if now - self.day_start > 86400:
                self.day_start, self.day_count = now, 0
            if self.day_count >= self.per_day:
                return False, "This demo has reached its daily limit. Please come back tomorrow."
            hits = self.hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.per_ip:
                return False, f"Demo limit reached ({self.per_ip} questions per hour). Please try again later."
            hits.append(now)
            self.day_count += 1
            return True, ""
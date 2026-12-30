"""Server-side rate limiting, connection monitoring and audit events."""
from collections import deque
from datetime import datetime, timezone
import math
import threading
import time


class LoginLimiter:
    def __init__(self, window=60, per_account=5, per_ip=30, max_keys=4096, clock=time.monotonic):
        self.window = window
        self.per_account = per_account
        self.per_ip = per_ip
        self.max_keys = max_keys
        self.clock = clock
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, ip, username, operation="login"):
        now = self.clock()
        keys = [("ip", ip), (operation, ip, username.casefold())]
        limits = [self.per_ip, self.per_account]
        with self.lock:
            for key, hits in list(self.hits.items()):
                while hits and now - hits[0] >= self.window:
                    hits.popleft()
                if not hits:
                    del self.hits[key]
            for key, limit in zip(keys, limits):
                hits = self.hits.get(key)
                if hits and len(hits) >= limit:
                    return max(1, math.ceil(self.window - (now - hits[0])))
            if len(self.hits) + sum(key not in self.hits for key in keys) > self.max_keys:
                return self.window
            for key in keys:
                self.hits.setdefault(key, deque()).append(now)
            return 0


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.started = time.monotonic()
        self.active = 0
        self.up = self.down = 0
        self.failed_logins = self.blocked = 0
        self.events = deque(maxlen=30)

    def stream_open(self):
        with self.lock:
            self.active += 1

    def stream_close(self):
        with self.lock:
            self.active -= 1

    def traffic(self, up, down):
        with self.lock:
            self.up += up
            self.down += down

    def event(self, event):
        with self.lock:
            if event == "login_failed":
                self.failed_logins += 1
            if event == "rate_limited":
                self.blocked += 1
            self.events.appendleft({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event})

    def snapshot(self):
        with self.lock:
            return {"uptime_seconds": int(time.monotonic() - self.started),
                    "active_streams": self.active, "bytes_up": self.up, "bytes_down": self.down,
                    "failed_logins": self.failed_logins, "blocked_attempts": self.blocked,
                    "events": list(self.events)}

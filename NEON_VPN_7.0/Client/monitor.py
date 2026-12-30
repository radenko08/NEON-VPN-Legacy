"""Traffic rate calculations, independent of the GUI."""
from collections import deque
import time


class TrafficMonitor:
    def __init__(self, length=60):
        self.samples = deque(maxlen=length)
        self.previous = None
        self.up = self.down = 0.0

    def reset(self):
        self.samples.clear()
        self.previous = None
        self.up = self.down = 0.0

    def sample(self, uploaded, downloaded, now=None):
        now = time.monotonic() if now is None else now
        if self.previous is not None:
            last, old_up, old_down = self.previous
            delta = now - last
            if delta <= 0:
                return self.up, self.down
            if uploaded < old_up or downloaded < old_down:
                self.reset()
            else:
                self.up = (uploaded - old_up) * 8 / delta / 1_000_000
                self.down = (downloaded - old_down) * 8 / delta / 1_000_000
        self.previous = (now, uploaded, downloaded)
        self.samples.append((self.up, self.down))
        return self.up, self.down


class ReconnectPolicy:
    def __init__(self, initial=3, maximum=30):
        self.initial, self.maximum = initial, maximum
        self.reset()

    def reset(self):
        self.delay = self.initial
        self.next_attempt = None

    def failed(self, now=None):
        now = time.monotonic() if now is None else now
        self.next_attempt = now + self.delay
        self.delay = min(self.delay * 2, self.maximum)

    def due(self, now=None):
        now = time.monotonic() if now is None else now
        return self.next_attempt is not None and now >= self.next_attempt

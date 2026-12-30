import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Client"))
from Server.features import LoginLimiter, Metrics
from monitor import TrafficMonitor, ReconnectPolicy


class Features(unittest.TestCase):
    def test_sliding_limit(self):
        now = [0]
        limiter = LoginLimiter(window=60, per_account=2, per_ip=4, clock=lambda: now[0])
        self.assertEqual(limiter.allow("127.0.0.1", "Alice"), 0)
        self.assertEqual(limiter.allow("127.0.0.1", "alice"), 0)
        self.assertEqual(limiter.allow("127.0.0.1", "ALICE"), 60)
        self.assertEqual(limiter.allow("127.0.0.1", "Bob"), 0)
        self.assertEqual(limiter.allow("127.0.0.1", "C"), 0)
        self.assertGreater(limiter.allow("127.0.0.1", "D"), 0)
        now[0] = 61
        self.assertEqual(limiter.allow("127.0.0.1", "alice"), 0)

    def test_rate_and_reset(self):
        monitor = TrafficMonitor(length=3)
        self.assertEqual(monitor.sample(0, 0, 0), (0, 0))
        self.assertEqual(monitor.sample(125000, 250000, 1), (1, 2))
        self.assertEqual(monitor.sample(250000, 500000, 2), (1, 2))
        self.assertEqual(monitor.sample(0, 0, 3), (0, 0))
        self.assertEqual(len(monitor.samples), 1)

    def test_reconnect_backoff(self):
        retry = ReconnectPolicy(initial=3, maximum=10)
        self.assertFalse(retry.due(0))
        retry.failed(0)
        self.assertFalse(retry.due(2))
        self.assertTrue(retry.due(3))
        retry.failed(3)
        self.assertTrue(retry.due(9))
        retry.failed(9)
        self.assertTrue(retry.due(19))
        retry.reset()
        self.assertFalse(retry.due(999))

    def test_metrics(self):
        metrics = Metrics()
        metrics.stream_open()
        metrics.traffic(25, 60)
        metrics.event("login_failed")
        metrics.event("rate_limited")
        self.assertEqual(metrics.snapshot()["active_streams"], 1)
        self.assertEqual(metrics.snapshot()["bytes_down"], 60)
        self.assertEqual(metrics.snapshot()["failed_logins"], 1)
        metrics.stream_close()
        self.assertEqual(metrics.snapshot()["active_streams"], 0)


if __name__ == "__main__":
    unittest.main()

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import socket
import socketserver
import ssl
import struct
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Client"))
from Server.main import NeonServer, tls_context, open_target
from Server.features import LoginLimiter
from Server.make_certificates import generate
from proxy_engine import NetworkClient, ProxyManager, SessionExpired
from Common.protocol import recv_exact, send_json, recv_json, recv_frame, HEADER, DATA


class TestDatabase:
    """In-memory test double. Production uses Server.main.Database/MySQL."""
    def __init__(self):
        self.users = {}
        self.profiles = {}
        self.history_rows = {}
        self.health_ok = True

    def register(self, username, password):
        if username in self.users:
            return False
        self.users[username] = hashlib.sha256(password.encode()).digest()
        return True

    def login(self, username, password):
        return self.users.get(username) == hashlib.sha256(password.encode()).digest()

    def health(self):
        return self.health_ok

    def record_login(self, username):
        if username not in self.profiles:
            self.profiles[username] = {"username": username, "theme": "Dark", "language": "English",
                "auto_reconnect": True, "is_admin": False, "last_login": "2026-01-01 00:00:00"}
        return dict(self.profiles[username])

    def profile(self, username):
        return dict(self.profiles[username])

    def save_settings(self, username, theme, language, auto_reconnect):
        self.profiles[username].update(theme=theme, language=language, auto_reconnect=auto_reconnect)
        return self.profile(username)

    def record_history(self, username, started_at, duration, up, down, outcome):
        self.history_rows.setdefault(username, []).append({
            "started_at": str(started_at), "duration_seconds": duration, "bytes_up": up,
            "bytes_down": down, "outcome": outcome})

    def history(self, username):
        rows = self.history_rows.get(username, [])
        return {"streams": len(rows), "bytes_up": sum(r["bytes_up"] for r in rows),
                "bytes_down": sum(r["bytes_down"] for r in rows), "history": rows[-20:]}

    def user_count(self):
        return len(self.users)


class DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"Real server-side HTTP response: " + os.urandom(512 * 1024).hex().encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HalfCloseHandler(socketserver.BaseRequestHandler):
    """Wait for the client's FIN, then send a response. Verifies EOF framing."""
    def handle(self):
        received = bytearray()
        while True:
            part = self.request.recv(65536)
            if not part:
                break
            received.extend(part)
        self.request.sendall(hashlib.sha256(received).digest() + received)


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        folder = Path(cls.tmp.name)
        cls.ca, cls.cert, cls.key = folder / "ca.pem", folder / "cert.pem", folder / "key.pem"
        generate(cls.ca, cls.cert, cls.key)
        cls.altca = folder / "wrongca.pem"
        generate(cls.altca, folder / "wrongcert.pem", folder / "wrongkey.pem")
        cls.origin = ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler)
        cls.half_origin = socketserver.ThreadingTCPServer(("127.0.0.1", 0), HalfCloseHandler)
        cls.half_origin.daemon_threads = True
        cls.db = TestDatabase()
        cls.server = NeonServer(("127.0.0.1", 0), tls_context(cls.cert, cls.key), cls.db, cls.origin.server_port)
        for instance in (cls.origin, cls.half_origin, cls.server):
            threading.Thread(target=instance.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        for server in (cls.server, cls.half_origin, cls.origin):
            server.shutdown()
            server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.server.limiter = LoginLimiter(per_ip=1000)

    def client(self, authenticated=True, ca=None):
        c = NetworkClient("127.0.0.1", self.server.server_address[1], ca or self.ca)
        if authenticated:
            username = os.urandom(8).hex()
            self.assertEqual(c.authenticate("register", username, "valid-password")[0], 201)
            self.assertEqual(c.authenticate("login", username, "valid-password")[0], 200)
        return c

    def socks_connect(self, port, target_port):
        sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        sock.sendall(b"\x05\x01\x00")
        self.assertEqual(recv_exact(sock, 2), b"\x05\x00")
        sock.sendall(b"\x05\x01\x00\x01\x7f\x00\x00\x01" + struct.pack("!H", target_port))
        self.assertEqual(recv_exact(sock, 10)[1], 0)
        return sock

    def test_auth_validation_and_probe(self):
        c = self.client(False)
        self.assertEqual(c.authenticate("register", "test-user", "short")[0], 400)
        self.assertEqual(c.authenticate("register", "test-user", "valid-password")[0], 201)
        self.assertEqual(c.authenticate("register", "test-user", "valid-password")[0], 409)
        self.assertEqual(c.authenticate("login", "test-user", "wrong-password")[0], 401)
        self.assertEqual(c.authenticate("login", "test-user", "valid-password")[0], 200)
        self.assertEqual(c.probe()[0], 262144)
        self.assertEqual(c.logout()["code"], 200)
        with self.assertRaisesRegex(RuntimeError, "Session"):
            c.probe()

    def test_wrong_ca_refused(self):
        c = self.client(False, self.altca)
        with self.assertRaises(ssl.SSLCertVerificationError):
            c.connect()

    def test_unauthenticated_open(self):
        c = self.client(False)
        with self.assertRaisesRegex(RuntimeError, "Session"):
            c.open("127.0.0.1", self.origin.server_port)

    def test_private_target_blocked(self):
        with self.assertRaises(PermissionError):
            open_target("127.0.0.1", 80)
        with self.assertRaises(PermissionError):
            open_target("127.0.0.1", 22)

    def test_real_socks_http(self):
        c = self.client()
        p = ProxyManager(c, port=0)
        try:
            self.assertEqual(p.connect()[0], 262144)
            with self.socks_connect(p.port, self.origin.server_port) as sock:
                sock.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
                data = bytearray()
                while True:
                    part = sock.recv(65536)
                    if not part:
                        break
                    data.extend(part)
                self.assertIn(b"HTTP/1.0 200", data)
                self.assertIn(b"Real server-side HTTP response", data)
                self.assertGreater(len(data), 1024 * 1024)
            up, down = p.stats()
            self.assertGreater(up, 0)
            self.assertGreater(down, 1024 * 1024)
        finally:
            p.end_session()
        self.assertFalse(p.owned)

    def test_web_button(self):
        c = self.client()
        p = ProxyManager(c, port=0)
        try:
            p.connect()
            status, size = p.web_test("127.0.0.1", self.origin.server_port)
            self.assertEqual(status, 200)
            self.assertGreater(size, 0)
        finally:
            p.end_session()

    def test_bidirectional_large_and_half_close(self):
        c = self.client()
        p = ProxyManager(c, port=0)
        original = self.server.lab_port
        self.server.lab_port = self.half_origin.server_address[1]
        try:
            p.connect()
            payload = os.urandom(1024 * 1024 + 123)
            with self.socks_connect(p.port, self.server.lab_port) as sock:
                sock.sendall(payload)
                sock.shutdown(socket.SHUT_WR)
                reply = bytearray()
                while True:
                    data = sock.recv(65536)
                    if not data:
                        break
                    reply.extend(data)
                self.assertEqual(bytes(reply), hashlib.sha256(payload).digest() + payload)
        finally:
            p.end_session()
            self.server.lab_port = original

    def test_token_revocation(self):
        c = self.client()
        token = c.token
        self.assertEqual(c.logout()["code"], 200)
        # A copied old token does not grant access after logout.
        c.token = token
        with self.assertRaisesRegex(RuntimeError, "Session"):
            c.open("127.0.0.1", self.origin.server_port)

    def test_settings_and_history_are_per_account(self):
        c, other = self.client(), self.client()
        self.assertEqual(c.save_settings("Light", "Русский", False)["theme"], "Light")
        self.assertFalse(c.authenticated("profile")["profile"]["auto_reconnect"])
        self.assertEqual(other.authenticated("profile")["profile"]["theme"], "Dark")
        self.assertEqual(c.request("settings", token=c.token, theme="Dark", language="English", auto_reconnect=True, is_admin=True)["code"], 200)
        self.assertFalse(c.authenticated("profile")["profile"]["is_admin"])
        p = ProxyManager(c, port=0)
        try:
            p.connect()
            status, size = p.web_test("127.0.0.1", self.origin.server_port)
            self.assertEqual(status, 200)
            for _ in range(50):
                history = c.authenticated("history")
                if history["streams"]:
                    break
                time.sleep(.05)
            self.assertGreater(history["streams"], 0)
            self.assertGreater(history["bytes_down"], 0)
            self.assertNotIn("host", history["history"][0])
            self.assertEqual(other.authenticated("history")["streams"], 0)
        finally:
            p.end_session()
            other.logout()

    def test_rate_limit_and_admin_access(self):
        c = self.client()
        self.assertEqual(c.request("admin_stats", token=c.token)["code"], 403)
        self.assertEqual(c.request("admin_revoke", token=c.token, username="any")["code"], 403)
        self.server.db.profiles[c.profile["username"]]["is_admin"] = True
        data = c.authenticated("admin_stats")
        self.assertGreaterEqual(data["registered_users"], 1)
        self.assertNotIn("token", repr(data))
        for _ in range(5):
            self.assertEqual(c.request("login", username="rate-test-user", password="bad")["code"], 401)
        self.assertEqual(c.request("login", username="rate-test-user", password="bad")["code"], 429)
        self.assertGreater(c.authenticated("admin_stats")["blocked_attempts"], 0)
        other = self.client()
        self.assertEqual(c.authenticated("admin_revoke", username=other.profile["username"])["revoked"], 1)
        with self.assertRaises(SessionExpired):
            other.ping()
        c.logout()

    def test_health_heartbeat_and_reconnect(self):
        c = self.client()
        result, ms = c.health()
        self.assertEqual(result["service"], "NEON/1")
        self.assertTrue(result["database"])
        self.assertGreaterEqual(ms, 0)
        p = ProxyManager(c, port=0)
        try:
            p.connect()
            self.assertGreaterEqual(p.heartbeat(), 0)
            p.count(42, 84)
            p.disconnect()
            with self.assertRaises(RuntimeError):
                p.heartbeat()
            self.assertEqual(p.reconnect()[0], 262144)
            self.assertEqual(p.stats(), (42, 84))
            self.assertTrue(p.owned)
            c.logout()
            with self.assertRaises(SessionExpired):
                p.heartbeat()
        finally:
            p.disconnect()

    def test_logout_clears_local_counters(self):
        c = self.client()
        p = ProxyManager(c, port=0)
        p.count(42, 84)
        self.assertEqual(p.end_session()["code"], 200)
        self.assertEqual(p.stats(), (0, 0))
        self.assertIsNone(c.token)

    def test_own_session_revocation(self):
        first = self.client()
        second = NetworkClient("127.0.0.1", self.server.server_address[1], self.ca)
        second.authenticate("login", first.profile["username"], "valid-password")
        self.assertEqual(first.authenticated("sessions")["active_sessions"], 2)
        self.assertEqual(first.authenticated("revoke_others")["revoked"], 1)
        with self.assertRaises(SessionExpired):
            second.ping()
        self.assertGreaterEqual(first.ping(), 0)
        first.logout()

    def test_temporary_network_loss_and_recovery(self):
        c = self.client()
        p = ProxyManager(c, port=0)
        port = c.port
        try:
            p.connect()
            # An actual local socket address with no listening service.
            with socket.socket() as unavailable:
                unavailable.bind(("127.0.0.1", 0))
                c.port = unavailable.getsockname()[1]
                with self.assertRaises(OSError):
                    p.heartbeat()
            p.disconnect()
            self.assertFalse(p.owned)
            c.port = port
            p.reconnect()
            self.assertGreaterEqual(p.heartbeat(), 0)
        finally:
            c.port = port
            p.end_session()

    def test_ai_diagnostics(self):
        from assistant import AIAssistant
        c = self.client()
        p = ProxyManager(c, port=0)
        ai = AIAssistant(c, p)
        self.assertEqual(ai.classify("проверь соединение"), "diagnostic")
        self.assertEqual(ai.classify("неверный пароль"), "login")
        self.assertEqual(ai.classify("скорость загрузки"), "traffic")
        self.assertEqual(ai.classify("космические котики"), "unknown")
        self.assertIn("MySQL: необходимые таблицы доступны", ai.diagnose("Русский"))
        self.server.db.health_ok = False
        self.server.health_time = -100.0
        try:
            self.assertIn("MySQL: нет доступа", ai.diagnose("Русский"))
        finally:
            self.server.db.health_ok = True
            self.server.health_time = -100.0
        bad = AIAssistant(self.client(False, self.altca), p)
        self.assertIn("Проверка сертификата TLS не прошла", bad.diagnose("Русский"))
        c.logout()

    def test_malformed_frame(self):
        c = self.client(False)
        with c.connect() as sock:
            sock.sendall(HEADER.pack(DATA, 999999))
            with self.assertRaises((EOFError, OSError)):
                recv_frame(sock)


if __name__ == "__main__":
    unittest.main()

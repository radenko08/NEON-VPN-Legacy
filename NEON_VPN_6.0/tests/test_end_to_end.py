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
from Server.make_certificates import generate
from proxy_engine import NetworkClient, ProxyManager
from Common.protocol import recv_exact, send_json, recv_json, recv_frame, HEADER, DATA


class TestDatabase:
    """In-memory test double. Production uses Server.main.Database/MySQL."""
    def __init__(self):
        self.users = {}

    def register(self, username, password):
        if username in self.users:
            return False
        self.users[username] = hashlib.sha256(password.encode()).digest()
        return True

    def login(self, username, password):
        return self.users.get(username) == hashlib.sha256(password.encode()).digest()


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

    def test_malformed_frame(self):
        c = self.client(False)
        with c.connect() as sock:
            sock.sendall(HEADER.pack(DATA, 999999))
            with self.assertRaises((EOFError, OSError)):
                recv_frame(sock)


if __name__ == "__main__":
    unittest.main()

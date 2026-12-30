"""Local SOCKS5 CONNECT adapter and custom encrypted NEON/1 TCP client."""
import hashlib
import http.client
import os
import ipaddress
from pathlib import Path
import socket
import socketserver
import ssl
import struct
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Common.config import HOST, PORT, CA, PROXY_PORT, SERVER_NAME
from Common.protocol import DATA, recv_exact, recv_frame, send_json, recv_json, relay


class SessionExpired(RuntimeError):
    pass


class NetworkClient:
    def __init__(self, host=HOST, port=PORT, ca=CA):
        self.host, self.port, self.ca = host, port, Path(ca)
        self.token = None
        self.profile = {}

    def connect(self):
        if not self.ca.is_file():
            raise RuntimeError("Missing trusted certificate. Run Server/make_certificates.py first.")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_verify_locations(cafile=str(self.ca))
        raw = socket.create_connection((self.host, self.port), timeout=10)
        try:
            return context.wrap_socket(raw, server_hostname=SERVER_NAME)
        except Exception:
            raw.close()
            raise

    def request(self, op, **data):
        with self.connect() as sock:
            send_json(sock, {"version": 1, "op": op, **data})
            return recv_json(sock)

    def authenticate(self, op, username, password):
        response = self.request(op, username=username, password=password)
        if op == "login" and response.get("code") == 200:
            token = response.get("token")
            if not isinstance(token, str) or not token:
                raise ValueError("Invalid login response: no session token")
            self.token = token
            self.profile = response.get("profile", {})
        return int(response.get("code", 0)), str(response.get("message", ""))

    def logout(self):
        token, self.token = self.token, None
        self.profile = {}
        if token:
            return self.request("logout", token=token)

    def probe(self):
        started = time.monotonic()
        with self.connect() as sock:
            send_json(sock, {"version": 1, "op": "probe", "token": self.token})
            reply = recv_json(sock)
            if reply.get("code") == 401:
                raise SessionExpired("Session expired. Log in again.")
            if reply.get("code") != 200:
                raise RuntimeError(reply.get("message", "Probe failed"))
            if reply.get("size") != 256 * 1024:
                raise ValueError("Invalid sample size")
            digest = hashlib.sha256()
            total = 0
            while total < reply["size"]:
                kind, payload = recv_frame(sock)
                if kind != DATA or total + len(payload) > reply["size"]:
                    raise ValueError("Invalid sample frame")
                total += len(payload)
                digest.update(payload)
            if digest.hexdigest() != reply.get("sha256"):
                raise ValueError("Sample checksum mismatch")
        return total, time.monotonic() - started

    def health(self):
        started = time.monotonic()
        response = self.request("health")
        if response.get("code") != 200 or response.get("service") != "NEON/1":
            raise RuntimeError("Invalid NEON health response")
        return response, (time.monotonic() - started) * 1000

    def authenticated(self, op, **data):
        response = self.request(op, token=self.token, **data)
        if response.get("code") == 401:
            raise SessionExpired("Session expired. Log in again.")
        if response.get("code") != 200:
            raise RuntimeError(response.get("message", "Request rejected"))
        return response

    def ping(self):
        started = time.monotonic()
        self.authenticated("ping")
        return (time.monotonic() - started) * 1000

    def save_settings(self, theme, language, auto_reconnect):
        response = self.authenticated("settings", theme=theme, language=language,
                                      auto_reconnect=auto_reconnect)
        self.profile = response.get("profile", {})
        return self.profile

    def open(self, host, port):
        sock = self.connect()
        try:
            send_json(sock, {"version": 1, "op": "open", "token": self.token, "host": host, "port": port})
            result = recv_json(sock)
            if result.get("code") != 200:
                raise RuntimeError(result.get("message", "Destination unavailable"))
            return sock
        except Exception:
            sock.close()
            raise


class SocksHandler(socketserver.BaseRequestHandler):
    def reply(self, code):
        self.request.sendall(bytes([5, code, 0, 1, 0, 0, 0, 0, 0, 0]))

    def handle(self):
        sock = self.request
        sock.settimeout(10)
        try:
            version, count = recv_exact(sock, 2)
            methods = recv_exact(sock, count)
            if version != 5 or 0 not in methods:
                sock.sendall(b"\x05\xff")
                return
            sock.sendall(b"\x05\x00")
            ver, cmd, reserved, atyp = recv_exact(sock, 4)
            if ver != 5 or reserved != 0:
                self.reply(1)
                return
            if cmd != 1:
                self.reply(7)  # CONNECT only, not UDP/BIND
                return
            if atyp == 1:
                host = str(ipaddress.IPv4Address(recv_exact(sock, 4)))
            elif atyp == 4:
                host = str(ipaddress.IPv6Address(recv_exact(sock, 16)))
            elif atyp == 3:
                host = recv_exact(sock, recv_exact(sock, 1)[0]).decode("idna")
            else:
                self.reply(8)
                return
            port = struct.unpack("!H", recv_exact(sock, 2))[0]
            if self.server.stop.is_set():
                return
            try:
                upstream = self.server.manager.network.open(host, port)
            except (OSError, ValueError, RuntimeError, EOFError):
                self.reply(4)
                return
            with upstream:
                self.server.change_active(1)
                try:
                    self.reply(0)
                    relay(sock, upstream, stop=self.server.stop.is_set, count=lambda up, down: self.server.manager.count(up, down) if not self.server.stop.is_set() else None)
                finally:
                    self.server.change_active(-1)
        except (OSError, ValueError, EOFError):
            return


class SocksServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    def __init__(self, addr, manager):
        self.manager = manager
        self.stop = manager.stop
        self.slots = threading.BoundedSemaphore(32)
        self.active = 0
        self.active_lock = threading.Lock()
        super().__init__(addr, SocksHandler)

    def change_active(self, delta):
        with self.active_lock:
            self.active += delta

    def active_count(self):
        with self.active_lock:
            return self.active

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class ProxyManager:
    def __init__(self, network, port=PROXY_PORT):
        self.network = network
        self.port = port
        self.stop = threading.Event()
        self.server = None
        self.thread = None
        self.lock = threading.Lock()
        self.upload = self.download = 0

    @property
    def owned(self):
        return self.server is not None

    def elapsed(self, started):
        if started is None:
            return "00:00:00"
        seconds = int(time.monotonic() - started)
        return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"

    def count(self, up, down):
        with self.lock:
            self.upload += up
            self.download += down

    def stats(self):
        with self.lock:
            return self.upload, self.download

    def connect(self, reset_stats=True):
        if self.owned:
            raise RuntimeError("Proxy is already active")
        result = self.network.probe()
        self.stop = threading.Event()
        if reset_stats:
            with self.lock:
                self.upload = self.download = 0
        server = SocksServer(("127.0.0.1", self.port), self)
        self.server = server
        self.port = server.server_address[1]
        self.thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .2}, daemon=True)
        self.thread.start()
        return result

    def active_count(self):
        server = self.server
        return server.active_count() if server is not None else 0

    def heartbeat(self):
        if not self.owned or self.thread is None or not self.thread.is_alive():
            raise RuntimeError("Local proxy is stopped")
        return self.network.ping()

    def reconnect(self):
        self.disconnect()
        return self.connect(reset_stats=False)

    def verify(self):
        if not self.owned or self.thread is None or not self.thread.is_alive():
            raise RuntimeError("Local proxy is stopped")
        return self.network.probe()

    def web_test(self, host=None, port=None):
        """Perform a real HTTP request through the local SOCKS5 proxy."""
        if not self.owned:
            raise RuntimeError("Connect the proxy first.")
        if host is None:
            lab = os.getenv("NEON_DEMO_TARGET") == "1"
            host, port = ("127.0.0.1", 8080) if lab else ("example.com", 80)
        name = host.encode("idna")
        with socket.create_connection(("127.0.0.1", self.port), timeout=12) as sock:
            sock.sendall(b"\x05\x01\x00")
            if recv_exact(sock, 2) != b"\x05\x00":
                raise RuntimeError("SOCKS5 negotiation failed")
            sock.sendall(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + struct.pack("!H", port))
            if recv_exact(sock, 10)[1] != 0:
                raise RuntimeError("Proxy could not open the web destination.")
            sock.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii"))
            response = http.client.HTTPResponse(sock)
            response.begin()
            body = response.read(65536)
            return response.status, len(body)

    def disconnect(self):
        if not self.owned:
            return
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.server = None
        self.thread = None

    def end_session(self):
        self.disconnect()
        try:
            return self.network.logout()
        finally:
            with self.lock:
                self.upload = self.download = 0

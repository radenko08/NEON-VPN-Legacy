"""NEON TCP server: own protocol, MySQL credentials, TLS and authenticated relay."""
import ipaddress
import os
from pathlib import Path
import secrets
import socket
import socketserver
import ssl
import sys
import threading
import time
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Common.config import BIND, PORT, CERT, KEY
from Common.protocol import send_json, recv_json, send_frame, DATA, MAX_DATA, relay

SAMPLE_SIZE = 256 * 1024
TOKEN_TTL = 8 * 3600


class Database:
    def execute(self, query, values, fetch=False):
        import mysql.connector
        db = mysql.connector.connect(host=os.getenv("VPN_DB_HOST", "127.0.0.1"),
                                     port=int(os.getenv("VPN_DB_PORT", "3306")),
                                     user=os.getenv("VPN_DB_USER", "vpn_user"),
                                     password=os.environ["VPN_DB_PASSWORD"], database="VPN",
                                     connection_timeout=5)
        try:
            with db.cursor() as cursor:
                cursor.execute(query, values)
                if fetch:
                    return cursor.fetchone()
                db.commit()
        finally:
            db.close()

    def register(self, username, password):
        import mysql.connector
        from werkzeug.security import generate_password_hash
        try:
            self.execute("INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                         (username, generate_password_hash(password)))
            return True
        except mysql.connector.IntegrityError:
            return False

    def login(self, username, password):
        from werkzeug.security import check_password_hash
        row = self.execute("SELECT password_hash FROM users WHERE username = %s", (username,), True)
        return bool(row and check_password_hash(row[0], password))


class Sessions:
    def __init__(self):
        self.lock = threading.Lock()
        self.tokens = {}

    def create(self, username):
        with self.lock:
            now = time.monotonic()
            self.tokens = {k: v for k, v in self.tokens.items() if v[1] > now}
            if len(self.tokens) >= 512:
                raise RuntimeError("Too many sessions")
            token = secrets.token_urlsafe(32)
            self.tokens[token] = (username, now + TOKEN_TTL)
            return token

    def valid(self, token):
        if not isinstance(token, str):
            return False
        with self.lock:
            data = self.tokens.get(token)
            return bool(data and data[1] > time.monotonic())

    def revoke(self, token):
        if isinstance(token, str):
            with self.lock:
                self.tokens.pop(token, None)


def open_target(host, port, lab_port=None):
    """Restrict egress to public web addresses. Opt-in lab port is localhost only."""
    if not isinstance(host, str) or not 1 <= len(host) <= 253 or not isinstance(port, int) or isinstance(port, bool):
        raise ValueError("Invalid target")
    if host == "127.0.0.1" and lab_port is not None and port == lab_port:
        return socket.create_connection((host, port), timeout=8)
    if port not in (80, 443):
        raise PermissionError("Only public HTTP/HTTPS TCP destinations are permitted")
    last = None
    # Resolve on server and connect only to the validated numeric address.
    for family, socktype, proto, _, address in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(address[0])
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback:
            continue
        upstream = socket.socket(family, socktype, proto)
        upstream.settimeout(8)
        try:
            upstream.connect(address)
            return upstream
        except OSError as exc:
            last = exc
            upstream.close()
    if last:
        raise OSError("Destination unavailable") from last
    raise PermissionError("Non-public destinations are not allowed")


class Handler(socketserver.BaseRequestHandler):
    def reply(self, sock, code, message, **kwargs):
        send_json(sock, {"code": code, "message": message, **kwargs})

    def handle(self):
        self.request.settimeout(10)
        try:
            with self.server.context.wrap_socket(self.request, server_side=True) as sock:
                try:
                    req = recv_json(sock)
                    if req.get("version") != 1:
                        self.reply(sock, 400, "Unsupported protocol version")
                        return
                    op = req.get("op")
                    if op in ("register", "login"):
                        username, password = req.get("username"), req.get("password")
                        if not isinstance(username, str) or not isinstance(password, str):
                            self.reply(sock, 400, "Invalid credentials")
                            return
                        username = username.strip()
                        if not 1 <= len(username) <= 50 or not 1 <= len(password) <= 256:
                            self.reply(sock, 400, "Invalid credential length")
                            return
                        if op == "register":
                            if len(password) < 8:
                                self.reply(sock, 400, "Password must contain at least 8 characters")
                            elif self.server.db.register(username, password):
                                self.reply(sock, 201, "Account created successfully")
                            else:
                                self.reply(sock, 409, "Username already exists")
                        elif self.server.db.login(username, password):
                            token = self.server.sessions.create(username)
                            self.reply(sock, 200, "Login successful", token=token)
                        else:
                            self.reply(sock, 401, "Invalid username or password")
                        return
                    token = req.get("token")
                    if not self.server.sessions.valid(token):
                        self.reply(sock, 401, "Session expired or invalid. Log in again.")
                        return
                    if op == "logout":
                        self.server.sessions.revoke(token)
                        self.reply(sock, 200, "Logged out")
                    elif op == "probe":
                        # Real binary transfer, independent of the browser path.
                        payload = os.urandom(SAMPLE_SIZE)
                        self.reply(sock, 200, "TCP data sample", size=len(payload),
                                   sha256=hashlib.sha256(payload).hexdigest())
                        for offset in range(0, len(payload), MAX_DATA):
                            send_frame(sock, DATA, payload[offset:offset + MAX_DATA])
                        print(f"PROBE: sent {len(payload)} bytes to {self.client_address[0]}", flush=True)
                    elif op == "open":
                        try:
                            upstream = open_target(req.get("host"), req.get("port"), self.server.lab_port)
                        except (OSError, ValueError):
                            self.reply(sock, 403, "Target rejected or unavailable")
                            return
                        with upstream:
                            self.reply(sock, 200, "Target connected")
                            print(f"OPEN: authenticated TCP stream to {req['host']}:{req['port']}", flush=True)
                            totals = [0, 0]
                            def count(up, down):
                                totals[0] += down
                                totals[1] += up
                            try:
                                relay(upstream, sock, stop=lambda: not self.server.sessions.valid(token), count=count)
                            finally:
                                print(f"CLOSE: {totals[0]} bytes sent to destination, {totals[1]} bytes received", flush=True)
                    else:
                        self.reply(sock, 400, "Unknown command")
                except (ValueError, EOFError, OSError):
                    # A malformed or closed stream is terminated, never forwarded as commands.
                    return
                except Exception as exc:
                    print(f"Server operation failed: {type(exc).__name__}", flush=True)
                    try:
                        self.reply(sock, 503, "Server or database unavailable")
                    except OSError:
                        pass
        except (OSError, ssl.SSLError):
            return


class NeonServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    def __init__(self, addr, context, db, lab_port=None):
        self.context = context
        self.db = db
        self.lab_port = lab_port
        self.sessions = Sessions()
        self.slots = threading.BoundedSemaphore(64)
        super().__init__(addr, Handler)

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


def tls_context(cert=CERT, key=KEY):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(str(cert), str(key))
    return context


if __name__ == "__main__":
    if "VPN_DB_PASSWORD" not in os.environ:
        raise SystemExit("Set VPN_DB_PASSWORD first.")
    if not CERT.exists() or not KEY.exists():
        raise SystemExit("Run: python Server/make_certificates.py")
    # Optional and off by default; meant for Server/demo_site.py.
    lab_port = 8080 if os.getenv("NEON_DEMO_TARGET") == "1" else None
    with NeonServer((BIND, PORT), tls_context(), Database(), lab_port) as server:
        print(f"NEON/1 listening on {BIND}:{PORT} (TCP + TLS)", flush=True)
        server.serve_forever()

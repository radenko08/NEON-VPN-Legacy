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
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Common.config import BIND, PORT, CERT, KEY
from Common.protocol import send_json, recv_json, send_frame, DATA, MAX_DATA, relay
from Server.features import LoginLimiter, Metrics

SAMPLE_SIZE = 256 * 1024
TOKEN_TTL = 8 * 3600


class Database:
    def execute(self, query, values=(), fetch=False, many=False):
        import mysql.connector
        db = mysql.connector.connect(host=os.getenv("VPN_DB_HOST", "127.0.0.1"),
                                     port=int(os.getenv("VPN_DB_PORT", "3306")),
                                     user=os.getenv("VPN_DB_USER", "vpn_user"),
                                     password=os.environ["VPN_DB_PASSWORD"], database="VPN",
                                     connection_timeout=5)
        try:
            with db.cursor() as cursor:
                cursor.execute(query, values)
                if many:
                    return cursor.fetchall()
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
        return bool(row and isinstance(row[0], str) and check_password_hash(row[0], password))


    def health(self):
        for table in ("users", "neon_profiles", "neon_history"):
            self.execute(f"SELECT 1 FROM {table} LIMIT 1", fetch=True)
        return True

    def record_login(self, username):
        self.execute(
            """INSERT INTO neon_profiles (user_id, last_login)
               SELECT id, UTC_TIMESTAMP() FROM users WHERE username = %s
               ON DUPLICATE KEY UPDATE last_login = UTC_TIMESTAMP()""", (username,))
        return self.profile(username)

    def profile(self, username):
        row = self.execute(
            """SELECT u.username, p.theme, p.language, p.auto_reconnect, p.is_admin, p.last_login
               FROM users u JOIN neon_profiles p ON p.user_id = u.id
               WHERE u.username = %s""", (username,), fetch=True)
        if not row:
            raise RuntimeError("User profile unavailable")
        return {"username": row[0], "theme": row[1], "language": row[2],
                "auto_reconnect": bool(row[3]), "is_admin": bool(row[4]),
                "last_login": str(row[5]) if row[5] else None}

    def save_settings(self, username, theme, language, auto_reconnect):
        self.execute(
            """UPDATE neon_profiles p JOIN users u ON p.user_id = u.id
               SET p.theme = %s, p.language = %s, p.auto_reconnect = %s
               WHERE u.username = %s""", (theme, language, auto_reconnect, username))
        return self.profile(username)

    def record_history(self, username, started_at, duration, up, down, outcome):
        self.execute(
            """INSERT INTO neon_history
               (user_id, started_at, duration_seconds, bytes_up, bytes_down, outcome)
               SELECT id, %s, %s, %s, %s, %s FROM users WHERE username = %s""",
            (started_at, duration, up, down, outcome, username))

    def history(self, username):
        rows = self.execute(
            """SELECT h.started_at, h.duration_seconds, h.bytes_up, h.bytes_down, h.outcome
               FROM neon_history h JOIN users u ON h.user_id = u.id
               WHERE u.username = %s ORDER BY h.id DESC LIMIT 20""",
            (username,), many=True)
        totals = self.execute(
            """SELECT COUNT(*), COALESCE(SUM(h.bytes_up), 0), COALESCE(SUM(h.bytes_down), 0)
               FROM neon_history h JOIN users u ON h.user_id = u.id WHERE u.username = %s""",
            (username,), fetch=True)
        return {"streams": int(totals[0]), "bytes_up": int(totals[1]), "bytes_down": int(totals[2]),
                "history": [{"started_at": str(r[0]), "duration_seconds": int(r[1]),
                             "bytes_up": int(r[2]), "bytes_down": int(r[3]), "outcome": r[4]}
                            for r in rows]}

    def user_count(self):
        row = self.execute("SELECT COUNT(*) FROM users", fetch=True)
        return int(row[0])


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

    def user(self, token):
        if not isinstance(token, str):
            return None
        with self.lock:
            data = self.tokens.get(token)
            if data and data[1] > time.monotonic():
                return data[0]
            self.tokens.pop(token, None)
            return None

    def valid(self, token):
        return self.user(token) is not None

    def revoke(self, token):
        if isinstance(token, str):
            with self.lock:
                self.tokens.pop(token, None)

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            self.tokens = {k: v for k, v in self.tokens.items() if v[1] > now}
            counts = {}
            for username, _ in self.tokens.values():
                counts[username] = counts.get(username, 0) + 1
            return counts

    def revoke_user(self, username, keep=None):
        with self.lock:
            matching = [token for token, (name, _) in self.tokens.items()
                        if name.casefold() == username.casefold() and token != keep]
            for token in matching:
                del self.tokens[token]
            return len(matching)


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
                    if op == "health":
                        self.reply(sock, 200, "NEON server online",
                                   service="NEON/1", database=self.server.database_health())
                        return
                    if op in ("register", "login"):
                        username, password = req.get("username"), req.get("password")
                        if not isinstance(username, str) or not isinstance(password, str):
                            self.reply(sock, 400, "Invalid credentials")
                            return
                        username = username.strip()
                        if not 1 <= len(username) <= 50 or not 1 <= len(password) <= 256:
                            self.reply(sock, 400, "Invalid credential length")
                            return
                        retry = self.server.limiter.allow(self.client_address[0], username, op)
                        if retry:
                            self.server.metrics.event("rate_limited")
                            self.reply(sock, 429, f"Too many attempts. Retry in {retry} seconds.", retry_after=retry)
                            return
                        if op == "register":
                            if len(password) < 8:
                                self.reply(sock, 400, "Password must contain at least 8 characters")
                            elif self.server.db.register(username, password):
                                self.reply(sock, 201, "Account created successfully")
                            else:
                                self.reply(sock, 409, "Username already exists")
                        elif self.server.db.login(username, password):
                            profile = self.server.db.record_login(username)
                            token = self.server.sessions.create(profile["username"])
                            self.reply(sock, 200, "Login successful", token=token, profile=profile)
                        else:
                            self.server.metrics.event("login_failed")
                            self.reply(sock, 401, "Invalid username or password")
                        return
                    token = req.get("token")
                    username = self.server.sessions.user(token)
                    if username is None:
                        self.reply(sock, 401, "Session expired or invalid. Log in again.")
                        return
                    if op == "logout":
                        self.server.sessions.revoke(token)
                        self.reply(sock, 200, "Logged out")
                    elif op == "ping":
                        self.reply(sock, 200, "Authenticated TCP heartbeat", service="NEON/1")
                    elif op == "profile":
                        self.reply(sock, 200, "Profile", profile=self.server.db.profile(username))
                    elif op == "settings":
                        theme, language, reconnect = req.get("theme"), req.get("language"), req.get("auto_reconnect")
                        if theme not in ("Dark", "Light") or language not in ("English", "Русский", "עברית") or type(reconnect) is not bool:
                            self.reply(sock, 400, "Invalid settings")
                        else:
                            profile = self.server.db.save_settings(username, theme, language, reconnect)
                            self.reply(sock, 200, "Settings saved", profile=profile)
                    elif op == "history":
                        self.reply(sock, 200, "Your connection history", **self.server.db.history(username))
                    elif op == "sessions":
                        count = self.server.sessions.snapshot().get(username, 0)
                        self.reply(sock, 200, "Your sessions", active_sessions=count)
                    elif op == "revoke_others":
                        count = self.server.sessions.revoke_user(username, keep=token)
                        self.reply(sock, 200, "Other sessions revoked", revoked=count)
                    elif op in ("admin_stats", "admin_revoke"):
                        if not self.server.db.profile(username)["is_admin"]:
                            self.reply(sock, 403, "Administrator access required")
                        elif op == "admin_stats":
                            counts = self.server.sessions.snapshot()
                            self.reply(sock, 200, "Server statistics", registered_users=self.server.db.user_count(),
                                       active_sessions=sum(counts.values()), users=[{"username": u, "sessions": n}
                                           for u, n in sorted(counts.items())[:30]], **self.server.metrics.snapshot())
                        else:
                            target = req.get("username")
                            if not isinstance(target, str) or not 1 <= len(target) <= 50:
                                self.reply(sock, 400, "Invalid username")
                            else:
                                count = self.server.sessions.revoke_user(target, keep=token)
                                self.server.metrics.event("admin_revoke")
                                self.reply(sock, 200, "Sessions revoked", revoked=count)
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
                            print("OPEN: authenticated TCP stream", flush=True)
                            totals = [0, 0]
                            started = time.monotonic()
                            started_at = datetime.now(timezone.utc).replace(tzinfo=None)
                            outcome = "closed"
                            self.server.metrics.stream_open()

                            def count(up, down):
                                totals[0] += down
                                totals[1] += up
                                self.server.metrics.traffic(down, up)

                            try:
                                relay(upstream, sock, stop=lambda: not self.server.sessions.valid(token), count=count)
                                if not self.server.sessions.valid(token):
                                    outcome = "revoked"
                            except (OSError, EOFError, ValueError):
                                outcome = "interrupted"
                                raise
                            finally:
                                self.server.metrics.stream_close()
                                try:
                                    self.server.db.record_history(username, started_at,
                                        int(time.monotonic() - started), totals[0], totals[1], outcome)
                                except Exception:
                                    self.server.metrics.event("history_write_failed")
                                print(f"CLOSE: {totals[0]} bytes sent, {totals[1]} bytes received", flush=True)
                    else:
                        self.reply(sock, 400, "Unknown command")
                except (ValueError, EOFError, OSError):
                    # A malformed or closed stream is terminated, never forwarded as commands.
                    return
                except Exception as exc:
                    self.server.metrics.event("operation_failed")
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
        self.limiter = LoginLimiter()
        self.metrics = Metrics()
        self.health_lock = threading.Lock()
        self.health_time = -100.0
        self.health_result = False
        self.slots = threading.BoundedSemaphore(64)
        super().__init__(addr, Handler)

    def database_health(self):
        with self.health_lock:
            if time.monotonic() - self.health_time >= 5:
                try:
                    self.health_result = bool(self.db.health())
                except Exception:
                    self.health_result = False
                self.health_time = time.monotonic()
            return self.health_result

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

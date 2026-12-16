import os
import json
import threading
import socketserver
from pathlib import Path
from getpass import getpass
import mysql.connector
from flask import Flask, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from cryptography.fernet import Fernet, InvalidToken

app = Flask(__name__)
TCP_HOST = "127.0.0.1"
TCP_PORT = 5001
KEY_FILE = Path(__file__).resolve().parent.parent / "neon.key"
DEMO_SERVERS = ("Germany", "Netherlands", "USA")


class Database:
    @staticmethod
    def connection():
        return mysql.connector.connect(host="127.0.0.1", port=3306, user="vpn_user", password=os.environ["VPN_DB_PASSWORD"], database="VPN")

    def execute(self, query, values, fetch=False):
        db = self.connection()
        cursor = None
        try:
            cursor = db.cursor()
            cursor.execute(query, values)
            if fetch:
                return cursor.fetchone()
            db.commit()
        finally:
            if cursor is not None:
                cursor.close()
            db.close()


class EncryptionManager:
    def __init__(self):
        self.cipher = Fernet(KEY_FILE.read_bytes().strip())

    def encrypt(self, data):
        return self.cipher.encrypt(json.dumps(data).encode()).decode()

    def decrypt(self, token):
        return json.loads(self.cipher.decrypt(token.encode(), ttl=60))


database = Database()


def credentials():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Invalid data")
    if not isinstance(data.get("token"), str):
        raise ValueError("Missing token")
    data = EncryptionManager().decrypt(data["token"])
    if not isinstance(data, dict):
        raise ValueError("Invalid data")
    username = data.get("username")
    password = data.get("password")
    if not isinstance(username, str):
        raise ValueError("Invalid username")
    if not isinstance(password, str):
        raise ValueError("Invalid password")
    return username.strip(), password


@app.post("/register")
def register():
    try:
        username, password = credentials()
    except (InvalidToken, ValueError, TypeError):
        return jsonify(message="Invalid encrypted request"), 400
    if not username or len(username) > 50:
        return jsonify(message="Username must contain 1-50 characters"), 400
    if len(password) < 8:
        return jsonify(message="Password must contain at least 8 characters"), 400
    try:
        database.execute("INSERT INTO users (username, password_hash) VALUES (%s, %s)", (username, generate_password_hash(password)))
        return jsonify(message="Account created successfully"), 201
    except mysql.connector.IntegrityError:
        return jsonify(message="Username already exists"), 409
    except mysql.connector.Error:
        return jsonify(message="Database unavailable"), 503


@app.post("/login")
def login():
    try:
        username, password = credentials()
    except (InvalidToken, ValueError, TypeError):
        return jsonify(message="Invalid encrypted request"), 400
    if not username or len(username) > 50 or not password:
        return jsonify(message="Enter username and password"), 400
    try:
        row = database.execute("SELECT password_hash FROM users WHERE username = %s", (username,), True)
        password_hash = row[0] if row else None
        if isinstance(password_hash, str):
            if check_password_hash(password_hash, password):
                return jsonify(message="Login successful"), 200
        return jsonify(message="Invalid username or password"), 401
    except mysql.connector.Error:
        return jsonify(message="Database unavailable"), 503


class TCPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            token = self.rfile.readline(16385)
            if not token.endswith(b"\n") or len(token) > 16384:
                return

            encryption = EncryptionManager()
            data = encryption.decrypt(token.strip().decode())

            if not isinstance(data, dict):
                return
            if not isinstance(data.get("request_id"), str):
                return

            action = data.get("action")
            result = {"request_id": data["request_id"], "action": action, "ok": False}

            if action == "ping":
                result.update(ok=True, message="TCP server online")
            elif action == "demo_connect" and data.get("server") in DEMO_SERVERS:
                result.update(ok=True, server=data["server"], message="Demo server selected")
            else:
                result["message"] = "Invalid TCP command or server"

            self.wfile.write((encryption.encrypt(result) + "\n").encode())
            print("TCP request:", action, flush=True)
        except (InvalidToken, ValueError, TypeError, OSError):
            return


class TCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def create_handler(connection, address, server):
    return TCPHandler(connection, address, server)


if __name__ == "__main__":
    if not KEY_FILE.exists():
        try:
            with KEY_FILE.open("xb") as file:
                file.write(Fernet.generate_key())
        except FileExistsError:
            pass

    EncryptionManager()

    if not os.environ.get("VPN_DB_PASSWORD"):
        os.environ["VPN_DB_PASSWORD"] = getpass("MySQL password: ")

    tcp_server = TCPServer((TCP_HOST, TCP_PORT), create_handler)
    threading.Thread(target=tcp_server.serve_forever, daemon=True).start()
    print(f"TCP server running on {TCP_HOST}:{TCP_PORT}", flush=True)

    try:
        app.run(host="127.0.0.1", port=5000, debug=False)
    finally:
        tcp_server.shutdown()
        tcp_server.server_close()

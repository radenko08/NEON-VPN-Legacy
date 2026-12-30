from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.getenv("NEON_PORT", "5443"))
HOST = os.getenv("NEON_HOST", "127.0.0.1")
BIND = os.getenv("NEON_BIND", "127.0.0.1")
CA = Path(os.getenv("NEON_CA", str(ROOT / "Client" / "neon-ca.pem")))
CERT = Path(os.getenv("NEON_CERT", str(ROOT / "Server" / "neon-server.pem")))
KEY = Path(os.getenv("NEON_TLS_KEY", str(ROOT / "Server" / "neon-server.key")))
PROXY_PORT = int(os.getenv("NEON_PROXY_PORT", "1080"))
SERVER_NAME = "neon-server"

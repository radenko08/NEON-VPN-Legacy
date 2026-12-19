"""Small server-side web page for an offline proxy demonstration."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone
import secrets


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (f"<!doctype html><html><meta charset='utf-8'><title>NEON TCP demo</title>"
                f"<h1>NEON PROXY: SERVER RESPONSE</h1><p>Generated on the destination server.</p>"
                f"<p>Time (UTC): {datetime.now(timezone.utc).isoformat()}</p>"
                f"<p>Response ID: {secrets.token_hex(8)}</p></html>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("Demo site listening on server localhost:8080", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8080), Handler).serve_forever()

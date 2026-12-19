"""NEON/1: self-written binary framing over TCP, protected by standard TLS."""
import json
import struct
import socket
import ssl
import select
import time

JSON, DATA, EOF = 1, 2, 3
HEADER = struct.Struct("!BI")
MAX_DATA = 64 * 1024
MAX_JSON = 16 * 1024
BUFFER = 256 * 1024


def recv_exact(sock, count):
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise EOFError("Connection closed before the complete frame")
        buf.extend(chunk)
    return bytes(buf)


def frame(kind, payload=b""):
    limit = {JSON: MAX_JSON, DATA: MAX_DATA, EOF: 0}.get(kind)
    if limit is None or len(payload) > limit or (kind == DATA and not payload):
        raise ValueError("Invalid frame type or length")
    return HEADER.pack(kind, len(payload)) + payload


def send_frame(sock, kind, payload=b""):
    sock.sendall(frame(kind, payload))


def recv_frame(sock):
    kind, size = HEADER.unpack(recv_exact(sock, HEADER.size))
    limit = {JSON: MAX_JSON, DATA: MAX_DATA, EOF: 0}.get(kind)
    if limit is None or size > limit or (kind == DATA and not size):
        raise ValueError("Invalid frame type or length")
    return kind, recv_exact(sock, size)


def send_json(sock, obj):
    send_frame(sock, JSON, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def recv_json(sock):
    kind, data = recv_frame(sock)
    if kind != JSON:
        raise ValueError("Expected a JSON control frame")
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def relay(raw, tunnel, stop=lambda: False, count=lambda up, down: None, idle=120):
    """Full-duplex DATA/EOF frames. One event loop owns the TLS socket.
    raw EOF is propagated as a framed EOF, allowing TCP half-close.
    Memory is bounded; stop() cancels a stream on logout or shutdown.
    count() receives bytes read from the raw side and delivered to it.
    """
    raw.setblocking(False)
    tunnel.setblocking(False)
    to_raw = bytearray()
    to_tls = bytearray()
    incoming = bytearray()
    chunk_to_send = b""
    local_eof = remote_eof = raw_write_closed = False
    ssl_read_wants_write = ssl_write_wants_read = False
    last = time.monotonic()

    while not stop():
        if time.monotonic() - last >= idle:
            return
        if remote_eof and not to_raw and not raw_write_closed:
            try:
                raw.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            raw_write_closed = True
        if local_eof and remote_eof and not to_raw and not to_tls and not chunk_to_send:
            return

        readers, writers = [], []
        if not local_eof and len(to_tls) < BUFFER:
            readers.append(raw)
        if to_raw:
            writers.append(raw)
        want_tls_read = not remote_eof and len(to_raw) < BUFFER
        want_tls_write = bool(to_tls or chunk_to_send)
        if (want_tls_read and not ssl_read_wants_write) or ssl_write_wants_read:
            readers.append(tunnel)
        if (want_tls_write and not ssl_write_wants_read) or ssl_read_wants_write:
            writers.append(tunnel)
        pending = want_tls_read and not ssl_read_wants_write and tunnel.pending() > 0
        readable, writable, _ = select.select(readers, writers, [], 0 if pending else 0.5)

        if raw in readable:
            try:
                data = raw.recv(MAX_DATA)
            except BlockingIOError:
                data = None
            if data is not None:
                if data:
                    to_tls.extend(frame(DATA, data))
                    count(len(data), 0)
                else:
                    local_eof = True
                    to_tls.extend(frame(EOF))
                last = time.monotonic()

        if raw in writable and to_raw:
            try:
                n = raw.send(to_raw)
            except BlockingIOError:
                n = 0
            if n:
                del to_raw[:n]
                count(0, n)
                last = time.monotonic()

        if want_tls_write and (tunnel in writable or (ssl_write_wants_read and tunnel in readable)):
            try:
                if not chunk_to_send:
                    chunk_to_send = bytes(to_tls[:MAX_DATA])
                n = tunnel.send(chunk_to_send)
                if n <= 0:
                    raise OSError("TLS stream closed")
                del to_tls[:n]
                chunk_to_send = b""
                ssl_write_wants_read = False
                last = time.monotonic()
            except ssl.SSLWantReadError:
                ssl_write_wants_read = True
            except (ssl.SSLWantWriteError, BlockingIOError):
                ssl_write_wants_read = False

        if want_tls_read and (tunnel in readable or pending or (ssl_read_wants_write and tunnel in writable)):
            try:
                data = tunnel.recv(MAX_DATA)
                ssl_read_wants_write = False
            except ssl.SSLWantWriteError:
                ssl_read_wants_write = True
                data = None
            except (ssl.SSLWantReadError, BlockingIOError):
                ssl_read_wants_write = False
                data = None
            if data is not None:
                if not data:
                    raise EOFError("Tunnel closed without EOF frame")
                incoming.extend(data)
                last = time.monotonic()
                while len(incoming) >= HEADER.size:
                    kind, size = HEADER.unpack_from(incoming)
                    if kind not in (DATA, EOF) or size > MAX_DATA or (kind == EOF and size) or (kind == DATA and not size):
                        raise ValueError("Invalid relay frame")
                    end = HEADER.size + size
                    if len(incoming) < end:
                        break
                    if remote_eof:
                        raise ValueError("Data after EOF")
                    if kind == EOF:
                        remote_eof = True
                    else:
                        to_raw.extend(incoming[HEADER.size:end])
                    del incoming[:end]
                if remote_eof and incoming:
                    raise ValueError("Trailing bytes after EOF")

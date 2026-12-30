# NEON VPN 7.0 — Monitoring & Security Update

Educational Python TCP proxy, built on NEON 6.0. Uses a custom NEON/1
framing protocol over verified TLS, SOCKS5 CONNECT, MySQL authentication,
and a multilingual CustomTkinter interface. It is not a system-wide VPN.

## What's new in 7.0

- Real transfer-rate chart, traffic counters, latency and active streams.
- Local ML intent classifier and live connection/DB/TLS diagnostics.
- Login and registration rate limits, active session count and revocation.
- Persistent user settings and per-account completed-stream history.
- Automatic reconnect with backoff while a session remains valid.
- Server-enforced administrator role and runtime metrics panel.

## Run locally

See [README_RU.md](README_RU.md) for the full setup, SQL grants,
MySQL migration, admin role, launch commands and demo steps.
Existing accounts are retained. Apply Server/schema_v7.sql before the
first login. Keep passwords and TLS keys out of Git. No Flask or
external AI service is needed.

    python -m pip install -r requirements.txt
    python Server/make_certificates.py
    python -m unittest discover -s tests -v

Tests use real TCP/TLS sockets and an in-memory database fixture; actual MySQL
integration and the Windows GUI should be tested separately. An expired or
revoked session requires a fresh login. Existing TCP connections cannot be
resumed after a link failure. Do not deploy this educational proxy publicly.

See [PROTOCOL_RU.md](PROTOCOL_RU.md) for the wire format and command table.

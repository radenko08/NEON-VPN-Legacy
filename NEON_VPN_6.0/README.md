# NEON 6.0 — encrypted TCP proxy

A Python school project implementing a custom NEON/1 framed protocol over TCP/TLS, an authenticated client/server, a local SOCKS5 CONNECT proxy, and real bidirectional data forwarding. It retains the CustomTkinter client and MySQL accounts from earlier versions.

- [Getting started and demonstration (Russian)](README_RU.md)
- [Protocol explanation (Russian)](PROTOCOL_RU.md)
- [Desktop client](Client/main.py)
- [TCP client and SOCKS5 adapter](Client/proxy_engine.py)
- [TCP/TLS server](Server/main.py)
- [Protocol framing and relay](Common/protocol.py)
- [End-to-end tests](tests/test_end_to_end.py)

Nine automated tests passed locally using real TCP/TLS sockets and a test database. The Windows GUI, production MySQL configuration and external websites need separate validation. This is an educational application-layer proxy, not a system-wide VPN or a production privacy service.

Never commit private keys, generated certificates, passwords or environment files.

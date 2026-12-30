# NEON VPN Legacy

## Latest version: NEON 7.0

[**NEON 7.0 — Monitoring & Security Update**](NEON_VPN_7.0/) adds a real-time traffic graph, local ML diagnostics, login rate limiting, MySQL settings and history, automatic reconnect, and a server-enforced administrator panel. [Setup instructions](NEON_VPN_7.0/README_RU.md) · [Protocol](NEON_VPN_7.0/PROTOCOL_RU.md) · [Source code](NEON_VPN_7.0/).

## Previous version: NEON 6.0

[**NEON 6.0 — custom encrypted TCP proxy**](NEON_VPN_6.0/) replaces the simulated VPN and Flask authentication with a self-written TCP/TLS protocol and real SOCKS5 traffic forwarding. [Setup instructions](NEON_VPN_6.0/README_RU.md) · [Protocol](NEON_VPN_6.0/PROTOCOL_RU.md) · [Source code](NEON_VPN_6.0/).

The original legacy version is documented below.

A cyberpunk-inspired Python desktop application demonstrating VPN-style connection controls and client-server authentication.

## Features

- CustomTkinter interface with dark and light themes
- English, Russian and Hebrew interface
- Registration and login through Flask and MySQL
- Fernet-encrypted authentication requests and hashed passwords
- Simulated VPN connection and session timer
- Local help assistant using scikit-learn

**This is a demonstration project. It does not create a real VPN tunnel, route traffic, or provide VPN privacy protection.**

## Project structure

```
Client/main.py       Desktop client
Server/main.py       Flask API
requirements.txt     Python dependencies
```

## Getting started

Install Python, MySQL and the dependencies:

```sh
pip install -r requirements.txt
```

Create a MySQL database named `VPN` and a local database account named `vpn_user` with appropriate permissions. Create the users table:

```sql
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL
);
```

Generate a Fernet key locally:

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the environment variables `NEON_KEY` (the same generated key for client and server) and `VPN_DB_PASSWORD` (server only). Never commit these values. The client and server are configured for local development on 127.0.0.1:5000.

Start the server and client in separate terminals, with the required environment variables set:

```sh
python Server/main.py
python Client/main.py
```

The shared Fernet key and local HTTP API are intended for demonstration, not production security.

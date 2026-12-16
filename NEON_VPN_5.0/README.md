# NEON VPN 5.0

Version 5.0 of the NEON VPN Legacy educational project. Version 4.0 remains in the original repository directories.

## What changed in 5.0

- Added a dedicated TCP service on localhost port 5001, alongside the Flask API on port 5000.
- The client sends encrypted TCP commands and receives encrypted responses, including a ping command and demo server selection.
- Added a TCP TEST button and local response-time measurement.
- The demo connection changes to connected only after a successful server response.
- The server creates a local Fernet key file automatically on first startup.
- Preserved the cyberpunk interface, three languages, light/dark themes, account registration, login, MySQL storage and local scikit-learn help assistant.

This is a local educational demonstration. It does not create a real VPN tunnel, forward traffic, change your IP address, or provide VPN privacy protection. The country options are simulated. The response time is measured against the local TCP service, not against remote servers.

## Project structure

- Client/main.py — desktop client (CustomTkinter).
- Server/main.py — Flask API and TCP server.
- requirements.txt — Python dependencies.

## How to run

Open a terminal in the NEON_VPN_5.0 folder. Install Python, MySQL Server and the dependencies:

```sh
python -m pip install -r requirements.txt
```

Create the MySQL database and table if they do not yet exist:

```sql
CREATE DATABASE IF NOT EXISTS VPN;
USE VPN;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

Create a local MySQL account named vpn_user with a strong password and grant SELECT and INSERT privileges on the VPN database (or use your existing account).

Start the server:

```sh
python Server/main.py
```

Enter your MySQL account password when prompted, unless VPN_DB_PASSWORD is already set. The server creates neon.key in the project folder on first startup.

Leave the server running and in a second terminal start the client:

```sh
python Client/main.py
```

Register, log in and try TCP TEST. Both services listen only on 127.0.0.1.

Never upload neon.key or database passwords to GitHub. The shared local Fernet key and development HTTP API are not intended for production security.

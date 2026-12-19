CREATE DATABASE IF NOT EXISTS VPN CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE VPN;
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
-- Keep the existing vpn_user account from NEON VPN 4.
-- For a fresh setup create a separate local SQL account with a unique password
-- and grant SELECT, INSERT on VPN.users only.

CREATE DATABASE IF NOT EXISTS VPN CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE VPN;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS neon_profiles (
  user_id INT PRIMARY KEY,
  theme VARCHAR(10) NOT NULL DEFAULT 'Dark',
  language VARCHAR(20) NOT NULL DEFAULT 'English',
  auto_reconnect BOOLEAN NOT NULL DEFAULT TRUE,
  is_admin BOOLEAN NOT NULL DEFAULT FALSE,
  last_login DATETIME NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS neon_history (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  started_at DATETIME NOT NULL,
  duration_seconds INT UNSIGNED NOT NULL,
  bytes_up BIGINT UNSIGNED NOT NULL,
  bytes_down BIGINT UNSIGNED NOT NULL,
  outcome VARCHAR(20) NOT NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX history_user_time (user_id, started_at)
);

-- If vpn_user already exists, run as MySQL administrator:
-- GRANT SELECT, INSERT ON VPN.users TO 'vpn_user'@'localhost';
-- GRANT SELECT ON VPN.neon_profiles TO 'vpn_user'@'localhost';
-- GRANT INSERT (user_id, last_login) ON VPN.neon_profiles TO 'vpn_user'@'localhost';
-- GRANT UPDATE (theme, language, auto_reconnect, last_login)
--   ON VPN.neon_profiles TO 'vpn_user'@'localhost';
-- GRANT SELECT, INSERT ON VPN.neon_history TO 'vpn_user'@'localhost';
--
-- To promote an EXISTING account, run separately as administrator:
-- INSERT INTO neon_profiles (user_id, is_admin)
-- SELECT id, TRUE FROM users WHERE username = 'YOUR_ACCOUNT'
-- ON DUPLICATE KEY UPDATE is_admin = TRUE;

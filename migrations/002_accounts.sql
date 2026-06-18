-- 002_accounts.sql — user accounts and login sessions.
-- Adds `users` (credentials) and `sessions` (cookie-backed login state).
-- Passwords are stored as a salted PBKDF2-HMAC hash by app/auth.py; this file
-- only holds the opaque `password_hash` string. NEVER edit this once applied —
-- add a higher-numbered migration instead.

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token      TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);

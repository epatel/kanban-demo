-- 004_chat.sql — realtime chat messages that sit beside the shared canvas.
-- One row per chat message in a room. We keep the sender's user_id (FK) so we
-- can resolve a display username, plus a denormalized `username` snapshot so
-- old messages still render even if the account is later removed. NEVER edit
-- this once applied — add a higher-numbered migration instead.

CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id    INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    username   TEXT NOT NULL,
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_messages_room_id ON messages(room_id);

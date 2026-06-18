-- 005_pictionary.sql — Pictionary game mode on top of rooms + canvas + chat.
--
-- A "game" is one round: a single drawer is given a secret word and everyone
-- else races to guess it via chat. We keep the secret on the server only; it is
-- NEVER sent to non-drawers (see app/pictionary.py:public_state). `scores`
-- accumulates points per (room, user); `guesses` records every guess made
-- during a round (useful for history/debugging and to detect the winning one).
-- NEVER edit this once applied — add a higher-numbered migration instead.

CREATE TABLE IF NOT EXISTS games (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id          INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    drawer_user_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    drawer_username  TEXT NOT NULL,
    secret_word      TEXT NOT NULL,
    state            TEXT NOT NULL DEFAULT 'active',  -- 'active' | 'ended'
    winner_user_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    winner_username  TEXT,
    round_started_at TEXT NOT NULL DEFAULT (datetime('now')),
    ended_at         TEXT
);

CREATE INDEX IF NOT EXISTS idx_games_room_id ON games(room_id);
-- Fast lookup of the one active game per room.
CREATE INDEX IF NOT EXISTS idx_games_room_state ON games(room_id, state);

CREATE TABLE IF NOT EXISTS scores (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id   INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    user_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    username  TEXT NOT NULL,
    points    INTEGER NOT NULL DEFAULT 0,
    UNIQUE(room_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_scores_room_id ON scores(room_id);

CREATE TABLE IF NOT EXISTS guesses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id    INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    username   TEXT NOT NULL,
    guess      TEXT NOT NULL,
    correct    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_guesses_game_id ON guesses(game_id);

"""Realtime chat that sits beside the shared canvas.

Design note (see the project decisions log)
--------------------------------------------
Rather than open a *second* WebSocket, chat **reuses the room WebSocket** in
`app.rooms`. The room WS already speaks a typed-message protocol
(`{"type":"stroke"}`, `{"type":"clear"}`), so chat just adds a `{"type":"chat"}`
message kind. This keeps one connection, one auth path, and one `RoomManager`
fan-out per room — the canvas and the chat beside it stay in lock-step.

This module therefore exposes no `router`; it is the chat *data layer*. It
persists messages and loads recent history; `app.rooms` calls these helpers from
inside the room WebSocket handler.

Wire protocol additions (handled in app.rooms)
    server -> client  {"type":"init", ..., "messages":[<message>...]}
    client -> server  {"type":"chat","body":"hello there"}
    server -> client  {"type":"chat","message":{<message>}}

A `<message>` is {"id","user","body","created_at"}.
"""
from __future__ import annotations

import sqlite3

from . import db

# How many recent messages to replay to a client when it joins a room.
HISTORY_LIMIT = 50

# Max characters in a single chat message body (longer ones are trimmed).
MAX_BODY_LEN = 2000


def _public_message(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "user": row["username"],
        "body": row["body"],
        "created_at": row["created_at"],
    }


def clean_body(body: object) -> str | None:
    """Normalize an incoming chat body. Returns None if it's not usable."""
    if not isinstance(body, str):
        return None
    body = body.strip()
    if not body:
        return None
    return body[:MAX_BODY_LEN]


def persist_message(room_id: int, user_id: int, username: str, body: str) -> dict:
    """Store one chat message and return its public representation."""
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO messages (room_id, user_id, username, body) "
            "VALUES (?, ?, ?, ?)",
            (room_id, user_id, username, body),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return _public_message(row)
    finally:
        conn.close()


def load_recent_messages(room_id: int, limit: int = HISTORY_LIMIT) -> list[dict]:
    """Return the most recent messages for a room, oldest-first for display."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM messages WHERE room_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (room_id, limit),
        ).fetchall()
        # Fetched newest-first for the LIMIT; reverse so the client renders them
        # top-to-bottom in chronological order.
        return [_public_message(r) for r in reversed(rows)]
    finally:
        conn.close()

"""Chat tests: migration, message persistence, recent-history replay on join,
and a live WebSocket delivery between two clients in the same room.

Chat reuses the room WebSocket (a `{"type":"chat"}` message), so these tests
drive the same `/rooms/{slug}/ws` endpoint that the canvas uses."""
import importlib

import pytest
from fastapi.testclient import TestClient

from app import config as config_module


@pytest.fixture()
def client(temp_db, monkeypatch):
    """A TestClient on a freshly built app against the temp DB, already signed
    in as `chatter` so the session cookie is set for HTTP + WS."""
    monkeypatch.setenv("PATH_PREFIX", "")
    importlib.reload(config_module)
    from app import auth as auth_module
    from app import chat as chat_module
    from app import rooms as rooms_module
    from app import main as main_module

    importlib.reload(auth_module)
    importlib.reload(chat_module)
    importlib.reload(rooms_module)
    importlib.reload(main_module)

    from app import db as db_module

    db_module.run_migrations()
    c = TestClient(main_module.app)
    resp = c.post("/auth/signup", json={"username": "chatter", "password": "secret1"})
    assert resp.status_code == 200, resp.text
    return c


def _make_room(client, name):
    return client.post("/rooms", json={"name": name}).json()["room"]


def _recv_type(ws, wanted, tries=6):
    """Receive frames until one of `wanted` type arrives (skips presence)."""
    for _ in range(tries):
        msg = ws.receive_json()
        if msg["type"] == wanted:
            return msg
    raise AssertionError(f"never received a {wanted!r} frame")


def test_chat_migration_creates_messages_table(temp_db):
    from app import db as db_module

    db_module.run_migrations()
    conn = db_module.connect()
    names = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    cols = {
        r["name"]
        for r in conn.execute("PRAGMA table_info(messages)").fetchall()
    }
    conn.close()
    assert "messages" in names
    assert {"id", "room_id", "user_id", "body", "created_at"} <= cols


def test_chat_message_is_persisted_over_websocket(client):
    room = _make_room(client, "Persist Chat")

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        assert ws.receive_json()["type"] == "init"
        ws.send_json({"type": "chat", "body": "hello room"})
        # Round-trip: the echoed message confirms the send was processed.
        echo = _recv_type(ws, "chat")
        assert echo["message"]["body"] == "hello room"
        assert echo["message"]["user"] == "chatter"

    from app import db as db_module

    conn = db_module.connect()
    rows = conn.execute(
        "SELECT username, body FROM messages WHERE room_id = ? ORDER BY id",
        (room["id"],),
    ).fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0]["body"] == "hello room"
    assert rows[0]["username"] == "chatter"


def test_blank_chat_message_is_ignored(client):
    room = _make_room(client, "No Blanks")
    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        ws.receive_json()  # init
        ws.send_json({"type": "chat", "body": "   "})
        # A blank body is dropped; send a real one so we can detect the first
        # was skipped (only the real message comes back).
        ws.send_json({"type": "chat", "body": "real"})
        echo = _recv_type(ws, "chat")
        assert echo["message"]["body"] == "real"

    from app import db as db_module

    conn = db_module.connect()
    count = conn.execute(
        "SELECT COUNT(*) AS n FROM messages WHERE room_id = ?", (room["id"],)
    ).fetchone()["n"]
    conn.close()
    assert count == 1


def test_chat_delivers_to_other_client_in_room(client):
    room = _make_room(client, "Live Chat")

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws_a, client.websocket_connect(
        f"/rooms/{room['slug']}/ws"
    ) as ws_b:
        assert ws_a.receive_json()["type"] == "init"
        assert ws_b.receive_json()["type"] == "init"

        ws_a.send_json({"type": "chat", "body": "anybody there?"})

        # ws_b should receive the chat (presence frames may interleave).
        got = _recv_type(ws_b, "chat")
        assert got["message"]["body"] == "anybody there?"
        assert got["message"]["user"] == "chatter"


def test_join_replays_recent_message_history(client):
    room = _make_room(client, "History Room")

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        ws.receive_json()  # init
        ws.send_json({"type": "chat", "body": "first"})
        ws.send_json({"type": "chat", "body": "second"})
        # Drain the two echoes (skipping any interleaved presence frame) so we
        # know both were persisted before opening the second connection.
        assert _recv_type(ws, "chat")["message"]["body"] == "first"
        assert _recv_type(ws, "chat")["message"]["body"] == "second"

    # A fresh connection should replay both messages, oldest-first, in init.
    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws2:
        init = ws2.receive_json()
        assert init["type"] == "init"
        bodies = [m["body"] for m in init["messages"]]
        assert bodies == ["first", "second"]


def test_chat_module_exposes_no_router():
    """Chat rides the room WebSocket, so it deliberately has no HTTP router."""
    from app import chat as chat_module

    assert getattr(chat_module, "router", None) is None

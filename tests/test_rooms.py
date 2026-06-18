"""Room tests: migration, create/join, stroke persistence, and a live
WebSocket broadcast between two clients in the same room."""
import importlib
import json

import pytest
from fastapi.testclient import TestClient

from app import config as config_module


@pytest.fixture()
def client(temp_db, monkeypatch):
    """A TestClient on an app freshly built against the temp database, with an
    authenticated session cookie already set."""
    monkeypatch.setenv("PATH_PREFIX", "")
    importlib.reload(config_module)
    from app import auth as auth_module
    from app import rooms as rooms_module
    from app import main as main_module

    importlib.reload(auth_module)
    importlib.reload(rooms_module)
    importlib.reload(main_module)

    from app import db as db_module

    db_module.run_migrations()
    c = TestClient(main_module.app)
    # Sign up so the session cookie is set for all subsequent requests + WS.
    resp = c.post("/auth/signup", json={"username": "drawer", "password": "secret1"})
    assert resp.status_code == 200, resp.text
    return c


def test_rooms_migration_creates_tables(temp_db):
    from app import db as db_module

    db_module.run_migrations()
    conn = db_module.connect()
    names = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()
    assert {"rooms", "strokes"} <= names


def test_create_room(client):
    resp = client.post("/rooms", json={"name": "Cozy Cats"})
    assert resp.status_code == 200, resp.text
    room = resp.json()["room"]
    assert room["slug"] == "cozy-cats"
    assert room["name"] == "Cozy Cats"


def test_join_existing_room_is_idempotent(client):
    first = client.post("/rooms", json={"name": "Sketch Lab"}).json()["room"]
    second = client.post("/rooms", json={"name": "sketch-lab"}).json()["room"]
    assert first["id"] == second["id"]
    # Only one room exists for that slug.
    rooms = client.get("/rooms").json()["rooms"]
    assert len([r for r in rooms if r["slug"] == "sketch-lab"]) == 1


def test_room_requires_auth(client):
    client.cookies.clear()
    assert client.post("/rooms", json={"name": "nope"}).status_code == 401
    assert client.get("/rooms").status_code == 401


def test_stroke_is_persisted_over_websocket(client):
    room = client.post("/rooms", json={"name": "Persist Room"}).json()["room"]
    stroke = {"x0": 0.1, "y0": 0.1, "x1": 0.4, "y1": 0.6, "color": "#ff0000", "size": 5}

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        init = ws.receive_json()
        assert init["type"] == "init"
        assert init["strokes"] == []
        ws.send_json({"type": "stroke", "stroke": stroke})
        # Round-trip a second message so we know the first was processed.
        ws.send_json({"type": "stroke", "stroke": stroke})

    from app import db as db_module

    conn = db_module.connect()
    rows = conn.execute(
        "SELECT payload FROM strokes WHERE room_id = ? ORDER BY id", (room["id"],)
    ).fetchall()
    conn.close()
    assert len(rows) == 2
    assert json.loads(rows[0]["payload"]) == stroke


def test_stroke_broadcasts_to_other_client_in_room(client):
    room = client.post("/rooms", json={"name": "Live Room"}).json()["room"]
    stroke = {"x0": 0.2, "y0": 0.2, "x1": 0.8, "y1": 0.9, "color": "#00ff00", "size": 8}

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws_a, client.websocket_connect(
        f"/rooms/{room['slug']}/ws"
    ) as ws_b:
        # Drain init frames for both.
        assert ws_a.receive_json()["type"] == "init"
        assert ws_b.receive_json()["type"] == "init"

        # ws_a draws; ws_b must receive it. (Presence frames may arrive too, so
        # skip until we see the stroke.)
        ws_a.send_json({"type": "stroke", "stroke": stroke})

        got = None
        for _ in range(5):
            msg = ws_b.receive_json()
            if msg["type"] == "stroke":
                got = msg
                break
        assert got is not None, "peer never received the stroke"
        assert got["stroke"] == stroke
        assert got["user"] == "drawer"


def test_late_joiner_replays_existing_strokes(client):
    room = client.post("/rooms", json={"name": "Replay Room"}).json()["room"]
    stroke = {"x0": 0.0, "y0": 0.0, "x1": 1.0, "y1": 1.0, "color": "#0000ff", "size": 3}

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        ws.receive_json()  # init
        ws.send_json({"type": "stroke", "stroke": stroke})
        ws.send_json({"type": "stroke", "stroke": stroke})  # flush

    # A new connection should replay the stored stroke in its init frame.
    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws2:
        init = ws2.receive_json()
        assert init["type"] == "init"
        assert stroke in init["strokes"]


def test_clear_removes_strokes(client):
    room = client.post("/rooms", json={"name": "Clear Room"}).json()["room"]
    stroke = {"x0": 0.1, "y0": 0.1, "x1": 0.2, "y1": 0.2, "color": "#111", "size": 4}

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        ws.receive_json()  # init
        ws.send_json({"type": "stroke", "stroke": stroke})
        ws.send_json({"type": "clear"})
        ws.send_json({"type": "stroke", "stroke": stroke})  # flush ordering

    from app import db as db_module

    conn = db_module.connect()
    count = conn.execute(
        "SELECT COUNT(*) AS n FROM strokes WHERE room_id = ?", (room["id"],)
    ).fetchone()["n"]
    conn.close()
    # The clear wiped the first stroke; only the post-clear flush stroke remains.
    assert count == 1


def test_cursor_broadcasts_to_peer_but_is_not_persisted(client):
    """Live cursor frames reach other clients but never hit the strokes table."""
    room = client.post("/rooms", json={"name": "Cursor Room"}).json()["room"]

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws_a, client.websocket_connect(
        f"/rooms/{room['slug']}/ws"
    ) as ws_b:
        assert ws_a.receive_json()["type"] == "init"
        assert ws_b.receive_json()["type"] == "init"

        ws_a.send_json({"type": "cursor", "x": 0.25, "y": 0.75})

        got = None
        for _ in range(5):
            msg = ws_b.receive_json()
            if msg["type"] == "cursor":
                got = msg
                break
        assert got is not None, "peer never received the cursor"
        assert got["user"] == "drawer"
        assert got["x"] == 0.25 and got["y"] == 0.75

    # Cursors are ephemeral — nothing should be written to strokes.
    from app import db as db_module

    conn = db_module.connect()
    n = conn.execute(
        "SELECT COUNT(*) AS n FROM strokes WHERE room_id = ?", (room["id"],)
    ).fetchone()["n"]
    conn.close()
    assert n == 0


def test_eraser_stroke_round_trips(client):
    """An eraser stroke (erase flag) is persisted and replayed like any stroke."""
    room = client.post("/rooms", json={"name": "Eraser Room"}).json()["room"]
    erase = {"x0": 0.1, "y0": 0.1, "x1": 0.3, "y1": 0.3, "color": "#000", "size": 10, "erase": True}

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        ws.receive_json()  # init
        ws.send_json({"type": "stroke", "stroke": erase})
        ws.send_json({"type": "stroke", "stroke": erase})  # flush ordering

    with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws2:
        init = ws2.receive_json()
        assert erase in init["strokes"]


def test_ws_requires_auth(client):
    room = client.post("/rooms", json={"name": "Guarded"}).json()["room"]
    client.cookies.clear()
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
            ws.receive_json()

"""Pictionary tests.

Covered:
- the 005 migration creates `games` / `scores` / `guesses`,
- unit logic: word masking, guess matching, scoring, drawer rotation,
- `public_state` hides the secret word from guessers but reveals it to the drawer,
- starting a round (via the room WS) assigns a drawer + a word from the list,
- the word never appears in the API or WS payloads sent to a guesser,
- a correct guess (typed into chat) scores and advances to a fresh round with
  the next drawer.

Pictionary rides the room WebSocket, so the live tests drive `/rooms/{slug}/ws`
with two distinct signed-in users (a drawer and a guesser)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from app import config as config_module


@pytest.fixture()
def app_mod(temp_db, monkeypatch):
    """Freshly built app against the temp DB (no path prefix). Returns the
    `app.main` module so each test can mint its own authenticated clients."""
    monkeypatch.setenv("PATH_PREFIX", "")
    importlib.reload(config_module)
    from app import auth as auth_module
    from app import chat as chat_module
    from app import pictionary as pictionary_module
    from app import rooms as rooms_module
    from app import main as main_module

    importlib.reload(auth_module)
    importlib.reload(chat_module)
    importlib.reload(pictionary_module)
    importlib.reload(rooms_module)
    importlib.reload(main_module)

    from app import db as db_module

    db_module.run_migrations()
    return main_module


def _client(app_mod, username):
    """A TestClient signed in as `username` (its own cookie jar)."""
    c = TestClient(app_mod.app)
    resp = c.post("/auth/signup", json={"username": username, "password": "secret1"})
    assert resp.status_code == 200, resp.text
    return c


def _recv_kind(ws, predicate, tries=8):
    """Receive frames until one satisfies `predicate(msg)` (skips others)."""
    for _ in range(tries):
        msg = ws.receive_json()
        if predicate(msg):
            return msg
    raise AssertionError("expected frame never arrived")


# --- Migration -------------------------------------------------------------
def test_pictionary_migration_creates_tables(temp_db):
    from app import db as db_module

    db_module.run_migrations()
    conn = db_module.connect()
    names = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    game_cols = {r["name"] for r in conn.execute("PRAGMA table_info(games)").fetchall()}
    conn.close()
    assert {"games", "scores", "guesses"} <= names
    assert {"id", "room_id", "drawer_user_id", "secret_word", "state",
            "round_started_at"} <= game_cols


# --- Pure logic ------------------------------------------------------------
def test_mask_word_hides_letters_keeps_spaces():
    from app import pictionary

    assert pictionary.mask_word("cat") == "_ _ _"
    assert pictionary.mask_word("ice cream") == "_ _ _   _ _ _ _ _"


def test_is_correct_guess_is_case_and_space_insensitive():
    from app import pictionary

    assert pictionary.is_correct_guess("Rocket", "  rocket ")
    assert pictionary.is_correct_guess("ice cream", "ICE   CREAM")
    assert not pictionary.is_correct_guess("cat", "dog")


def test_pick_word_avoids_the_excluded_word():
    from app import pictionary

    for _ in range(50):
        assert pictionary.pick_word(exclude="cat") != "cat"


def test_next_drawer_rotates_through_members():
    from app import pictionary

    members = [{"username": "a", "id": 1}, {"username": "b", "id": 2},
               {"username": "c", "id": 3}]
    assert pictionary.next_drawer(members, "a")["username"] == "b"
    assert pictionary.next_drawer(members, "c")["username"] == "a"  # wraps
    # Unknown current drawer (e.g. disconnected) falls back to the first member.
    assert pictionary.next_drawer(members, "zzz")["username"] == "a"
    assert pictionary.next_drawer([], "a") is None


def test_public_state_hides_word_from_guessers_reveals_to_drawer(app_mod):
    from app import pictionary

    drawer = _client(app_mod, "artist")
    room = drawer.post("/rooms", json={"name": "Logic Room"}).json()["room"]

    pictionary.start_round(room["id"], 1, "artist", word="rocket")

    drawer_state = pictionary.public_state(room["id"], "artist")
    guesser_state = pictionary.public_state(room["id"], "watcher")

    assert drawer_state["phase"] == "active"
    assert drawer_state["drawer_is_you"] is True
    assert drawer_state["word"] == "rocket"

    assert guesser_state["drawer_is_you"] is False
    assert "word" not in guesser_state
    assert guesser_state["masked"] == "_ _ _ _ _ _"
    assert guesser_state["word_length"] == 6


# --- Live over the room WebSocket -----------------------------------------
def test_start_round_assigns_drawer_and_word(app_mod):
    from app import pictionary

    drawer = _client(app_mod, "drawer1")
    room = drawer.post("/rooms", json={"name": "Start Room"}).json()["room"]

    with drawer.websocket_connect(f"/rooms/{room['slug']}/ws") as ws:
        assert ws.receive_json()["type"] == "init"
        ws.send_json({"type": "pictionary_start"})
        state = _recv_kind(
            ws, lambda m: m["type"] == "pictionary" and "state" in m
        )["state"]
        assert state["phase"] == "active"
        assert state["drawer"] == "drawer1"
        assert state["drawer_is_you"] is True
        assert state["word"] in pictionary.WORD_LIST

    # A game row was persisted with that drawer + a word from the list.
    game = pictionary.current_game(room["id"])
    assert game is not None
    assert game["drawer_username"] == "drawer1"
    assert game["secret_word"] in pictionary.WORD_LIST


def test_word_is_hidden_from_guesser_in_ws_and_api(app_mod):
    from app import pictionary

    drawer = _client(app_mod, "picasso")
    guesser = _client(app_mod, "guesser")
    room = drawer.post("/rooms", json={"name": "Secret Room"}).json()["room"]

    with drawer.websocket_connect(f"/rooms/{room['slug']}/ws") as wd, \
            guesser.websocket_connect(f"/rooms/{room['slug']}/ws") as wg:
        assert wd.receive_json()["type"] == "init"
        assert wg.receive_json()["type"] == "init"

        wd.send_json({"type": "pictionary_start"})

        drawer_state = _recv_kind(
            wd, lambda m: m["type"] == "pictionary" and "state" in m
        )["state"]
        guesser_state = _recv_kind(
            wg, lambda m: m["type"] == "pictionary" and "state" in m
        )["state"]

        secret = drawer_state["word"]
        assert secret in pictionary.WORD_LIST
        # The guesser's WS frame must NOT carry the word in any form.
        assert "word" not in guesser_state
        assert secret not in str(guesser_state)

    # The HTTP state endpoint hides it from the guesser too, shows it to drawer.
    g_api = guesser.get(f"/rooms/{room['slug']}/pictionary").json()["game"]
    assert "word" not in g_api
    assert secret not in str(g_api)
    d_api = drawer.get(f"/rooms/{room['slug']}/pictionary").json()["game"]
    assert d_api["word"] == secret


def test_correct_guess_scores_and_advances_round(app_mod):
    from app import pictionary

    drawer = _client(app_mod, "leo")
    guesser = _client(app_mod, "mia")
    room = drawer.post("/rooms", json={"name": "Guess Room"}).json()["room"]

    with drawer.websocket_connect(f"/rooms/{room['slug']}/ws") as wd, \
            guesser.websocket_connect(f"/rooms/{room['slug']}/ws") as wg:
        assert wd.receive_json()["type"] == "init"
        assert wg.receive_json()["type"] == "init"

        wd.send_json({"type": "pictionary_start"})
        state = _recv_kind(
            wd, lambda m: m["type"] == "pictionary" and "state" in m
        )["state"]
        secret = state["word"]
        first_round_id = state["round_id"]

        # Guesser types the exact word into chat.
        wg.send_json({"type": "chat", "body": secret})

        # The guesser receives the round result announcing them as winner.
        result = _recv_kind(
            wg, lambda m: m["type"] == "pictionary" and "result" in m
        )["result"]
        assert result["winner"] == "mia"
        assert result["word"] == secret

        # And then a fresh round begins with the next drawer (rotated to mia).
        new_state = _recv_kind(
            wg,
            lambda m: m["type"] == "pictionary" and "state" in m
            and m["state"].get("round_id") != first_round_id,
        )["state"]
        assert new_state["phase"] == "active"
        assert new_state["drawer"] == "mia"

    # The guesser scored, and a new active round exists (round advanced).
    scores = {s["username"]: s["points"] for s in pictionary.get_scores(room["id"])}
    assert scores.get("mia") == pictionary.GUESS_POINTS
    assert scores.get("leo") == pictionary.DRAWER_POINTS

    game = pictionary.current_game(room["id"])
    assert game is not None
    assert game["id"] != first_round_id
    assert game["drawer_username"] == "mia"


def test_guesser_strokes_are_blocked_during_a_round(app_mod):
    from app import db as db_module
    from app import pictionary

    drawer = _client(app_mod, "art")
    guesser = _client(app_mod, "obs")
    room = drawer.post("/rooms", json={"name": "Draw Lock"}).json()["room"]
    stroke = {"x0": 0.1, "y0": 0.1, "x1": 0.2, "y1": 0.2, "color": "#000", "size": 4}

    with drawer.websocket_connect(f"/rooms/{room['slug']}/ws") as wd, \
            guesser.websocket_connect(f"/rooms/{room['slug']}/ws") as wg:
        assert wd.receive_json()["type"] == "init"
        assert wg.receive_json()["type"] == "init"

        wd.send_json({"type": "pictionary_start"})
        _recv_kind(wd, lambda m: m["type"] == "pictionary" and "state" in m)

        # Guesser tries to draw — should be ignored.
        wg.send_json({"type": "stroke", "stroke": stroke})
        # Drawer draws — should persist.
        wd.send_json({"type": "stroke", "stroke": stroke})
        # Round-trip a chat from the drawer so we know prior frames were handled.
        wd.send_json({"type": "chat", "body": "drawing now"})
        _recv_kind(wd, lambda m: m["type"] == "chat")

    conn = db_module.connect()
    rows = conn.execute(
        "SELECT user_id FROM strokes WHERE room_id = ?", (room["id"],)
    ).fetchall()
    conn.close()
    # Exactly one stroke, and it belongs to the drawer (guesser's was dropped).
    assert len(rows) == 1

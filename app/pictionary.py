"""Pictionary game mode — secret word, drawer + guessers, scoring.

Design note (see the project decisions log)
--------------------------------------------
Like chat, Pictionary's realtime traffic rides the **room WebSocket** in
`app.rooms` rather than a second socket. The room WS already speaks typed
messages, so Pictionary adds:

    client -> server  {"type":"pictionary_start"}     start a round; sender draws
    server -> client  {"type":"pictionary","state":{...}}    per-recipient state
    server -> client  {"type":"pictionary","result":{...}}   round outcome (all)

Guesses come through the existing `{"type":"chat"}` message: the room WS hands
each chat body to `is_correct_guess` for the active round.

This module is BOTH a small HTTP router (`router`, auto-wired by `app.main`) and
the game's data/logic layer that `app.rooms` calls from inside the WebSocket
handler. The router exposes a read-only state endpoint:

    GET /rooms/{slug}/pictionary   current game state (word hidden) + scoreboard

The secret word is the whole point: it is stored server-side and is **only ever
placed in a payload sent to the drawer**. `public_state` adds the `word` key
exclusively when the recipient is the drawer; every guesser receives a masked
hint (`"_ _ _"`) and the word length, never the word itself.
"""
from __future__ import annotations

import random
import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from . import db
from .auth import current_user

router = APIRouter()

# Points awarded when a round is won.
GUESS_POINTS = 2   # to the guesser who got it
DRAWER_POINTS = 1  # to the drawer, for a guessable drawing

# A cozy, family-friendly built-in word list. Kept short and concrete so the
# drawings are fun and the words are guessable.
WORD_LIST: list[str] = [
    "cat", "dog", "house", "tree", "sun", "moon", "star", "boat", "car",
    "fish", "apple", "banana", "guitar", "robot", "rocket", "flower",
    "mountain", "river", "bridge", "castle", "dragon", "ghost", "pizza",
    "cookie", "rainbow", "snowman", "butterfly", "elephant", "penguin",
    "octopus", "umbrella", "balloon", "lighthouse", "cactus", "volcano",
    "anchor", "ladder", "kite", "campfire", "windmill", "hamburger",
    "telescope", "dinosaur", "igloo", "jellyfish",
]


# --- Word helpers ----------------------------------------------------------
def pick_word(exclude: str | None = None) -> str:
    """Pick a random word from the built-in list, avoiding `exclude` if given."""
    choices = [w for w in WORD_LIST if w != exclude] or WORD_LIST
    return random.choice(choices)


def mask_word(word: str) -> str:
    """A spaceless-letter hint: each letter becomes `_`, spaces/punctuation kept.

    e.g. "ice cream" -> "_ _ _   _ _ _ _ _"  (real spaces preserved as a gap).
    Reveals structure (length, word breaks) without revealing the letters.
    """
    return " ".join("_" if c.isalnum() else c for c in word)


def _normalize(text: str) -> str:
    return " ".join(text.strip().lower().split())


def is_correct_guess(secret_word: str, guess: str) -> bool:
    """Case/whitespace-insensitive match of a guess against the secret word."""
    return _normalize(secret_word) == _normalize(guess)


# --- Game persistence ------------------------------------------------------
def _public_game(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "room_id": row["room_id"],
        "drawer_user_id": row["drawer_user_id"],
        "drawer_username": row["drawer_username"],
        "secret_word": row["secret_word"],
        "state": row["state"],
        "winner_user_id": row["winner_user_id"],
        "winner_username": row["winner_username"],
        "round_started_at": row["round_started_at"],
        "ended_at": row["ended_at"],
    }


def current_game(room_id: int) -> dict | None:
    """Return the active game for a room, or None if no round is running."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM games WHERE room_id = ? AND state = 'active' "
            "ORDER BY id DESC LIMIT 1",
            (room_id,),
        ).fetchone()
        return _public_game(row) if row else None
    finally:
        conn.close()


def start_round(
    room_id: int,
    drawer_user_id: int | None,
    drawer_username: str,
    word: str | None = None,
) -> dict:
    """Begin a new round: end any active game, then create a fresh one.

    A word is chosen from the built-in list (avoiding the immediately previous
    word) unless one is supplied (used by tests for determinism).
    """
    conn = db.connect()
    try:
        prev = conn.execute(
            "SELECT secret_word FROM games WHERE room_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (room_id,),
        ).fetchone()
        prev_word = prev["secret_word"] if prev else None
        secret = word or pick_word(exclude=prev_word)

        # Close any still-active round for this room.
        conn.execute(
            "UPDATE games SET state = 'ended', ended_at = datetime('now') "
            "WHERE room_id = ? AND state = 'active'",
            (room_id,),
        )
        cur = conn.execute(
            "INSERT INTO games (room_id, drawer_user_id, drawer_username, "
            "secret_word, state) VALUES (?, ?, ?, ?, 'active')",
            (room_id, drawer_user_id, drawer_username, secret),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM games WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return _public_game(row)
    finally:
        conn.close()


def end_round(game_id: int, winner_user_id: int | None, winner_username: str | None) -> None:
    """Mark a round ended, recording the winner (None if nobody guessed)."""
    conn = db.connect()
    try:
        conn.execute(
            "UPDATE games SET state = 'ended', ended_at = datetime('now'), "
            "winner_user_id = ?, winner_username = ? WHERE id = ?",
            (winner_user_id, winner_username, game_id),
        )
        conn.commit()
    finally:
        conn.close()


def record_guess(
    game_id: int, user_id: int | None, username: str, guess: str, correct: bool
) -> None:
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO guesses (game_id, user_id, username, guess, correct) "
            "VALUES (?, ?, ?, ?, ?)",
            (game_id, user_id, username, guess, 1 if correct else 0),
        )
        conn.commit()
    finally:
        conn.close()


# --- Scoring ---------------------------------------------------------------
def award_points(room_id: int, user_id: int | None, username: str, points: int) -> None:
    """Add `points` to a user's running score in a room (upsert by user_id)."""
    conn = db.connect()
    try:
        # user_id may be NULL in theory; key the upsert defensively on username
        # when it is, so anonymous/edge rows still accumulate sensibly.
        if user_id is not None:
            conn.execute(
                "INSERT INTO scores (room_id, user_id, username, points) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(room_id, user_id) DO UPDATE SET "
                "points = points + excluded.points, username = excluded.username",
                (room_id, user_id, username, points),
            )
        else:
            conn.execute(
                "INSERT INTO scores (room_id, user_id, username, points) "
                "VALUES (?, NULL, ?, ?)",
                (room_id, username, points),
            )
        conn.commit()
    finally:
        conn.close()


def get_scores(room_id: int) -> list[dict]:
    """Scoreboard for a room: highest first, then alphabetical."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT username, points FROM scores WHERE room_id = ? "
            "ORDER BY points DESC, username ASC",
            (room_id,),
        ).fetchall()
        return [{"username": r["username"], "points": r["points"]} for r in rows]
    finally:
        conn.close()


# --- Public state (word hidden from everyone but the drawer) ----------------
def public_state(room_id: int, for_username: str | None) -> dict:
    """Build the game state to send to ONE recipient.

    The secret `word` is included **only** when `for_username` is the drawer.
    Everyone else gets a masked hint and the word length — never the word.
    """
    game = current_game(room_id)
    scores = get_scores(room_id)
    if game is None:
        return {"phase": "idle", "drawer": None, "drawer_is_you": False,
                "scores": scores}

    is_drawer = for_username is not None and for_username == game["drawer_username"]
    state = {
        "phase": "active",
        "round_id": game["id"],
        "drawer": game["drawer_username"],
        "drawer_is_you": is_drawer,
        "word_length": len(game["secret_word"]),
        "masked": mask_word(game["secret_word"]),
        "round_started_at": game["round_started_at"],
        "scores": scores,
    }
    if is_drawer:
        state["word"] = game["secret_word"]
    return state


def result_payload(game: dict, winner_username: str | None, scores: list[dict]) -> dict:
    """The round-outcome frame, broadcast to everyone once a round ends.

    By the time this is sent the round is over, so revealing the word to all is
    expected (it's how players learn the answer)."""
    return {
        "word": game["secret_word"],
        "winner": winner_username,
        "drawer": game["drawer_username"],
        "scores": scores,
    }


def next_drawer(members: list[dict], current_username: str | None) -> dict | None:
    """Pick the next drawer by rotating through the connected members.

    `members` is a list of distinct {"username","id"} dicts (the live roster).
    Rotates to the member after the current drawer; wraps around. Returns None
    if there are no members.
    """
    if not members:
        return None
    names = [m["username"] for m in members]
    if current_username in names:
        i = names.index(current_username)
        return members[(i + 1) % len(members)]
    return members[0]


# --- HTTP route ------------------------------------------------------------
@router.get("/rooms/{slug}/pictionary")
def game_state(slug: str, user: dict = Depends(current_user)) -> dict:
    """Current game state for the requesting user (word hidden unless drawer)."""
    # Local import avoids a circular import at module load (rooms imports us).
    from .rooms import get_room

    room = get_room(slug)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return {"game": public_state(room["id"], user["username"])}

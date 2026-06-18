"""Drawing rooms + the live shared canvas (WebSockets).

Exposes `router` (auto-wired by app.main):
    POST      /rooms                create-or-join a room by name; returns it
    GET       /rooms                list existing rooms
    GET       /rooms/{slug}/info    room metadata + who's currently connected
    WEBSOCKET /rooms/{slug}/ws      live stroke stream for a room

Every endpoint requires an authenticated user (see `app.auth.current_user`).

Realtime model
--------------
Each room keeps an in-memory set of connected WebSockets (`_MANAGER`). When a
client sends a stroke it is persisted to the `strokes` table and broadcast to
every *other* connection in the same room, so all peers render it immediately.
On connect we replay all stored strokes for the room so a late joiner sees the
existing drawing, then we broadcast an updated presence roster.

Chat (milestone 4) rides on this same socket rather than opening a second one —
the room WS already speaks typed messages, so chat just adds a `{"type":"chat"}`
kind. Persistence lives in `app.chat`; the fan-out reuses this RoomManager.

Wire protocol (JSON text frames)
    server -> client  {"type":"init","strokes":[...],"messages":[...],"members":[name...]}
    server -> client  {"type":"presence","members":[name...]}
    client -> server  {"type":"stroke","stroke":{...}}   broadcast + persisted
    server -> client  {"type":"stroke","stroke":{...},"user":name}
    client -> server  {"type":"clear"}                    wipes the room canvas
    server -> client  {"type":"clear","user":name}
    client -> server  {"type":"chat","body":"hello"}      broadcast + persisted
    server -> client  {"type":"chat","message":{...}}
    client -> server  {"type":"cursor","x":0..1,"y":0..1} live pointer (ephemeral)
    server -> client  {"type":"cursor","user":name,"x":..,"y":..}

Pictionary (milestone 5) also rides this socket. Logic/persistence lives in
`app.pictionary`; this handler wires it in:
    client -> server  {"type":"pictionary_start"}         sender becomes drawer
    server -> client  {"type":"pictionary","state":{...}} per-recipient state
    server -> client  {"type":"pictionary","result":{...}} round outcome (all)
During an active round a `{"type":"chat"}` body from a non-drawer is a guess; a
correct one scores, ends the round, and rotates to the next drawer. Non-drawer
strokes/clears are dropped so only the drawer can draw.

A "stroke" payload is a normalized line segment so it renders identically on any
canvas size: {"x0","y0","x1","y1" in 0..1, "color":"#rrggbb", "size":px}.
A "message" is {"id","user","body","created_at"}.
"""
from __future__ import annotations

import json
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, field_validator

from . import chat, db, pictionary
from .auth import current_user, current_user_optional

router = APIRouter()


# --- Slug helpers ----------------------------------------------------------
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    """Turn a display name into a URL-safe slug (lowercase, dash-separated)."""
    slug = _SLUG_RE.sub("-", name.strip().lower()).strip("-")
    return slug


# --- Request models --------------------------------------------------------
class RoomCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        v = v.strip()
        if not (1 <= len(v) <= 60):
            raise ValueError("room name must be 1–60 characters")
        if not slugify(v):
            raise ValueError("room name needs at least one letter or number")
        return v


# --- DB helpers ------------------------------------------------------------
def _public_room(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "slug": row["slug"],
        "name": row["name"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }


def get_or_create_room(name: str, user_id: int) -> dict:
    """Return the room with this name's slug, creating it if it doesn't exist."""
    slug = slugify(name)
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM rooms WHERE slug = ?", (slug,)).fetchone()
        if row is None:
            try:
                cur = conn.execute(
                    "INSERT INTO rooms (slug, name, created_by) VALUES (?, ?, ?)",
                    (slug, name, user_id),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                # Raced with another creator; re-read.
                pass
            row = conn.execute("SELECT * FROM rooms WHERE slug = ?", (slug,)).fetchone()
        return _public_room(row)
    finally:
        conn.close()


def get_room(slug: str) -> dict | None:
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM rooms WHERE slug = ?", (slug,)).fetchone()
        return _public_room(row) if row else None
    finally:
        conn.close()


def list_rooms() -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM rooms ORDER BY created_at DESC"
        ).fetchall()
        return [_public_room(r) for r in rows]
    finally:
        conn.close()


def persist_stroke(room_id: int, user_id: int, payload: dict) -> None:
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO strokes (room_id, user_id, payload) VALUES (?, ?, ?)",
            (room_id, user_id, json.dumps(payload)),
        )
        conn.commit()
    finally:
        conn.close()


def load_strokes(room_id: int) -> list[dict]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT payload FROM strokes WHERE room_id = ? ORDER BY id ASC",
            (room_id,),
        ).fetchall()
        return [json.loads(r["payload"]) for r in rows]
    finally:
        conn.close()


def clear_strokes(room_id: int) -> None:
    conn = db.connect()
    try:
        conn.execute("DELETE FROM strokes WHERE room_id = ?", (room_id,))
        conn.commit()
    finally:
        conn.close()


# --- In-memory presence + broadcast ---------------------------------------
class RoomManager:
    """Tracks live WebSocket connections per room slug."""

    def __init__(self) -> None:
        # slug -> {websocket: {"username": str, "id": int}}
        self._rooms: dict[str, dict[WebSocket, dict]] = {}

    def add(self, slug: str, ws: WebSocket, user: dict) -> None:
        self._rooms.setdefault(slug, {})[ws] = {
            "username": user["username"],
            "id": user["id"],
        }

    def remove(self, slug: str, ws: WebSocket) -> None:
        members = self._rooms.get(slug)
        if not members:
            return
        members.pop(ws, None)
        if not members:
            self._rooms.pop(slug, None)

    def connections(self, slug: str) -> list[WebSocket]:
        return list(self._rooms.get(slug, {}).keys())

    def roster(self, slug: str) -> list[str]:
        # Distinct usernames currently connected (a user may have many tabs).
        seen: list[str] = []
        for info in self._rooms.get(slug, {}).values():
            if info["username"] not in seen:
                seen.append(info["username"])
        return seen

    def members(self, slug: str) -> list[dict]:
        """Distinct connected users as {"username","id"} dicts (rotation order)."""
        seen: list[dict] = []
        names: set[str] = set()
        for info in self._rooms.get(slug, {}).values():
            if info["username"] not in names:
                names.add(info["username"])
                seen.append({"username": info["username"], "id": info["id"]})
        return seen

    async def broadcast(
        self, slug: str, message: dict, exclude: WebSocket | None = None
    ) -> None:
        text = json.dumps(message)
        for ws in self.connections(slug):
            if ws is exclude:
                continue
            try:
                await ws.send_text(text)
            except Exception:
                # Drop dead connections silently; they'll be cleaned up on
                # their own disconnect handling.
                pass

    async def send_personalized(self, slug: str, build) -> None:
        """Send each connection a frame tailored to its recipient.

        `build(info)` receives the recipient's {"username","id"} dict and
        returns the message dict to send. Used by Pictionary so the secret word
        reaches only the drawer's connection(s).
        """
        for ws, info in list(self._rooms.get(slug, {}).items()):
            try:
                await ws.send_text(json.dumps(build(info)))
            except Exception:
                pass


_MANAGER = RoomManager()


# --- Pictionary fan-out helpers -------------------------------------------
async def _broadcast_game_state(slug: str, room_id: int) -> None:
    """Send every connection its own Pictionary state frame.

    Per-recipient because the secret word must reach only the drawer; everyone
    else gets a masked hint (see `pictionary.public_state`).
    """
    await _MANAGER.send_personalized(
        slug,
        lambda info: {
            "type": "pictionary",
            "state": pictionary.public_state(room_id, info["username"]),
        },
    )


# --- HTTP routes -----------------------------------------------------------
@router.post("/rooms")
def create_or_join_room(body: RoomCreate, user: dict = Depends(current_user)) -> dict:
    room = get_or_create_room(body.name, user["id"])
    return {"room": room}


@router.get("/rooms")
def get_rooms(user: dict = Depends(current_user)) -> dict:
    return {"rooms": list_rooms()}


@router.get("/rooms/{slug}/info")
def room_info(slug: str, user: dict = Depends(current_user)) -> dict:
    room = get_room(slug)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return {"room": room, "members": _MANAGER.roster(slug)}


# --- WebSocket route -------------------------------------------------------
@router.websocket("/rooms/{slug}/ws")
async def room_ws(websocket: WebSocket, slug: str) -> None:
    # Authenticate from the session cookie (HTTPConnection.cookies works for
    # WebSockets too, so we can reuse the auth helper).
    user = current_user_optional(websocket)
    if user is None:
        await websocket.close(code=1008)  # policy violation
        return

    room = get_room(slug)
    if room is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()

    try:
        # Send the init frame BEFORE registering this socket in the manager.
        # That guarantees `init` is always the very first frame the client
        # receives — a concurrent peer's `presence` broadcast can't be delivered
        # to a connection that isn't in the manager yet, so there's no race
        # where presence jumps ahead of init. The init roster therefore includes
        # this newcomer explicitly (it's not yet in the manager's roster).
        roster = _MANAGER.roster(slug)
        if user["username"] not in roster:
            roster = roster + [user["username"]]
        await websocket.send_text(
            json.dumps(
                {
                    "type": "init",
                    "strokes": load_strokes(room["id"]),
                    "messages": chat.load_recent_messages(room["id"]),
                    "members": roster,
                    "pictionary": pictionary.public_state(
                        room["id"], user["username"]
                    ),
                }
            )
        )
        # Now join the room and let everyone (including the newcomer) refresh
        # the roster from the authoritative manager state.
        _MANAGER.add(slug, websocket, user)
        await _MANAGER.broadcast(
            slug, {"type": "presence", "members": _MANAGER.roster(slug)}
        )

        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except (ValueError, TypeError):
                continue
            mtype = msg.get("type")

            if mtype == "stroke":
                stroke = msg.get("stroke")
                if not isinstance(stroke, dict):
                    continue
                # During an active Pictionary round only the drawer may draw;
                # silently drop strokes from guessers so they can't doodle the
                # answer onto the canvas.
                game = pictionary.current_game(room["id"])
                if game is not None and user["id"] != game["drawer_user_id"]:
                    continue
                persist_stroke(room["id"], user["id"], stroke)
                await _MANAGER.broadcast(
                    slug,
                    {"type": "stroke", "stroke": stroke, "user": user["username"]},
                    exclude=websocket,
                )
            elif mtype == "cursor":
                # Live cursor position — ephemeral (never persisted), broadcast
                # to peers so everyone sees where the others are pointing. Coords
                # are normalized 0..1 like strokes. We don't trust/clamp here;
                # the client renders defensively. Dropped silently if malformed.
                x = msg.get("x")
                y = msg.get("y")
                if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                    continue
                await _MANAGER.broadcast(
                    slug,
                    {"type": "cursor", "user": user["username"], "x": x, "y": y},
                    exclude=websocket,
                )
            elif mtype == "clear":
                # Likewise, only the drawer (or anyone when idle) may clear.
                game = pictionary.current_game(room["id"])
                if game is not None and user["id"] != game["drawer_user_id"]:
                    continue
                clear_strokes(room["id"])
                await _MANAGER.broadcast(
                    slug, {"type": "clear", "user": user["username"]}
                )
            elif mtype == "pictionary_start":
                # The sender becomes the drawer for a fresh round.
                game = pictionary.start_round(
                    room["id"], user["id"], user["username"]
                )
                # Fresh canvas for the new round.
                clear_strokes(room["id"])
                await _MANAGER.broadcast(
                    slug, {"type": "clear", "user": user["username"]}
                )
                await _broadcast_game_state(slug, room["id"])
            elif mtype == "chat":
                body = chat.clean_body(msg.get("body"))
                if body is None:
                    continue
                game = pictionary.current_game(room["id"])
                # An active round turns chat into guessing — but the drawer's
                # own messages are never treated as guesses.
                if game is not None and user["id"] != game["drawer_user_id"]:
                    correct = pictionary.is_correct_guess(game["secret_word"], body)
                    pictionary.record_guess(
                        game["id"], user["id"], user["username"], body, correct
                    )
                    if correct:
                        # Score the win, end the round, announce, then rotate to
                        # the next drawer and start a fresh round. The winning
                        # guess is NOT echoed as chat so the word isn't spoiled
                        # in the log before the result banner shows it.
                        pictionary.award_points(
                            room["id"], user["id"], user["username"],
                            pictionary.GUESS_POINTS,
                        )
                        pictionary.award_points(
                            room["id"], game["drawer_user_id"],
                            game["drawer_username"], pictionary.DRAWER_POINTS,
                        )
                        pictionary.end_round(
                            game["id"], user["id"], user["username"]
                        )
                        await _MANAGER.broadcast(
                            slug,
                            {
                                "type": "pictionary",
                                "result": pictionary.result_payload(
                                    game,
                                    user["username"],
                                    pictionary.get_scores(room["id"]),
                                ),
                            },
                        )
                        # Rotate to the next connected player and start over.
                        nxt = pictionary.next_drawer(
                            _MANAGER.members(slug), game["drawer_username"]
                        )
                        if nxt is not None:
                            pictionary.start_round(
                                room["id"], nxt["id"], nxt["username"]
                            )
                            clear_strokes(room["id"])
                            await _MANAGER.broadcast(
                                slug, {"type": "clear", "user": nxt["username"]}
                            )
                            await _broadcast_game_state(slug, room["id"])
                        continue  # don't also broadcast the guess as chat
                message = chat.persist_message(
                    room["id"], user["id"], user["username"], body
                )
                # Broadcast to everyone, including the sender, so the message
                # appears identically for all and stays in send order.
                await _MANAGER.broadcast(
                    slug, {"type": "chat", "message": message}
                )
    except WebSocketDisconnect:
        pass
    finally:
        _MANAGER.remove(slug, websocket)
        await _MANAGER.broadcast(
            slug, {"type": "presence", "members": _MANAGER.roster(slug)}
        )

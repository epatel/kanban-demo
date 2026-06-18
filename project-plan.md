# Doodle Together — Shared Project Plan

> Single source of truth for every agent working on this repo. **Read this first,
> and update the "Current state" + "Decisions" sections as you finish work.**

## Goal

A cozy, real-time, multiplayer drawing app. People sign up, join a room, and
draw together on a shared canvas — every stroke appears live for everyone in the
room. A chat sits beside the canvas, and a **Pictionary** mode lets one person
draw a secret word while others race to guess.

**The wow moment:** two browser windows, two users, same room, drawing together
in real time.

## Tech stack (decided — don't change without a note below)

- **Backend:** Python + **FastAPI**, served by **uvicorn**.
- **Realtime:** native **WebSockets** (FastAPI/Starlette).
- **Database:** **SQLite** via a versioned **migration runner** (`app/db.py`).
- **Frontend:** plain **HTML/CSS/vanilla JS** in `static/` — *no build tooling*.
- **Auth:** session cookie (`doodle_session`) backed by a `sessions` table.
- **Path prefix:** the app is mounted under `PATH_PREFIX` (default
  `/kanban-demo`). Everything is served from under it.

## Architecture & conventions

```mermaid
flowchart LR
  Browser["Browser (static/ HTML+JS)"] -- HTTP+WS --> Prefix["/kanban-demo mount"]
  Prefix --> API["FastAPI app (app/main.py)"]
  API --> Auth["app.auth router"]
  API --> Rooms["app.rooms router + WS"]
  API --> Chat["app.chat router + WS"]
  API --> Pict["app.pictionary router"]
  API --> DB["SQLite (app/db.py + migrations/)"]
```

- **Entry point:** the `Makefile`. `make setup | start | migrate | test`.
- **Always use the local `.venv`** — never install globally.
- **Database changes go through migrations only.** Add a new, higher-numbered
  file `migrations/NNN_description.sql`. They run in order on startup and via
  `make migrate`. Never edit an applied migration; never touch schema ad-hoc.
- **Feature routers:** create a module like `app/auth.py` exposing
  `router = APIRouter()`. `app/main.py:include_feature_routers()` auto-wires
  modules named `auth`, `rooms`, `chat`, `pictionary` — so just add the file.
  Routes you define are automatically served under the path prefix.
- **Client base path:** the frontend reads `window.__BASE_PATH__` (injected into
  `index.html`) and/or `GET {base}/api/config`. Build all fetch and WebSocket
  URLs from it — never hardcode `/kanban-demo`. For WebSockets, swap the scheme
  to `ws`/`wss` and keep the base path.
- **Tests:** add tests alongside each feature in `tests/`; they must pass via
  `make test` before a stage is done. Use the `temp_db` fixture (in
  `tests/conftest.py`) for DB isolation.

## Milestones

1. ✅ **Foundation** — repo skeleton, Makefile, `.venv`, migration runner,
   path-prefix mount, healthz, placeholder frontend, tests. *(this card)*
2. ✅ **Accounts** — sign up / log in / log out, sessions, `current_user`.
3. ✅ **Rooms + shared canvas** — create/join rooms, live strokes over WebSocket.
4. ⬜ **Chat** — realtime chat beside the canvas.
5. ⬜ **Pictionary mode** — secret word, drawer/guesser roles, scoring.
6. ⬜ **Cozy polish** — make it playful and good-looking; final UX pass.

## Decisions log

- **2026-06-18** — Foundation: FastAPI + SQLite + vanilla JS chosen for a
  one-command, no-build local app. App mounted under `PATH_PREFIX` on a parent
  Starlette app so the prefix covers routes, WS, and static. Migration runner
  records applied files in `schema_migrations`. Password hashing left to the
  Accounts task (prefer stdlib `hashlib.pbkdf2_hmac` to avoid heavy deps).
- **2026-06-18** — Rooms: `003_rooms.sql` adds `rooms` (unique `slug`, display
  `name`, `created_by`) and `strokes` (room FK, user, JSON `payload`,
  `created_at`) so late joiners replay the drawing. `app/rooms.py` exposes
  `POST /rooms` (create-or-join by name — slugified, idempotent), `GET /rooms`
  (list), `GET /rooms/{slug}/info` (metadata + live roster), and the WebSocket
  `GET /rooms/{slug}/ws`. All require `current_user`; the WS authenticates from
  the same `doodle_session` cookie (Starlette `WebSocket.cookies` reuses
  `current_user_optional`). An in-memory `RoomManager` tracks connections per
  slug; each incoming stroke is persisted then broadcast to *other* peers, and
  on connect we replay all stored strokes + broadcast presence. **Stroke wire
  format:** a normalized line *segment* `{x0,y0,x1,y1 in 0..1, color, size}`
  (resolution-independent), sent live on `pointermove`. There's also a `clear`
  action that wipes the room's strokes for everyone. Frontend is now a small
  SPA router (auth → lobby → room) using a `#room=<slug>` hash so a room is a
  shareable link; the canvas keeps a local stroke buffer and redraws from it on
  resize/replay to stay crisp at any DPR. **Foundation fix:** mounted sub-apps
  don't receive Starlette lifespan events, so the inner FastAPI `startup`
  migration never ran under a path prefix (`make start` left the DB
  un-migrated). `build_app()` now attaches a lifespan to the *outer* app that
  runs migrations — DB features work live, not just in tests.
- **2026-06-18** — Accounts: passwords hashed with stdlib
  `hashlib.pbkdf2_hmac` (sha256, 240k iterations, per-user 16-byte salt), stored
  as a self-describing `pbkdf2_sha256$iters$salt$hash` string — no bcrypt/passlib.
  Sessions are random `secrets.token_urlsafe(32)` tokens in the `sessions`
  table with a 14-day TTL, carried by the HttpOnly `doodle_session` cookie
  (`SameSite=lax`, `Path=/`). Expired sessions are treated as logged-out and
  pruned on access. `app/auth.py` exports two reusable dependencies for other
  features: `current_user` (raises 401) and `current_user_optional` (returns
  None). Username rules: 3–32 chars, `[A-Za-z0-9_.-]`; password ≥ 6 chars.

## Current state

- Foundation + Accounts + Rooms are in place and tested (`make test` → 20
  passing). `make start` serves `http://127.0.0.1:8000/kanban-demo/` and now
  auto-migrates on startup (see the outer-app lifespan fix in the decisions
  log). Verified the wow moment live: two tabs in the same room, a stroke drawn
  in one renders in the other in real time, and a refresh replays the drawing.
- DB migrations: `001_init.sql` (baseline `app_meta`), `002_accounts.sql`
  (`users`, `sessions`), `003_rooms.sql` (`rooms`, `strokes`). Next migration
  should be `004_*`.
- Accounts work end to end: `app/auth.py` exposes `POST /auth/signup`,
  `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, plus importable
  `current_user` / `current_user_optional` dependencies (reusable for both HTTP
  and WebSocket connections).
- Rooms work end to end: `app/rooms.py` exposes `POST /rooms`, `GET /rooms`,
  `GET /rooms/{slug}/info`, and the WebSocket `GET /rooms/{slug}/ws`. Strokes
  are persisted to `strokes` and broadcast to peers; a live presence roster is
  maintained in memory. Frontend (`static/`) is an SPA: auth card → room lobby
  (create/join + list) → shared canvas with color/swatches/brush-size/clear and
  a live "who's here" line, navigated via a `#room=<slug>` hash. All client URLs
  (incl. `ws://`/`wss://`) are built from `window.__BASE_PATH__`.
- **For the next cards (chat, pictionary):** follow the same pattern —
  `app/chat.py` / `app/pictionary.py` exposing `router`, auth via
  `current_user`, WS auth via `current_user_optional(websocket)`. The chat panel
  is meant to sit *beside* the canvas in the room view (`static/index.html`
  `#room` section); Pictionary builds on rooms (a per-room game: secret word,
  drawer/guesser roles, scoring). The in-memory `RoomManager` in `app/rooms.py`
  is a reference for per-room WS fan-out — chat can mirror it or you can import
  ideas from it. Strokes/rooms tables already exist; add a `004_*` migration for
  chat messages / game state.

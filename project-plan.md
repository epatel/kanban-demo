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
3. ⬜ **Rooms + shared canvas** — create/join rooms, live strokes over WebSocket.
4. ⬜ **Chat** — realtime chat beside the canvas.
5. ⬜ **Pictionary mode** — secret word, drawer/guesser roles, scoring.
6. ⬜ **Cozy polish** — make it playful and good-looking; final UX pass.

## Decisions log

- **2026-06-18** — Foundation: FastAPI + SQLite + vanilla JS chosen for a
  one-command, no-build local app. App mounted under `PATH_PREFIX` on a parent
  Starlette app so the prefix covers routes, WS, and static. Migration runner
  records applied files in `schema_migrations`. Password hashing left to the
  Accounts task (prefer stdlib `hashlib.pbkdf2_hmac` to avoid heavy deps).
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

- Foundation + Accounts are in place and tested (`make test` → 11 passing).
  `make start` serves `http://127.0.0.1:8000/kanban-demo/`.
- DB migrations: `001_init.sql` (baseline `app_meta`) and `002_accounts.sql`
  (`users`, `sessions`). Next migration should be `003_*`.
- Accounts work end to end: `app/auth.py` exposes `POST /auth/signup`,
  `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, plus importable
  `current_user` / `current_user_optional` dependencies. Frontend (`static/`)
  has a cozy log-in / sign-up card with tabbed modes, a signed-in top bar
  showing the username + a log-out button, and an error message line. All client
  URLs are built from `window.__BASE_PATH__`.
- Rooms, chat, and pictionary are still TODO — those are the next cards. Room
  endpoints/WebSockets should use `current_user` to identify the drawer.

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
4. ✅ **Chat** — realtime chat beside the canvas.
5. ✅ **Pictionary mode** — secret word, drawer/guesser roles, scoring.
6. ✅ **Cozy polish** — make it playful and good-looking; final UX pass.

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

- **2026-06-18** — Pictionary: followed the chat precedent and **extended the
  room WebSocket** again rather than opening a second socket. `005_pictionary.sql`
  adds `games` (room FK, `drawer_user_id` + denormalized `drawer_username`,
  `secret_word`, `state` `active`/`ended`, `winner_*`, `round_started_at`,
  `ended_at`), `scores` (UNIQUE per `room_id,user_id`, upserted points), and
  `guesses` (every guess, with a `correct` flag). `app/pictionary.py` is BOTH the
  game logic/data layer AND a tiny `router` (per the card's requirement): it
  exposes `GET /rooms/{slug}/pictionary` (current state, word hidden unless you're
  the drawer) and a 45-word built-in `WORD_LIST`. **The secret never leaks:**
  `public_state(room_id, for_username)` adds the `word` key *only* when the
  recipient is the drawer; everyone else gets `masked` (`"_ _ _"`) + `word_length`.
  Because broadcast is normally one-message-to-all, the room WS uses a new
  `RoomManager.send_personalized(slug, build)` to give each socket its own frame
  (drawer sees the word, guessers don't). WS protocol additions:
  `{type:"pictionary_start"}` (sender becomes drawer, canvas cleared, new round),
  `{type:"pictionary","state":{...}}` (per-recipient), and
  `{type:"pictionary","result":{...}}` (round outcome, broadcast to all — reveals
  the word *after* the round ends). **Guesses ride the existing `{type:"chat"}`
  message:** during an active round a non-drawer's chat body is checked against
  the word (case/space-insensitive); a correct guess scores (guesser
  `GUESS_POINTS=2`, drawer `DRAWER_POINTS=1`), ends the round, broadcasts the
  result, then **rotates to the next connected member** (`next_drawer` over
  `RoomManager.members`) and auto-starts a fresh round. The winning guess is NOT
  echoed to chat so the word isn't spoiled in the log. **Draw lock:** during an
  active round the WS drops `stroke`/`clear` from anyone but the drawer, and the
  frontend disables the canvas + shows a striped overlay for guessers. To track
  per-user identity for rotation/draw-lock, `RoomManager` now stores
  `{username,id}` per socket (was username-only) — `roster()` still returns
  usernames so existing tests are unaffected. Frontend adds a game bar (Start
  Pictionary / New round, drawer's word or masked hint, count-up timer,
  result banner, live scoreboard). Verified live in two tabs using **two hosts**
  (`127.0.0.1` + `localhost`) so each tab has its own session cookie = two real
  users: alice drew "volcano", bob guessed it in chat, scores went bob 2 / alice
  1, and the round rotated to bob with a fresh hidden word.
- **2026-06-18** — Chat: chose to **extend the room WebSocket protocol** rather
  than open a second socket or add a chat HTTP router. The room WS already
  speaks typed messages (`{type:"stroke"}`, `{type:"clear"}`), so chat just adds
  a `{type:"chat"}` kind — one connection, one auth path, one `RoomManager`
  fan-out, and the chat literally rides beside the canvas. `004_chat.sql` adds
  `messages` (room FK, `user_id`, denormalized `username` snapshot, `body`,
  `created_at`). `app/chat.py` is the chat **data layer only** (no `router`):
  `persist_message`, `load_recent_messages` (last 50, oldest-first),
  `clean_body` (trim, drop blanks, cap 2000 chars). `app/rooms.py`'s WS handler
  imports it: the `init` frame now carries `messages`, and a `{type:"chat",
  "body":...}` is persisted then broadcast to **everyone incl. the sender** as
  `{type:"chat","message":{id,user,body,created_at}}` (so ordering is identical
  for all clients). Frontend adds a `.chat` sidebar in a `.room-body` grid
  (canvas | 300px chat), reusing the existing room socket; messages render with
  `textContent` (no HTML injection), autoscroll only when already near the
  bottom. **Rooms race fix (latent bug surfaced by chat):** the WS now sends the
  `init` frame **before** registering the socket in `RoomManager`, so a
  concurrent peer's `presence` broadcast can never be delivered ahead of a
  client's own `init` (the init roster includes the newcomer explicitly). This
  removed a flaky ordering in `test_rooms` that the extra init DB query exposed.

- **2026-06-18** — Cozy polish (milestone 6): a CSS/UX-only final coat plus one
  small, ephemeral WS addition — **no schema change** (next migration is still
  `006_*` if ever needed). `static/style.css` was rebuilt around design tokens
  (`--r-*` radii, `--shadow-*`, `--ease` overshoot, a rounded `--font` stack
  using `ui-rounded`) and a warmer palette; every screen (auth/lobby/room/chat/
  game) shares the look. New niceties, all vanilla JS in `static/app.js`:
  **(1) live cursors** — a new ephemeral WS message `{"type":"cursor","x","y"}`
  (normalized 0..1, throttled ~22fps) broadcast to peers and rendered as a
  colored, name-labelled dot; **never persisted** (see the `cursor` branch in
  `room_ws`, which sits *before* `clear`). The cursors overlay is `z-index:5`
  (above the `.draw-lock` at 4) so a guesser can watch the drawer's cursor.
  **(2) Eraser** — the pen/eraser toggle adds an `erase:true` flag to the stroke
  wire payload; `drawSegment` honors it with `globalCompositeOperation =
  "destination-out"` so it truly removes pixels (grid paper shows through) and
  replays correctly from the buffer. The backend stores stroke payloads opaquely
  so no server change was needed. **(3) Presence avatars** — deterministic
  HSL color per username (`colorFor`) drives stacked avatar chips *and* the
  matching cursor color. **(4) Join/leave toasts** — `renderMembers` diffs the
  roster against the previous one (first roster suppressed) and pops a toast.
  **(5) Sound** — tiny WebAudio blips (no asset files), **off by default**,
  persisted in `localStorage` under `doodle_sound`, toggled from the top bar.
  **(6) Empty/loading states** — lobby shimmer skeletons, a canvas "drag to
  draw" hint that hides once strokes exist, friendlier presence/connection copy,
  a "Watching — guess in chat!" badge on the draw-lock. Mobile breakpoint moved
  to 760px and tuned. Tests: added `test_cursor_broadcasts_to_peer_but_is_not_
  persisted` and `test_eraser_stroke_round_trips` to `tests/test_rooms.py`
  (`make test` → **38 passing**). Verified live in two tabs (127.0.0.1 +
  localhost = two real users): cozy theme, real-time draw sync, chat bubbles,
  a full Pictionary round (drawer sees the word, guesser sees the masked hint,
  correct guess scores bob 2 / alice 1 and rotates the drawer), presence
  avatars, and bob's live cursor visible on alice's canvas. No console errors.

## Current state

- Foundation + Accounts + Rooms + Chat + Pictionary + **Cozy polish** are in
  place and tested (`make test` → **38 passing**). `make start` serves
  `http://127.0.0.1:8000/kanban-demo/` and auto-migrates on startup (see the
  outer-app lifespan fix in the decisions log). Verified the wow moment live:
  two tabs in the same room, a stroke drawn in one renders in the other in real
  time, and a refresh replays the drawing. **Chat verified live too.**
  **Pictionary verified live too:** two tabs as two real users (point one tab at
  `127.0.0.1` and the other at `localhost` so each has its own session cookie) —
  start a round, the drawer sees the word while the guesser sees only a masked
  hint, the drawer's strokes appear on the guesser's locked canvas, a correct
  chat guess scores + announces the winner + rotates the drawer for the next
  round.
- DB migrations: `001_init.sql` (baseline `app_meta`), `002_accounts.sql`
  (`users`, `sessions`), `003_rooms.sql` (`rooms`, `strokes`), `004_chat.sql`
  (`messages`), `005_pictionary.sql` (`games`, `scores`, `guesses`). Next
  migration should be `006_*`.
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
- Chat lives end to end: `app/chat.py` (data layer), `messages` table, and the
  `{type:"chat"}` extension to the room WS in `app/rooms.py`. The frontend chat
  sidebar sits beside the canvas in the room view (`#room` → `.room-body`).
- Pictionary lives end to end: `app/pictionary.py` (game logic/data layer +
  `GET /rooms/{slug}/pictionary` router), `games`/`scores`/`guesses` tables, and
  the `pictionary_start`/`pictionary` extensions to the room WS in `app/rooms.py`.
  Frontend adds the `#game` bar (start/new-round button, drawer word or masked
  hint, count-up timer, result banner, scoreboard) and a `.draw-lock` overlay
  that disables the canvas for non-drawers. The room `init` frame now also
  carries a `pictionary` state object so a fresh/late join sees the current round.
- Cozy polish (milestone 6) is done — see its decision entry. The whole roadmap
  (milestones 1–6) is complete: accounts, rooms + shared canvas, chat,
  Pictionary, and the final visual/UX pass all work and are verified live.
- **If you pick this up next** (further polish or new features): the four feature
  routers (auth/rooms/chat/pictionary) and the SPA frontend (`static/`) are
  stable and fully tested. Keep building URLs from `window.__BASE_PATH__`; run
  `make test` (**38**) before finishing. If you touch the WS, note the
  **init-before-register** ordering in `room_ws`, the per-recipient
  `RoomManager.send_personalized` (Pictionary), and that the new `cursor` message
  is **ephemeral** (broadcast only, never persisted). The stroke wire payload now
  carries an optional `erase:true` flag (true-erase via `destination-out`);
  stroke payloads are stored opaquely so client-only stroke changes need no
  server work. Style is token-driven in `static/style.css` (`--r-*`, `--shadow-*`,
  `--font`); sound is off by default (`localStorage` key `doodle_sound`).

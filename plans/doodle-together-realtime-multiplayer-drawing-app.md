# Doodle Together — Epic Plan

> 📌 The canonical Shared Project Plan lives at **[`../project-plan.md`](../project-plan.md)**.
> Read it first — it holds the goal, tech stack, architecture, conventions,
> milestones, decisions log, and current state.

## How to work on a card in this epic

1. **Read [`../project-plan.md`](../project-plan.md)** end to end before coding.
2. Follow the conventions there: local `.venv`, migrations only for DB changes,
   feature routers as `app/<name>.py` exposing `router`, build client URLs from
   `window.__BASE_PATH__`, tests pass via `make test`.
3. When done, **update `../project-plan.md`**: tick your milestone, append any
   decisions, and refresh the "Current state" section so the next card starts
   from truth.

## Current state (see `../project-plan.md` for the full picture)

- ✅ Milestone 1 (Foundation), ✅ 2 (Accounts), ✅ 3 (Rooms + shared canvas),
  ✅ 4 (Chat beside the canvas), ✅ 5 (Pictionary mode), ✅ 6 (Cozy polish).
  **The whole roadmap is complete.**
- Live multiplayer drawing, chat, AND Pictionary are verified working: two tabs,
  same room, strokes/chat sync in real time over WebSockets and replay on
  reconnect; a Pictionary round assigns a secret word to a drawer, hides it from
  guessers, scores a correct chat guess, and rotates the drawer.
- Pictionary was built by **extending the room WebSocket** again (one socket):
  `{type:"pictionary_start"}` + per-recipient `{type:"pictionary","state"}` and a
  broadcast `{type:"pictionary","result"}`; guesses ride the existing
  `{type:"chat"}`. The secret word reaches **only the drawer** via a new
  `RoomManager.send_personalized`. New migration `005_pictionary.sql`
  (`games`/`scores`/`guesses`); logic + a `GET /rooms/{slug}/pictionary` router
  in `app/pictionary.py`. `make test` → 36 passing. See the Pictionary decision
  entry in `../project-plan.md`.
- Cozy polish (final UX/visual pass) shipped: a token-driven CSS refresh across
  every screen plus playful touches — **live cursors** (a new ephemeral
  `{"type":"cursor"}` WS message, never persisted), an **eraser** (optional
  `erase:true` stroke flag, true `destination-out` erase), presence **avatars**
  with color-matched cursors, **join/leave toasts**, optional **sound** (off by
  default), and friendlier empty/loading/error states. No schema change.
  `make test` → **38 passing**; verified live in two tabs end to end. See the
  Cozy-polish decision entry in `../project-plan.md` for specifics.

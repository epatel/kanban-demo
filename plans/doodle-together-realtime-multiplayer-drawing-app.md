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
  ✅ 4 (Chat beside the canvas).
- Live multiplayer drawing AND chat are verified working: two tabs, same room,
  strokes and chat messages sync in real time over WebSockets; both replay on
  reconnect.
- Chat was built by **extending the room WebSocket** with a `{type:"chat"}`
  message (one socket, one auth path) rather than a second connection — see the
  Chat decision entry in `../project-plan.md`. New migration `004_chat.sql`
  (`messages`); chat data layer in `app/chat.py`.
- Next up: ⬜ 5 Pictionary, ⬜ 6 Cozy polish. Pictionary builds on
  `app/rooms.py` — see the rooms/chat decision entries and the "next card" note
  in `../project-plan.md`.

# 🎨 Build "Doodle Together"

Build a cozy, real-time, multiplayer drawing app — and **build it yourself**: plan
the work, break it into tasks, and ship it.

## The idea

People sign up, join a room, and draw on a **shared canvas** together — every
stroke shows up live for everyone in the room. There's a **chat** beside the
canvas, and a **Pictionary** mode where one person draws a secret word and the
others race to guess it.

Make it playful and good-looking. The "wow" moment: **two browser windows, two
users, same room, drawing together in real time.**

## Constraints

- **Python backend** with a **database** and **WebSockets** for realtime.
- **Accounts** (sign up / log in).
- Runs **locally** with one command.
- Keep it simple to run — no heavy build tooling.
- The **server** should support serving from under a path prefix — `/kanban-demo`.

## Conventions (always follow these)

- **Project setup**: set the project up following the conventions at
  <https://ai.memention.net/setup> — fetch it and apply the relevant patterns,
  including the *Shared Project Plan* (`project-plan.md`).
- **Python**: always use a **local `.venv`** (create it, install into it, run from
  it). Never install globally.
- **Database**: whenever you add or change the database, add it through a
  **migration path** (versioned, ordered migrations that run on startup) — never
  ad-hoc schema edits.
- **Makefile**: add a `Makefile` as the project's one obvious entry point, with
  targets for the common tasks — at least `setup` (create the `.venv` and install
  deps), `start` (run the app), `migrate` (run DB migrations), and `test` (run the
  tests).
- **Tests**: add tests as you build each piece, and make them runnable via
  `make test`. Don't mark a stage done if its tests don't pass.
- **Shortcuts**: add `create_shortcut` entries so the app is one click to run —
  "Start app" → `make start`, "Run tests" → `make test` (relative commands; they
  run from the project root).

## How to work

You are the **planner** — the first agent. Keep your own work small: lay the
minimal foundation, then let spawned tasks build the features. You decide the
architecture and stages. Your branch reaches `main` only when your card is merged.

1. **Foundation**: repo skeleton, `Makefile`, `.venv` setup, `project-plan.md`.
2. **Tasks**: break the rest into `create_todo` items and chain them with
   `requires` — the first requires **your own card**, each next requires the
   previous — so every task branches off a `main` that already has the prior work.
3. **On every task**: `autostart: true`, `auto_approve: 2` (direct merge), the
   `requires` above, and `use_chrome: true` for tasks that check the UI.

Have fun. 🚀

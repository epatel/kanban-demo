# 🎨 Doodle Together

A cozy, real-time, multiplayer drawing app. Sign up, join a room, and draw on a
shared canvas with friends — every stroke shows up live. There's a chat beside
the canvas and a Pictionary mode for guessing games.

## Quick start

```bash
make setup   # create .venv and install dependencies (once)
make start   # run the app
```

Then open **http://127.0.0.1:8000/kanban-demo/**.

The wow moment: open it in **two browser windows**, join the same room, and draw
together in real time.

## Commands

| Command        | What it does                                   |
| -------------- | ---------------------------------------------- |
| `make setup`   | Create `.venv` and install dependencies        |
| `make start`   | Run the app (uvicorn)                           |
| `make migrate` | Apply database migrations                       |
| `make test`    | Run the test suite                              |
| `make clean`   | Remove `.venv` and local data                   |

## How it's built

- **Python + FastAPI** backend, **SQLite** database, native **WebSockets** for
  realtime.
- **Vanilla HTML/CSS/JS** frontend in `static/` — no build tooling.
- Served under a configurable **path prefix** (`PATH_PREFIX`, default
  `/kanban-demo`).

See [`project-plan.md`](./project-plan.md) for architecture, conventions, and
the roadmap.

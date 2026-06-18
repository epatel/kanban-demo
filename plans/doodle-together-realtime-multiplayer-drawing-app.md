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

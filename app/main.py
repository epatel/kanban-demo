"""FastAPI application factory.

The app is built once and then mounted under the configured PATH_PREFIX
(default `/kanban-demo`) on a parent Starlette app, so EVERY route, websocket
and static asset is served from under the prefix. Set PATH_PREFIX="" to serve
from the root.

Feature tasks should add their routers via `include_feature_routers(api)` below
rather than mounting things on the parent app directly — that keeps the prefix
working automatically.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.applications import Starlette
from starlette.routing import Mount

from . import config, db


def build_api() -> FastAPI:
    """Build the inner FastAPI app (without the path prefix)."""
    api = FastAPI(title="Doodle Together")

    @api.on_event("startup")
    def _startup() -> None:
        config.ensure_dirs()
        db.run_migrations()

    @api.get("/healthz")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok", "app": "doodle-together"})

    @api.get("/api/config")
    def client_config() -> JSONResponse:
        # The frontend reads this to learn its own base path for building
        # links and websocket URLs.
        return JSONResponse({"base_path": config.PATH_PREFIX})

    @api.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        index_file = config.STATIC_DIR / "index.html"
        html = index_file.read_text()
        # Inject the base path so the static frontend works under any prefix.
        html = html.replace("{{BASE_PATH}}", config.PATH_PREFIX)
        return HTMLResponse(html)

    # Feature routers (auth, rooms, chat, pictionary, ...) attach here.
    include_feature_routers(api)

    # Static assets last so feature routes take precedence.
    if config.STATIC_DIR.exists():
        api.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")

    return api


def include_feature_routers(api: FastAPI) -> None:
    """Attach feature routers if their modules exist.

    Feature tasks create modules like `app.auth`, `app.rooms`, etc., each
    exposing a `router` (APIRouter). They get wired in here. Imports are guarded
    so the foundation runs before any feature exists.
    """
    for module_name in ("auth", "rooms", "chat", "pictionary"):
        try:
            module = __import__(f"app.{module_name}", fromlist=["router"])
        except ImportError:
            continue
        router = getattr(module, "router", None)
        if router is not None:
            api.include_router(router)


def build_app() -> Starlette:
    """Build the outer app, mounting the API under PATH_PREFIX.

    NOTE: Starlette does not propagate lifespan/startup events to *mounted*
    sub-applications, so the inner FastAPI app's `@on_event("startup")` would
    never fire under a path prefix — leaving the database un-migrated. We give
    the outer app its own lifespan that runs the migrations so DB-backed
    features work on `make start`, not just in tests.
    """
    api = build_api()
    if config.PATH_PREFIX:

        @asynccontextmanager
        async def lifespan(_app: Starlette):
            config.ensure_dirs()
            db.run_migrations()
            yield

        return Starlette(
            routes=[Mount(config.PATH_PREFIX, app=api)], lifespan=lifespan
        )
    return api  # type: ignore[return-value]


app = build_app()

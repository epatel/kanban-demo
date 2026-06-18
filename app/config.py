"""Central configuration. All settings come from the environment with sane
local-dev defaults so the app runs with one command and no setup."""
import os
from pathlib import Path

# Repo root (one level above the `app` package).
BASE_DIR = Path(__file__).resolve().parent.parent

# Where the app is served from. The server must support running under a path
# prefix; default to the required "/kanban-demo". Set PATH_PREFIX="" to serve
# from the root.
PATH_PREFIX = os.environ.get("PATH_PREFIX", "/kanban-demo").rstrip("/")

# SQLite database location (kept out of git via the data/ ignore rule).
DATA_DIR = Path(os.environ.get("DOODLE_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("DOODLE_DB_PATH", DATA_DIR / "doodle.db"))

# Ordered, versioned SQL migrations live here.
MIGRATIONS_DIR = BASE_DIR / "migrations"

# Static frontend assets.
STATIC_DIR = BASE_DIR / "static"

# Secret used to sign session cookies. Override in production.
SECRET_KEY = os.environ.get("DOODLE_SECRET_KEY", "dev-secret-change-me")

# Session cookie name.
SESSION_COOKIE = "doodle_session"


def ensure_dirs() -> None:
    """Create runtime directories that must exist before the app starts."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

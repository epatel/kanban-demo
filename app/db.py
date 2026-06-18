"""SQLite access + a tiny versioned migration runner.

Migrations are plain `.sql` files in `migrations/`, named `NNN_description.sql`
(e.g. `001_init.sql`). They run in filename order on startup. Applied versions
are recorded in `schema_migrations` so each file runs exactly once. NEVER edit
the schema ad-hoc — always add a new, higher-numbered migration file.
"""
import sqlite3
from pathlib import Path

from . import config


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with sensible defaults for a web app."""
    path = Path(db_path) if db_path else config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _applied_versions(conn: sqlite3.Connection) -> set[str]:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version    TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.commit()
    return {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}


def discover_migrations(migrations_dir: Path | None = None) -> list[Path]:
    """Return migration files sorted by their numeric prefix."""
    directory = Path(migrations_dir) if migrations_dir else config.MIGRATIONS_DIR
    if not directory.exists():
        return []
    return sorted(directory.glob("*.sql"), key=lambda p: p.name)


def run_migrations(
    db_path: Path | None = None,
    migrations_dir: Path | None = None,
) -> list[str]:
    """Apply any not-yet-applied migrations in order. Returns versions applied."""
    conn = connect(db_path)
    try:
        applied = _applied_versions(conn)
        newly_applied: list[str] = []
        for path in discover_migrations(migrations_dir):
            version = path.name
            if version in applied:
                continue
            sql = path.read_text()
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version) VALUES (?)", (version,)
            )
            conn.commit()
            newly_applied.append(version)
        return newly_applied
    finally:
        conn.close()

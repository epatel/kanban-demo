"""Shared test fixtures. Each test gets an isolated temp database so the suite
never touches the developer's real data/ directory."""
import os
import tempfile

import pytest


@pytest.fixture()
def temp_db(monkeypatch):
    """Point the app at a throwaway SQLite file for the duration of a test."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    monkeypatch.setenv("DOODLE_DB_PATH", path)

    # Reload config + db so they pick up the patched env var.
    import importlib

    from app import config as config_module
    from app import db as db_module

    importlib.reload(config_module)
    importlib.reload(db_module)

    yield path

    try:
        os.remove(path)
    except OSError:
        pass

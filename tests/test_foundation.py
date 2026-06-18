"""Foundation tests: migrations apply, are idempotent, and the app serves
healthz + config under the path prefix."""
import importlib

from fastapi.testclient import TestClient


def test_migrations_apply_and_are_idempotent(temp_db):
    from app import db as db_module

    applied = db_module.run_migrations()
    assert "001_init.sql" in applied

    # Running again applies nothing new.
    assert db_module.run_migrations() == []

    # The baseline table exists and is populated.
    conn = db_module.connect()
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'app_name'").fetchone()
    conn.close()
    assert row["value"] == "Doodle Together"


def test_healthz_under_prefix(temp_db, monkeypatch):
    monkeypatch.setenv("PATH_PREFIX", "/kanban-demo")
    from app import config as config_module
    from app import main as main_module

    importlib.reload(config_module)
    importlib.reload(main_module)

    client = TestClient(main_module.app)

    # Not served at the root...
    assert client.get("/healthz").status_code == 404
    # ...but served under the prefix.
    resp = client.get("/kanban-demo/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    cfg = client.get("/kanban-demo/api/config")
    assert cfg.json()["base_path"] == "/kanban-demo"


def test_index_injects_base_path(temp_db, monkeypatch):
    monkeypatch.setenv("PATH_PREFIX", "/kanban-demo")
    from app import config as config_module
    from app import main as main_module

    importlib.reload(config_module)
    importlib.reload(main_module)

    client = TestClient(main_module.app)
    html = client.get("/kanban-demo/").text
    assert "{{BASE_PATH}}" not in html
    assert "/kanban-demo/static/app.js" in html

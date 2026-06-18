"""Account tests: signup, duplicate rejection, login cookie, /auth/me, logout."""
import importlib

import pytest
from fastapi.testclient import TestClient

from app import config as config_module


@pytest.fixture()
def client(temp_db, monkeypatch):
    """A TestClient on an app freshly built against the temp database."""
    monkeypatch.setenv("PATH_PREFIX", "")
    importlib.reload(config_module)
    from app import auth as auth_module
    from app import main as main_module

    importlib.reload(auth_module)
    importlib.reload(main_module)
    # Migrations run on startup; ensure tables exist for direct route calls too.
    from app import db as db_module

    db_module.run_migrations()
    return TestClient(main_module.app)


def test_accounts_migration_creates_tables(temp_db):
    from app import db as db_module

    db_module.run_migrations()
    conn = db_module.connect()
    names = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()
    assert {"users", "sessions"} <= names


def test_signup_creates_user_and_sets_cookie(client):
    resp = client.post("/auth/signup", json={"username": "ada", "password": "secret1"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["username"] == "ada"
    assert config_module.SESSION_COOKIE in resp.cookies


def test_duplicate_username_rejected(client):
    client.post("/auth/signup", json={"username": "grace", "password": "secret1"})
    dup = client.post("/auth/signup", json={"username": "grace", "password": "other1"})
    assert dup.status_code == 409


def test_login_sets_cookie(client):
    client.post("/auth/signup", json={"username": "linus", "password": "secret1"})
    # Drop the signup session cookie so we test login in isolation.
    client.cookies.clear()
    resp = client.post("/auth/login", json={"username": "linus", "password": "secret1"})
    assert resp.status_code == 200, resp.text
    assert config_module.SESSION_COOKIE in resp.cookies
    assert resp.json()["user"]["username"] == "linus"


def test_login_wrong_password_rejected(client):
    client.post("/auth/signup", json={"username": "edsger", "password": "secret1"})
    client.cookies.clear()
    resp = client.post("/auth/login", json={"username": "edsger", "password": "wrongpw"})
    assert resp.status_code == 401


def test_me_returns_user_when_authed_and_401_when_not(client):
    # Not authed → 401.
    assert client.get("/auth/me").status_code == 401

    client.post("/auth/signup", json={"username": "alan", "password": "secret1"})
    resp = client.get("/auth/me")
    assert resp.status_code == 200
    assert resp.json()["user"]["username"] == "alan"


def test_logout_clears_session(client):
    client.post("/auth/signup", json={"username": "katherine", "password": "secret1"})
    assert client.get("/auth/me").status_code == 200

    out = client.post("/auth/logout")
    assert out.status_code == 200
    # The session is gone server-side: /auth/me now rejects.
    assert client.get("/auth/me").status_code == 401


def test_password_is_hashed_not_plaintext(client):
    client.post("/auth/signup", json={"username": "margaret", "password": "secret1"})
    from app import db as db_module

    conn = db_module.connect()
    row = conn.execute(
        "SELECT password_hash FROM users WHERE username = 'margaret'"
    ).fetchone()
    conn.close()
    assert "secret1" not in row["password_hash"]
    assert row["password_hash"].startswith("pbkdf2_")

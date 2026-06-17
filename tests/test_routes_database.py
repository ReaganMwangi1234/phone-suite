"""Tests for the database-configuration + app-settings CRUD endpoints.

Driven with the SQLite dialect so the whole pipeline (verify -> switch the
app's engine -> create tables -> save encrypted appinfo -> CRUD) is exercised.
The primary engine is restored after each test.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import crypto_store, db
from api.main import app


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(crypto_store, "APPINFO_PATH", tmp_path / "appinfo.log")
    with TestClient(app) as test_client:
        yield test_client
    # Restore the shared test database engine for subsequent tests.
    db.configure_database(os.environ["DATABASE_URL"])
    db.init_db()


def _cfg(tmp_path: Path) -> dict[str, object]:
    return {"dialect": "sqlite", "database": str(tmp_path / "ext.db")}


def test_friendly_db_error_login_hint() -> None:
    from api.routes_database import _friendly_db_error

    msg = _friendly_db_error(Exception("[28000] Login failed for user 'sa'. (18456)"))
    assert "Windows Authentication" in msg
    plain = _friendly_db_error(Exception("some other error"))
    assert plain == "some other error"


def test_database_test_connection(client: TestClient, tmp_path: Path) -> None:
    resp = client.post("/database/test", json=_cfg(tmp_path))
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_database_list_sqlite(client: TestClient, tmp_path: Path) -> None:
    resp = client.post("/database/databases", json=_cfg(tmp_path))
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["databases"] == [str(tmp_path / "ext.db")]


def test_database_configure_switches_engine(client: TestClient, tmp_path: Path) -> None:
    resp = client.put("/database", json=_cfg(tmp_path))
    assert resp.status_code == 200
    body = resp.json()
    assert body["configured"] is True
    assert body["connected"] is True
    assert body["dialect"] == "sqlite"
    # appinfo.log written (encrypted) and the new DB file created with tables.
    assert (tmp_path / "appinfo.log").exists()
    assert (tmp_path / "ext.db").exists()
    # The app's engine now points at the new database.
    assert db.engine.url.get_backend_name() == "sqlite"
    assert (db.engine.url.database or "").endswith("ext.db")


def test_db_settings_crud(client: TestClient, tmp_path: Path) -> None:
    client.put("/database", json=_cfg(tmp_path))

    up = client.put("/db-settings/custom_key", json={"value": "hello"})
    assert up.status_code == 200
    rows = client.get("/db-settings").json()
    assert {"key": "custom_key", "value": "hello"} in rows

    deleted = client.delete("/db-settings/custom_key").json()
    assert deleted["deleted"] is True
    keys = [r["key"] for r in client.get("/db-settings").json()]
    assert "custom_key" not in keys


def test_database_forget_reverts(client: TestClient, tmp_path: Path) -> None:
    client.put("/database", json=_cfg(tmp_path))
    resp = client.delete("/database")
    assert resp.json()["configured"] is False

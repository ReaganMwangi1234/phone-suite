"""Tests for connection-string building, verification, and the encrypted store."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote_plus

import pytest

from api import crypto_store, external_db
from api.external_db import DbConfig


def _odbc_connstr(url: str) -> str:
    assert url.startswith("mssql+pyodbc:///?odbc_connect=")
    return unquote_plus(url.split("odbc_connect=", 1)[1])


def test_build_url_mssql() -> None:
    conn = _odbc_connstr(
        external_db.build_url(
            DbConfig(
                dialect="mssql",
                server="db.example.com",
                port=1433,
                database="leads",
                username="sa",
                password="p@ss word",
                driver="ODBC Driver 18 for SQL Server",
            )
        )
    )
    assert "DRIVER={ODBC Driver 18 for SQL Server}" in conn
    assert "SERVER=db.example.com,1433" in conn  # comma, not colon, for MSSQL
    assert "DATABASE=leads" in conn
    assert "UID=sa" in conn
    assert "PWD=p@ss word" in conn  # spaces/special chars fine (whole str encoded)


def test_build_url_mssql_windows_auth_and_named_instance() -> None:
    conn = _odbc_connstr(
        external_db.build_url(
            DbConfig(dialect="mssql", server="localhost\\SQLEXPRESS", database="leads")
        )
    )
    assert "Trusted_Connection=yes" in conn  # no username -> Windows auth
    assert "UID=" not in conn
    assert "SERVER=localhost\\SQLEXPRESS" in conn  # named instance, no port


def test_resolve_mssql_driver_returns_a_driver() -> None:
    assert external_db.resolve_mssql_driver(None)
    assert isinstance(external_db.resolve_mssql_driver("ODBC Driver 18 for SQL Server"), str)


def test_build_url_postgresql() -> None:
    url = external_db.build_url(
        DbConfig(
            dialect="postgresql",
            server="pg",
            port=5432,
            database="leads",
            username="u",
            password="pw",
        )
    )
    assert url == "postgresql+psycopg://u:pw@pg:5432/leads"


def test_build_url_sqlite() -> None:
    url = external_db.build_url(DbConfig(dialect="sqlite", database="/tmp/x.db"))
    assert url == "sqlite:////tmp/x.db"


def test_build_url_unsupported() -> None:
    with pytest.raises(ValueError):
        external_db.build_url(DbConfig(dialect="oracle"))


def test_verify_sqlite(tmp_path: Path) -> None:
    # Connecting to a fresh sqlite file should succeed.
    external_db.verify(DbConfig(dialect="sqlite", database=str(tmp_path / "v.db")))


def test_list_databases_sqlite(tmp_path: Path) -> None:
    p = str(tmp_path / "x.db")
    assert external_db.list_databases(DbConfig(dialect="sqlite", database=p)) == [p]
    assert external_db.list_databases(DbConfig(dialect="sqlite", database="")) == []


def test_list_sql_defined_for_server_dialects() -> None:
    # The listing queries exist for the server dialects (run against real servers).
    assert "sys.databases" in external_db._LIST_SQL["mssql"]
    assert "pg_database" in external_db._LIST_SQL["postgresql"]


def test_crypto_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crypto_store, "APPINFO_PATH", tmp_path / "appinfo.log")
    payload = {"dialect": "mssql", "server": "x", "password": "secret"}
    crypto_store.save_appinfo(payload)

    raw = (tmp_path / "appinfo.log").read_bytes()
    assert b"secret" not in raw  # encrypted on disk
    assert b"server" not in raw

    assert crypto_store.load_appinfo() == payload
    crypto_store.clear_appinfo()
    assert crypto_store.load_appinfo() is None

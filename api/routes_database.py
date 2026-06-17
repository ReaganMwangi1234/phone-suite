"""Configure the application database (MSSQL primary) + app-settings CRUD.

Pointing the app at a database here switches *all* storage — contacts, calls,
transcripts, consent, DNC, audit, and settings — to it. The connection is
verified, tables are created, and the connection string is saved encrypted in
appinfo.log so it's restored on the next start.

- GET    /database              current connection status (password masked)
- POST   /database/test         verify a connection without saving
- PUT    /database              verify, switch the app to it, create tables, save
- DELETE /database              revert to the default DATABASE_URL
- GET    /db-settings           list settings stored in the database
- PUT    /db-settings/{key}     upsert a setting
- DELETE /db-settings/{key}     delete a setting
"""

from __future__ import annotations

import logging
from dataclasses import asdict

from fastapi import APIRouter, HTTPException
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from api import crypto_store, db, external_db, settings_store
from api.db import AppSetting, SessionLocal
from api.external_db import SUPPORTED_DIALECTS, DbConfig, build_url
from api.schemas import (
    DatabaseConfigRequest,
    DatabaseListResult,
    DatabaseStatus,
    DbSettingRow,
    DbSettingUpsert,
    TestResult,
)
from core.config import settings

router = APIRouter()
logger = logging.getLogger("phone_suite.database")


def _config_from_request(payload: DatabaseConfigRequest) -> DbConfig:
    if payload.dialect not in SUPPORTED_DIALECTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported dialect; choose one of {list(SUPPORTED_DIALECTS)}.",
        )
    password = payload.password
    if not password:  # blank on update -> reuse the stored password
        stored = crypto_store.load_appinfo()
        if stored and stored.get("server") == payload.server:
            password = stored.get("password", "")
    cfg = DbConfig(
        dialect=payload.dialect,
        server=payload.server,
        port=payload.port,
        database=payload.database,
        username=payload.username,
        password=password or "",
    )
    if payload.driver:
        cfg.driver = payload.driver
    cfg.encrypt = payload.encrypt
    # Use whatever SQL Server ODBC driver is actually installed on this machine.
    if cfg.dialect == "mssql":
        cfg.driver = external_db.resolve_mssql_driver(payload.driver)
    return cfg


@router.get("/database/drivers")
def database_drivers() -> dict[str, object]:
    """Installed ODBC drivers + the SQL Server driver we'd use (diagnostic)."""
    return {
        "drivers": external_db.installed_odbc_drivers(),
        "mssql_driver": external_db.resolve_mssql_driver(None),
    }


def _friendly_db_error(exc: Exception) -> str:
    """Append actionable guidance to common SQL Server connection errors."""
    msg = str(exc)
    low = msg.lower()
    if "login failed" in low or "18456" in low or "28000" in low:
        hint = (
            "Login failed. If you connect to SQL Server with Windows "
            "Authentication (as in SSMS), leave Username and Password BLANK to use "
            "it. To use 'sa' or a SQL login, enable 'SQL Server and Windows "
            "Authentication mode' (Mixed Mode), make sure the login is enabled, and "
            "check the password."
        )
    elif "data source name not found" in low or "im002" in low:
        hint = "The ODBC driver isn't installed — install 'ODBC Driver 18 for SQL Server'."
    elif (
        "server was not found" in low
        or "08001" in low
        or "network-related" in low
        or "could not open a connection" in low
    ):
        hint = (
            "Couldn't reach the server. Check the server name/instance, that SQL "
            "Server is running, and that TCP/IP is enabled (SQL Server Configuration "
            "Manager)."
        )
    elif "cannot open database" in low:
        hint = "Connected, but can't open that database - pick a different one."
    else:
        hint = ""
    return f"{msg}  ->  {hint}" if hint else msg


def _can_connect() -> bool:
    try:
        with db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _active_matches(info: dict[str, object]) -> bool:
    """True if the app's current engine is actually the saved configuration
    (not a boot-time fallback)."""
    try:
        saved = make_url(build_url(DbConfig(**info)))  # type: ignore[arg-type]
    except Exception:
        return False
    current = db.engine.url
    return (
        saved.get_backend_name() == current.get_backend_name()
        and (saved.host or None) == (current.host or None)
        and saved.port == current.port
        and (saved.database or None) == (current.database or None)
    )


@router.get("/database", response_model=DatabaseStatus)
def database_status() -> DatabaseStatus:
    info = crypto_store.load_appinfo()
    if not info:
        return DatabaseStatus(configured=False, connected=False)
    return DatabaseStatus(
        configured=True,
        connected=_active_matches(info) and _can_connect(),
        dialect=info.get("dialect"),
        server=info.get("server"),
        port=info.get("port"),
        database=info.get("database"),
        username=info.get("username"),
        password_set=bool(info.get("password")),
    )


@router.post("/database/databases", response_model=DatabaseListResult)
def database_list(payload: DatabaseConfigRequest) -> DatabaseListResult:
    """Connect to the server and list its databases (for the picker)."""
    cfg = _config_from_request(payload)
    try:
        names = external_db.list_databases(cfg)
        return DatabaseListResult(ok=True, databases=names)
    except Exception as exc:
        return DatabaseListResult(ok=False, detail=_friendly_db_error(exc))


@router.post("/database/test", response_model=TestResult)
def database_test(payload: DatabaseConfigRequest) -> TestResult:
    cfg = _config_from_request(payload)
    try:
        external_db.verify(cfg)
        return TestResult(
            ok=True, detail=f"Connected to {cfg.dialect} database '{cfg.database}'."
        )
    except Exception as exc:
        return TestResult(ok=False, detail=_friendly_db_error(exc))


@router.put("/database", response_model=DatabaseStatus)
def database_configure(payload: DatabaseConfigRequest) -> DatabaseStatus:
    cfg = _config_from_request(payload)
    try:
        external_db.verify(cfg)
        db.configure_database(build_url(cfg))  # switch the whole app over
        db.init_db()  # create all tables in the new database
    except Exception as exc:
        # Fall back to the previous/default engine so the app stays usable.
        db.configure_database(settings.database_url)
        raise HTTPException(
            status_code=400, detail=_friendly_db_error(exc)
        ) from exc

    crypto_store.save_appinfo(asdict(cfg))
    settings_store.load_persisted()  # pick up settings already in this DB
    settings_store.save()  # ensure current settings are stored here too
    logger.info(
        "database configured", extra={"dialect": cfg.dialect, "database": cfg.database}
    )
    return database_status()


@router.delete("/database", response_model=DatabaseStatus)
def database_forget() -> DatabaseStatus:
    crypto_store.clear_appinfo()
    db.configure_database(settings.database_url)
    db.init_db()
    return DatabaseStatus(configured=False, connected=False)


@router.get("/db-settings", response_model=list[DbSettingRow])
def list_db_settings() -> list[DbSettingRow]:
    with SessionLocal() as session:
        rows = session.scalars(select(AppSetting)).all()
    return [DbSettingRow(key=r.skey, value=r.svalue) for r in rows]


@router.put("/db-settings/{key}", response_model=DbSettingRow)
def upsert_db_setting(key: str, payload: DbSettingUpsert) -> DbSettingRow:
    with SessionLocal() as session:
        existing = session.get(AppSetting, key)
        if existing:
            existing.svalue = payload.value
        else:
            session.add(AppSetting(skey=key, svalue=payload.value))
        session.commit()
    return DbSettingRow(key=key, value=payload.value)


@router.delete("/db-settings/{key}")
def delete_db_setting(key: str) -> dict[str, bool]:
    with SessionLocal() as session:
        existing = session.get(AppSetting, key)
        if existing:
            session.delete(existing)
            session.commit()
        return {"deleted": existing is not None}

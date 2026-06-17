"""SQLAlchemy engine, session, and ORM models (PLAN.md §7).

The database backend is fully configurable — set DATABASE_URL (or configure it
from the UI, which persists to appinfo.log) to SQL Server, PostgreSQL, or
SQLite. SQL Server is the primary target, so every string column has an explicit
length (NVARCHAR(n)) — unbounded NVARCHAR(MAX) columns can't be indexed on MSSQL.

The engine is rebindable at runtime via `configure_database()` so the operator
can point the whole app at their database without editing code or restarting.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator

from sqlalchemy import ForeignKey, String, Text, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    sessionmaker,
)

from core.config import settings


class Base(DeclarativeBase):
    pass


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _apply_sqlite_pragmas(dbapi_conn: object, _record: object) -> None:
    """WAL + busy_timeout so concurrent readers/writers don't hit 'database is
    locked' under load (SQLite only)."""
    cursor = dbapi_conn.cursor()  # type: ignore[attr-defined]
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


# Rebindable engine/session: SessionLocal stays the same object across
# reconfigurations, so get_db() and `with SessionLocal()` always use the
# current engine.
SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False)
engine: Engine


def configure_database(url: str) -> Engine:
    """(Re)point the app at `url`, disposing any previous engine.

    Server databases get a connection pool sized for concurrent requests with
    pre-ping (drops dead connections) and recycle (avoids stale ones). SQLite
    gets WAL mode for better read/write concurrency.
    """
    global engine
    is_sqlite = url.startswith("sqlite")
    if is_sqlite:
        new_engine = create_engine(url, connect_args={"check_same_thread": False})
        event.listen(new_engine, "connect", _apply_sqlite_pragmas)
    else:
        new_engine = create_engine(
            url,
            pool_size=10,
            max_overflow=20,
            pool_timeout=30,
            pool_recycle=1800,
            pool_pre_ping=True,
        )
    SessionLocal.configure(bind=new_engine)
    old = globals().get("engine")
    engine = new_engine
    if isinstance(old, Engine):
        old.dispose()
    return new_engine


configure_database(settings.database_url)


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    raw_input: Mapped[str] = mapped_column(String(128))
    e164: Mapped[str | None] = mapped_column(String(32), index=True)
    region: Mapped[str | None] = mapped_column(String(8))
    line_type: Mapped[str | None] = mapped_column(String(16))
    carrier: Mapped[str | None] = mapped_column(String(128))
    disposition: Mapped[str] = mapped_column(String(32), index=True)
    is_valid: Mapped[bool] = mapped_column(default=False)
    source_file: Mapped[str | None] = mapped_column(String(255))
    batch_id: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(default=_utcnow)


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id"))
    e164: Mapped[str | None] = mapped_column(String(32), index=True)
    mode: Mapped[str | None] = mapped_column(String(16))
    twilio_sid: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str | None] = mapped_column(String(32))
    answered_by: Mapped[str | None] = mapped_column(String(32))
    on_human_action: Mapped[str | None] = mapped_column(String(16))
    system_prompt: Mapped[str | None] = mapped_column(Text)
    opening_line: Mapped[str | None] = mapped_column(Text)
    recording_consent: Mapped[bool] = mapped_column(default=False)
    consent_ref: Mapped[str | None] = mapped_column(String(128))
    started_at: Mapped[dt.datetime | None]
    ended_at: Mapped[dt.datetime | None]
    outcome: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)


class TranscriptTurn(Base):
    __tablename__ = "transcript_turns"

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id"), index=True)
    speaker: Mapped[str] = mapped_column(String(16))  # 'ai' | 'human' | 'system'
    text: Mapped[str] = mapped_column(Text)
    ts: Mapped[dt.datetime] = mapped_column(default=_utcnow)
    is_final: Mapped[bool] = mapped_column(default=True)


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    e164: Mapped[str] = mapped_column(String(32), index=True)
    basis: Mapped[str] = mapped_column(String(32))  # 'prior_express' | ...
    source: Mapped[str | None] = mapped_column(String(128))
    captured_at: Mapped[dt.datetime] = mapped_column(default=_utcnow)
    expires_at: Mapped[dt.datetime | None]
    evidence_uri: Mapped[str | None] = mapped_column(String(255))


class DNCEntry(Base):
    __tablename__ = "dnc_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    e164: Mapped[str] = mapped_column(String(32), index=True)
    reason: Mapped[str | None] = mapped_column(String(255))
    added_at: Mapped[dt.datetime] = mapped_column(default=_utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str | None] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(64))
    target_e164: Mapped[str | None] = mapped_column(String(32), index=True)
    call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id"))
    meta_json: Mapped[str | None] = mapped_column(Text)
    ts: Mapped[dt.datetime] = mapped_column(default=_utcnow)


class AppSetting(Base):
    """Key/value store for runtime settings — lives in the database (no files)."""

    __tablename__ = "app_settings"

    skey: Mapped[str] = mapped_column(String(128), primary_key=True)
    svalue: Mapped[str | None] = mapped_column(Text)


def init_db() -> None:
    """Create all tables on the current engine. Idempotent."""
    Base.metadata.create_all(bind=engine)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session that is always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

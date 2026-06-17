"""Connection-string building + verification for the configurable database.

SQL Server is the primary target; PostgreSQL and SQLite are also supported. The
app's single SQLAlchemy engine (api.db) is pointed at whichever the operator
configures, so all data — contacts, calls, transcripts, consent, DNC, audit,
and settings — lives in that database.

MSSQL needs the "ODBC Driver 18 for SQL Server" + `pyodbc`; PostgreSQL uses
`psycopg`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from urllib.parse import quote_plus

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

SUPPORTED_DIALECTS = ("mssql", "postgresql", "sqlite")
_DEFAULT_MSSQL_DRIVER = "ODBC Driver 18 for SQL Server"

# The maintenance/system database to connect to when *listing* databases on a
# server (before the user has chosen one).
_SYSTEM_DB = {"mssql": "master", "postgresql": "postgres"}

# Dialect-specific query to list selectable (non-system) databases.
_LIST_SQL = {
    "mssql": (
        "SELECT name FROM sys.databases "
        "WHERE name NOT IN ('master', 'tempdb', 'model', 'msdb') "
        "ORDER BY name"
    ),
    "postgresql": (
        "SELECT datname FROM pg_database "
        "WHERE datistemplate = false ORDER BY datname"
    ),
}


@dataclass
class DbConfig:
    dialect: str = "mssql"
    server: str = ""
    port: int | None = None
    database: str = ""
    username: str = ""
    password: str = ""
    driver: str = _DEFAULT_MSSQL_DRIVER
    encrypt: bool = True


# Best-to-worst SQL Server ODBC drivers we'll use if installed.
_MSSQL_DRIVER_PREFERENCE = (
    "ODBC Driver 18 for SQL Server",
    "ODBC Driver 17 for SQL Server",
    "ODBC Driver 13 for SQL Server",
    "SQL Server Native Client 11.0",
    "SQL Server",
)


def installed_odbc_drivers() -> list[str]:
    """ODBC drivers registered on this machine (empty if pyodbc unavailable)."""
    try:
        import pyodbc

        return list(pyodbc.drivers())
    except Exception:
        return []


def resolve_mssql_driver(preferred: str | None = None) -> str:
    """Pick an installed SQL Server ODBC driver (so we don't hardcode v18)."""
    installed = installed_odbc_drivers()
    if preferred and preferred in installed:
        return preferred
    for candidate in _MSSQL_DRIVER_PREFERENCE:
        if candidate in installed:
            return candidate
    return preferred or _DEFAULT_MSSQL_DRIVER


def _mssql_url(cfg: DbConfig) -> str:
    """MSSQL via the robust odbc_connect form (handles named instances, spaces,
    backslashes, Windows auth)."""
    # SQL Server uses SERVER=host,port (comma) or SERVER=host\instance.
    server = f"{cfg.server},{cfg.port}" if cfg.port else cfg.server
    parts = [
        f"DRIVER={{{cfg.driver or _DEFAULT_MSSQL_DRIVER}}}",
        f"SERVER={server}",
        f"DATABASE={cfg.database}",
    ]
    if cfg.username:
        parts += [f"UID={cfg.username}", f"PWD={cfg.password}"]
    else:
        parts.append("Trusted_Connection=yes")  # Windows authentication
    parts += ["TrustServerCertificate=yes", f"Encrypt={'yes' if cfg.encrypt else 'no'}"]
    conn = ";".join(parts) + ";"
    return "mssql+pyodbc:///?odbc_connect=" + quote_plus(conn)


def build_url(cfg: DbConfig) -> str:
    """Build a SQLAlchemy URL from connection fields."""
    if cfg.dialect == "sqlite":
        return f"sqlite:///{cfg.database}"
    if cfg.dialect == "postgresql":
        user = quote_plus(cfg.username or "")
        pwd = quote_plus(cfg.password or "")
        auth = f"{user}:{pwd}@" if user else ""
        hostport = f"{cfg.server}:{cfg.port}" if cfg.port else cfg.server
        return f"postgresql+psycopg://{auth}{hostport}/{cfg.database}"
    if cfg.dialect == "mssql":
        return _mssql_url(cfg)
    raise ValueError(f"Unsupported dialect {cfg.dialect!r}")


def make_engine(cfg: DbConfig) -> Engine:
    return create_engine(build_url(cfg), pool_pre_ping=True, future=True)


def verify(cfg: DbConfig) -> None:
    """Connect and run SELECT 1. Raises on failure."""
    engine = make_engine(cfg)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    finally:
        engine.dispose()


def list_databases(cfg: DbConfig) -> list[str]:
    """Connect to the server (no specific database) and list its databases.

    For SQLite there's no server, so this just echoes the file path.
    """
    if cfg.dialect == "sqlite":
        return [cfg.database] if cfg.database else []
    if cfg.dialect not in _LIST_SQL:
        raise ValueError(f"Cannot list databases for dialect {cfg.dialect!r}")
    # Connect to the maintenance DB so we don't need a chosen database yet.
    server_cfg = replace(cfg, database=_SYSTEM_DB[cfg.dialect])
    engine = make_engine(server_cfg)
    try:
        with engine.connect() as conn:
            rows = conn.execute(text(_LIST_SQL[cfg.dialect])).all()
        return [row[0] for row in rows]
    finally:
        engine.dispose()

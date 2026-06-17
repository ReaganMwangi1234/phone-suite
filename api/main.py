"""FastAPI application entry point.

Exposes the validation endpoints (PLAN.md P3) plus a healthcheck. Database
tables are created on startup. Twilio/LLM keys are read server-side only
(core.config) and never returned to the client.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import crypto_store, db
from api.external_db import DbConfig, build_url
from api.routes_calls import router as calls_router
from api.routes_compliance import router as compliance_router
from api.routes_database import router as database_router
from api.routes_settings import router as settings_router
from api.routes_twilio import router as twilio_router
from api.routes_validate import router as validate_router
from api.settings_store import load_persisted
from core.config import settings
from core.logging_config import configure_logging


def _restore_database() -> None:
    """Point the app at the saved database (appinfo.log), if reachable.

    Always leaves the app on a *working* engine: if the saved database can't be
    reached at boot, fall back to the default DATABASE_URL so the app still
    starts (the Database page will show it as disconnected).
    """
    from sqlalchemy import text

    log = logging.getLogger("phone_suite.api")
    info = crypto_store.load_appinfo()
    if not info:
        return
    try:
        db.configure_database(build_url(DbConfig(**info)))
        with db.engine.connect() as conn:  # actually verify it's reachable
            conn.execute(text("SELECT 1"))
        log.info("database restored from appinfo.log")
    except Exception:
        db.configure_database(settings.database_url)
        log.warning("saved database unreachable at boot; using default DATABASE_URL")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging(settings.log_level)
    _restore_database()
    try:
        db.init_db()
    except Exception:
        # Last-resort fallback so the service always boots.
        db.configure_database(settings.database_url)
        db.init_db()
    load_persisted()  # settings live in the database (app_settings table)
    logging.getLogger("phone_suite.api").info("api started")
    yield


app = FastAPI(title="phone-suite API", version="0.1.0", lifespan=lifespan)

# Configurable CORS (default "*" for local dev; restrict via ALLOWED_ORIGINS).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(validate_router)
app.include_router(calls_router)
app.include_router(twilio_router)
app.include_router(compliance_router)
app.include_router(settings_router)
app.include_router(database_router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe used by docker-compose and the acceptance check."""
    return {"status": "ok"}

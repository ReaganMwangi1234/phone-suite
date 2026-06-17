"""Runtime settings — stored in the database (the app_settings table).

A non-developer enters Twilio/Anthropic keys and config in the web app; they're
applied to the in-memory `settings` object immediately (cached Twilio/LLM
clients are reset) and persisted to the configured database. Nothing is written
to disk except the DB connection itself (appinfo.log).

Secrets are stored in the database in plaintext (same trust level as a
connection string); protect the database accordingly.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from api.db import AppSetting, SessionLocal
from core import llm, lookup, twilio_client
from core.config import settings

logger = logging.getLogger("phone_suite.settings")

# Write-only secrets: never returned to the browser; blank on update = unchanged.
SECRET_FIELDS: tuple[str, ...] = (
    "twilio_account_sid",
    "twilio_api_key",
    "twilio_api_secret",
    "twilio_auth_token",
    "anthropic_api_key",
)

# Plain, freely-editable config.
PLAIN_FIELDS: tuple[str, ...] = (
    "twilio_caller_id",
    "twilio_lookup_tier2_enabled",
    "public_base_url",
    "anthropic_model",
    "disclosure_identity",
    "default_system_prompt",
    "default_opening_line",
    "allowed_calling_hours_local",
    "require_consent",
    "dial_allowlist",
    "max_concurrent_calls",
)

EDITABLE: tuple[str, ...] = SECRET_FIELDS + PLAIN_FIELDS

_CLIENT_FIELDS = {
    "twilio_account_sid",
    "twilio_api_key",
    "twilio_api_secret",
    "twilio_auth_token",
    "anthropic_api_key",
    "anthropic_model",
}


def _coerce(key: str, value: Any) -> Any:
    """Coerce a stored/string value back to the field's native type."""
    current = getattr(settings, key)
    if isinstance(current, bool):
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    if isinstance(current, int) and not isinstance(current, bool):
        try:
            return int(value)
        except (TypeError, ValueError):
            return current
    return "" if value is None else str(value)


def apply_overrides(data: dict[str, Any], *, persist: bool = True) -> None:
    """Apply a dict of setting overrides to the live settings object."""
    touched_clients = False
    for key, value in data.items():
        if key not in EDITABLE:
            continue
        if key in SECRET_FIELDS and not value:
            continue  # don't overwrite a stored secret with a blank
        setattr(settings, key, _coerce(key, value))
        if key in _CLIENT_FIELDS:
            touched_clients = True
    if touched_clients:
        twilio_client.reset_client()
        llm.reset_client()
        lookup.clear_cache()
    if persist:
        save()


def save() -> None:
    """Persist all editable fields to the database app_settings table."""
    try:
        with SessionLocal() as db:
            for key in EDITABLE:
                value = str(getattr(settings, key))
                existing = db.get(AppSetting, key)
                if existing:
                    existing.svalue = value
                else:
                    db.add(AppSetting(skey=key, svalue=value))
            db.commit()
    except Exception:
        logger.warning("could not persist settings to the database")


def load_persisted() -> None:
    """Load settings from the database app_settings table (if any)."""
    try:
        with SessionLocal() as db:
            rows = db.scalars(select(AppSetting)).all()
    except Exception:
        logger.warning("could not load settings from the database")
        return
    if rows:
        apply_overrides({row.skey: row.svalue for row in rows}, persist=False)


def current_public() -> dict[str, Any]:
    """Plain field values + a `<secret>_set` boolean for each secret."""
    out: dict[str, Any] = {key: getattr(settings, key) for key in PLAIN_FIELDS}
    for secret in SECRET_FIELDS:
        out[f"{secret}_set"] = bool(getattr(settings, secret))
    return out

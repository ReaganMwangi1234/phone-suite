"""SQLAlchemy-backed ComplianceStore (the API's implementation of the
core.compliance.ComplianceStore protocol)."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db import AuditLog, ConsentRecord, DNCEntry


def _naive_utc_now() -> dt.datetime:
    # SQLite stores naive datetimes; compare consistently in naive UTC.
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def _naive(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


class SqlComplianceStore:
    """Consent / DNC / audit access backed by the SQLAlchemy session."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def has_valid_consent(self, e164: str) -> bool:
        now = _naive_utc_now()
        records = self.db.scalars(
            select(ConsentRecord).where(ConsentRecord.e164 == e164)
        )
        for record in records:
            if record.expires_at is None or _naive(record.expires_at) > now:
                return True
        return False

    def is_dnc(self, e164: str) -> bool:
        return (
            self.db.scalar(select(DNCEntry).where(DNCEntry.e164 == e164)) is not None
        )

    def add_dnc(self, e164: str, reason: str) -> None:
        if not self.is_dnc(e164):
            self.db.add(DNCEntry(e164=e164, reason=reason))
            self.db.commit()

    def add_consent(
        self,
        e164: str,
        basis: str,
        source: str | None = None,
        expires_at: dt.datetime | None = None,
    ) -> ConsentRecord:
        record = ConsentRecord(
            e164=e164,
            basis=basis,
            source=source,
            expires_at=_naive(expires_at) if expires_at else None,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def audit(
        self,
        action: str,
        *,
        target_e164: str | None = None,
        call_id: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        self.db.add(
            AuditLog(
                action=action,
                target_e164=target_e164,
                call_id=call_id,
                meta_json=json.dumps(meta) if meta is not None else None,
            )
        )
        self.db.commit()

"""Compliance-data endpoints: manage consent, view the DNC list and audit log.

These make the compliance spine usable end to end — you can grant consent for a
number (so the dial gate passes) and inspect the DNC list / audit trail, instead
of editing the database by hand.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.compliance_store import SqlComplianceStore
from api.db import AuditLog, ConsentRecord, DNCEntry, get_db
from api.schemas import (
    AuditEntrySchema,
    ConsentRecordSchema,
    ConsentRequest,
    ConsentStatus,
    DncEntrySchema,
)

router = APIRouter()
logger = logging.getLogger("phone_suite.compliance")


def _consent_schema(record: ConsentRecord) -> ConsentRecordSchema:
    return ConsentRecordSchema(
        id=record.id,
        e164=record.e164,
        basis=record.basis,
        source=record.source,
        captured_at=record.captured_at.isoformat(),
        expires_at=record.expires_at.isoformat() if record.expires_at else None,
    )


@router.post("/consent", response_model=ConsentRecordSchema)
def record_consent(
    payload: ConsentRequest, db: Session = Depends(get_db)
) -> ConsentRecordSchema:
    store = SqlComplianceStore(db)
    record = store.add_consent(
        payload.number, payload.basis, payload.source, payload.expires_at
    )
    store.audit(
        "consent_recorded",
        target_e164=payload.number,
        meta={"basis": payload.basis, "source": payload.source},
    )
    logger.info(
        "consent recorded", extra={"e164": payload.number, "basis": payload.basis}
    )
    return _consent_schema(record)


@router.get("/consent/{e164}", response_model=ConsentStatus)
def consent_status(e164: str, db: Session = Depends(get_db)) -> ConsentStatus:
    store = SqlComplianceStore(db)
    records = db.scalars(
        select(ConsentRecord).where(ConsentRecord.e164 == e164).order_by(ConsentRecord.id)
    )
    return ConsentStatus(
        e164=e164,
        has_valid_consent=store.has_valid_consent(e164),
        records=[_consent_schema(r) for r in records],
    )


@router.get("/dnc", response_model=list[DncEntrySchema])
def list_dnc(limit: int = 100, db: Session = Depends(get_db)) -> list[DncEntrySchema]:
    limit = max(1, min(limit, 500))
    rows = db.scalars(select(DNCEntry).order_by(DNCEntry.id.desc()).limit(limit))
    return [
        DncEntrySchema(
            id=r.id, e164=r.e164, reason=r.reason, added_at=r.added_at.isoformat()
        )
        for r in rows
    ]


@router.get("/audit", response_model=list[AuditEntrySchema])
def list_audit(
    limit: int = 100, target: str | None = None, db: Session = Depends(get_db)
) -> list[AuditEntrySchema]:
    limit = max(1, min(limit, 500))
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if target:
        stmt = stmt.where(AuditLog.target_e164 == target)
    rows = db.scalars(stmt)
    return [
        AuditEntrySchema(
            id=r.id,
            action=r.action,
            target_e164=r.target_e164,
            call_id=r.call_id,
            meta_json=r.meta_json,
            ts=r.ts.isoformat(),
        )
        for r in rows
    ]

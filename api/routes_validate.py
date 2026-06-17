"""Validation endpoints: /validate, /validate/batch, /export/{batch_id}.

Tier 0 runs offline. Tiers 1-2 call core.lookup; if Twilio isn't configured (or
Tier 2 is disabled) the request fails with a clear 503 rather than silently
downgrading. Every validated number is persisted as a Contact.
"""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db import Contact, get_db
from api.schemas import BatchResponse, ResultSchema, ValidateRequest
from core.export import write_results_to_buffer
from core.ingest import read_numbers_from_bytes
from core.lookup import LookupError, LookupNotConfigured, enrich
from core.models import Disposition, LineType, Result
from core.validation import classify

router = APIRouter()

_XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

# Cap per-request batch size so one upload can't tie up a worker indefinitely.
MAX_BATCH_NUMBERS = 5000


def _validate_number(number: str, tier: int) -> Result:
    """Classify offline, then enrich via Twilio for tier 1-2 (may raise)."""
    result = classify(number)
    if tier > 0:
        result = enrich(result, tier)
    return result


def _to_schema(result: Result) -> ResultSchema:
    return ResultSchema(
        raw=result.raw,
        e164=result.e164,
        is_valid=result.is_valid,
        region=result.region,
        line_type=result.line_type.value,
        carrier=result.carrier,
        disposition=result.disposition.value,
    )


def _persist(
    db: Session, result: Result, batch_id: str | None, source_file: str | None
) -> Contact:
    contact = Contact(
        raw_input=result.raw,
        e164=result.e164,
        region=result.region,
        line_type=result.line_type.value,
        carrier=result.carrier,
        disposition=result.disposition.value,
        is_valid=result.is_valid,
        source_file=source_file,
        batch_id=batch_id,
    )
    db.add(contact)
    return contact


def _contact_to_result(contact: Contact) -> Result:
    return Result(
        raw=contact.raw_input,
        e164=contact.e164,
        is_valid=contact.is_valid,
        region=contact.region,
        line_type=LineType(contact.line_type) if contact.line_type else LineType.UNKNOWN,
        carrier=contact.carrier,
        disposition=Disposition(contact.disposition),
    )


@router.post("/validate", response_model=ResultSchema)
def validate(payload: ValidateRequest, db: Session = Depends(get_db)) -> ResultSchema:
    try:
        result = _validate_number(payload.number, payload.tier)
    except LookupNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    _persist(db, result, batch_id=None, source_file=None)
    db.commit()
    return _to_schema(result)


@router.post("/validate/batch", response_model=BatchResponse)
def validate_batch(
    file: UploadFile = File(...),
    tier: int = Form(0, ge=0, le=2),
    batch_id: str | None = Form(None),
    db: Session = Depends(get_db),
) -> BatchResponse:
    data = file.file.read()
    try:
        numbers = read_numbers_from_bytes(data, file.filename or "upload")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not numbers:
        raise HTTPException(status_code=400, detail="No numbers found in the file.")

    if len(numbers) > MAX_BATCH_NUMBERS:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Too many numbers in one request ({len(numbers)}); the limit is "
                f"{MAX_BATCH_NUMBERS}. The web app uploads in smaller chunks — use it, "
                "or split the file."
            ),
        )

    # Clients (e.g. the web app uploading in chunks of 50) may pass a shared
    # batch_id so the whole upload exports as one file.
    batch_id = batch_id or uuid4().hex
    results: list[Result] = []
    # TODO(scale): this validates the whole upload inline. For large files, push
    # each chunk onto a Redis/RQ (or Celery) queue and have workers validate +
    # persist asynchronously, returning the batch_id immediately for polling.
    try:
        for raw in numbers:
            result = _validate_number(raw, tier)
            results.append(result)
            _persist(db, result, batch_id=batch_id, source_file=file.filename)
    except LookupNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    db.commit()
    return BatchResponse(
        batch_id=batch_id,
        count=len(results),
        results=[_to_schema(r) for r in results],
    )


@router.get("/export/{batch_id}")
def export_batch(batch_id: str, db: Session = Depends(get_db)) -> StreamingResponse:
    contacts = list(
        db.scalars(
            select(Contact).where(Contact.batch_id == batch_id).order_by(Contact.id)
        )
    )
    if not contacts:
        raise HTTPException(status_code=404, detail=f"No batch {batch_id!r} found.")

    buffer = write_results_to_buffer(_contact_to_result(c) for c in contacts)
    headers = {"Content-Disposition": f'attachment; filename="batch_{batch_id}.xlsx"'}
    return StreamingResponse(buffer, media_type=_XLSX_MEDIA_TYPE, headers=headers)

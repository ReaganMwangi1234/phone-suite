"""Call control endpoints: POST /calls (start), GET /calls/{id}, POST /dnc.

Dialing runs through the compliance spine (core.compliance): consent, DNC, and
calling-window gates must all pass before a call is placed, and every check,
block, and opt-out is written to the AuditLog. A blocked or failed attempt is
still persisted as a Call row.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.compliance_store import SqlComplianceStore
from api.db import Call, TranscriptTurn, get_db
from api.schemas import (
    CallRequest,
    CallResponse,
    DncRequest,
    TranscriptTurnSchema,
)
from core.calling import CallingError, DialingNotAllowed, place_call
from core.compliance import CallBlocked, add_to_dnc
from core.config import settings
from core.twilio_client import TwilioNotConfigured

router = APIRouter()
logger = logging.getLogger("phone_suite.calls")

# Call states that count against the concurrency cap.
_ACTIVE_STATES = ("queued", "dialing", "in_progress")


def _to_response(call: Call) -> CallResponse:
    return CallResponse(
        id=call.id,
        status=call.status or "queued",
        e164=call.e164,
        mode=call.mode,
        on_human_action=call.on_human_action,
        twilio_sid=call.twilio_sid,
        answered_by=call.answered_by,
        outcome=call.outcome,
        error=call.error,
    )


@router.post("/calls", response_model=CallResponse)
def start_call(payload: CallRequest, db: Session = Depends(get_db)) -> CallResponse:
    # Concurrency cap (env MAX_CONCURRENT_CALLS).
    active = (
        db.query(Call).filter(Call.status.in_(_ACTIVE_STATES)).count()
    )
    if active >= settings.max_concurrent_calls:
        logger.warning(
            "call rejected: concurrency cap",
            extra={"active": active, "cap": settings.max_concurrent_calls},
        )
        raise HTTPException(
            status_code=429,
            detail=f"Too many concurrent calls ({active}/{settings.max_concurrent_calls}).",
        )

    call = Call(
        e164=payload.number,
        mode=payload.mode.value,
        on_human_action=payload.on_human_action.value,
        system_prompt=payload.system_prompt,
        opening_line=payload.opening_line,
        status="queued",
    )
    db.add(call)
    db.commit()
    db.refresh(call)

    store = SqlComplianceStore(db)
    try:
        sid = place_call(
            payload.number,
            payload.mode,
            payload.on_human_action,
            call_id=call.id,
            store=store,
        )
    except (CallBlocked, DialingNotAllowed) as exc:
        reason = exc.reason if isinstance(exc, CallBlocked) else str(exc)
        call.status = "failed"
        call.outcome = "failed"
        call.error = reason
        db.commit()
        logger.info("call blocked", extra={"call_id": call.id, "reason": reason})
        raise HTTPException(status_code=403, detail=reason) from exc
    except TwilioNotConfigured as exc:
        call.status = "failed"
        call.error = str(exc)
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except CallingError as exc:
        call.status = "failed"
        call.outcome = "failed"
        call.error = str(exc)
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    call.twilio_sid = sid
    call.status = "dialing"
    db.commit()
    db.refresh(call)
    logger.info(
        "call placed",
        extra={"call_id": call.id, "mode": call.mode, "twilio_sid": sid},
    )
    return _to_response(call)


@router.get("/calls", response_model=list[CallResponse])
def list_calls(
    limit: int = 50, db: Session = Depends(get_db)
) -> list[CallResponse]:
    """Most-recent calls first, for the call-history view."""
    limit = max(1, min(limit, 200))
    calls = db.scalars(select(Call).order_by(Call.id.desc()).limit(limit))
    return [_to_response(c) for c in calls]


@router.get("/calls/{call_id}", response_model=CallResponse)
def get_call(call_id: int, db: Session = Depends(get_db)) -> CallResponse:
    call = db.get(Call, call_id)
    if call is None:
        raise HTTPException(status_code=404, detail=f"No call {call_id}.")
    return _to_response(call)


@router.get("/calls/{call_id}/transcript", response_model=list[TranscriptTurnSchema])
def get_transcript(
    call_id: int, db: Session = Depends(get_db)
) -> list[TranscriptTurnSchema]:
    turns = db.scalars(
        select(TranscriptTurn)
        .where(TranscriptTurn.call_id == call_id)
        .order_by(TranscriptTurn.id)
    )
    return [
        TranscriptTurnSchema(speaker=t.speaker, text=t.text, ts=t.ts.isoformat())
        for t in turns
    ]


@router.post("/dnc")
def add_dnc(payload: DncRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    """Add a number to the do-not-call list (opt-out)."""
    add_to_dnc(payload.number, SqlComplianceStore(db), reason=payload.reason or "opt_out")
    return {"status": "ok", "number": payload.number}

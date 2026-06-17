"""Twilio voice webhooks + live-status WebSocket (PLAN.md §6.1, P5).

- POST /twilio/voice   -> TwiML executed when the call is answered.
- POST /twilio/status  -> lifecycle + AMD callbacks; drives the Mode 1 branch.
- WS  /ws/calls/{id}   -> pushes live call status to the frontend.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from api.compliance_store import SqlComplianceStore
from api.db import Call, SessionLocal, TranscriptTurn, get_db
from core.calling import decide_mode1, map_twilio_status, voice_twiml
from core.compliance import add_to_dnc, disclosure_line, is_opt_out
from core.config import settings
from core.llm import LLMError, next_reply
from core.models import CallMode, CallOutcome, CallStatus, OnHumanAction
from core.twilio_client import get_client

router = APIRouter()
logger = logging.getLogger("phone_suite.twilio")


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _relay_url(call_id: int) -> str:
    """wss:// URL for ConversationRelay, derived from PUBLIC_BASE_URL."""
    base = settings.public_base_url.rstrip("/")
    ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
    return f"{ws_base}/twilio/relay?call_id={call_id}"


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def call_snapshot(call: Call) -> dict[str, Any]:
    return {
        "type": "status",
        "id": call.id,
        "status": call.status,
        "answered_by": call.answered_by,
        "outcome": call.outcome,
        "mode": call.mode,
        "on_human_action": call.on_human_action,
        "error": call.error,
    }


class ConnectionManager:
    """Tracks WebSocket subscribers per call id and broadcasts snapshots."""

    def __init__(self) -> None:
        self._conns: dict[int, set[WebSocket]] = {}

    async def connect(self, call_id: int, ws: WebSocket) -> None:
        await ws.accept()
        self._conns.setdefault(call_id, set()).add(ws)

    def disconnect(self, call_id: int, ws: WebSocket) -> None:
        self._conns.get(call_id, set()).discard(ws)

    async def broadcast(self, call_id: int, message: dict[str, Any]) -> None:
        for ws in list(self._conns.get(call_id, set())):
            try:
                await ws.send_json(message)
            except Exception:
                self.disconnect(call_id, ws)


manager = ConnectionManager()


def _try_hangup(sid: str) -> None:
    """Best-effort live hang-up; never break the webhook response."""
    try:
        get_client().calls(sid).update(status="completed")
    except Exception:
        pass


@router.post("/twilio/voice")
async def twilio_voice(call_id: int, db: Session = Depends(get_db)) -> Response:
    call = db.get(Call, call_id)
    mode = CallMode(call.mode) if call and call.mode else CallMode.SCREEN
    relay_url = _relay_url(call_id) if mode is CallMode.CONVERSE else None
    return Response(
        content=voice_twiml(mode, relay_url=relay_url), media_type="application/xml"
    )


@router.post("/twilio/status")
async def twilio_status(
    request: Request, call_id: int, db: Session = Depends(get_db)
) -> Response:
    form = await request.form()
    call = db.get(Call, call_id)
    if call is None:
        return Response(status_code=204)

    raw_status = _str(form.get("CallStatus"))
    new_status = map_twilio_status(raw_status)
    if new_status is not None:
        call.status = new_status.value
        if new_status is CallStatus.IN_PROGRESS and call.started_at is None:
            call.started_at = _utcnow()
        if new_status in (CallStatus.COMPLETED, CallStatus.FAILED):
            call.ended_at = _utcnow()
        if new_status is CallStatus.FAILED and not call.outcome:
            call.outcome = (
                CallOutcome.NO_ANSWER
                if raw_status == "no-answer"
                else CallOutcome.FAILED
            ).value

    # AMD result -> Mode 1 branch (PLAN.md §6.1).
    answered_by = _str(form.get("AnsweredBy"))
    if answered_by:
        call.answered_by = answered_by
        if call.mode == CallMode.SCREEN.value:
            on_human = (
                OnHumanAction(call.on_human_action)
                if call.on_human_action
                else OnHumanAction.HANGUP
            )
            outcome, should_hang_up = decide_mode1(answered_by, on_human)
            if outcome is not None:
                call.outcome = outcome.value
            if should_hang_up and call.twilio_sid:
                _try_hangup(call.twilio_sid)

    db.commit()
    db.refresh(call)
    await manager.broadcast(call_id, call_snapshot(call))
    return Response(status_code=204)


@router.websocket("/ws/calls/{call_id}")
async def ws_calls(websocket: WebSocket, call_id: int) -> None:
    await manager.connect(call_id, websocket)
    try:
        with SessionLocal() as db:
            call = db.get(Call, call_id)
            if call is not None:
                await websocket.send_json(call_snapshot(call))
        while True:
            # We don't expect client messages; this keeps the socket open.
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(call_id, websocket)


def _persist_turn_sync(
    call_id: int, speaker: str, text: str, ts: dt.datetime
) -> None:
    with SessionLocal() as db:
        db.add(TranscriptTurn(call_id=call_id, speaker=speaker, text=text, ts=ts))
        db.commit()


async def _record_turn(
    call_id: int, speaker: str, text: str, *, persist: bool
) -> None:
    """Push a transcript turn to the frontend; persist only with recording consent.

    PLAN.md §8.4: transcribing is recording. We only create TranscriptTurn rows
    when recording_consent is set; the live operator view streams regardless.
    DB writes run in a worker thread so the event loop stays free for other calls.
    """
    ts = _utcnow()
    if persist:
        await asyncio.to_thread(_persist_turn_sync, call_id, speaker, text, ts)
    await manager.broadcast(
        call_id,
        {
            "type": "transcript",
            "call_id": call_id,
            "speaker": speaker,
            "text": text,
            "ts": ts.isoformat(),
        },
    )


async def _send_relay_text(websocket: WebSocket, text: str) -> None:
    """Send an AI utterance to ConversationRelay to be spoken."""
    await websocket.send_json({"type": "text", "token": text, "last": True})


def _load_call_config(call_id: int) -> tuple[str, str, bool, str | None]:
    """Return (system_prompt, opening_line, recording_consent, e164) for a call."""
    with SessionLocal() as db:
        call = db.get(Call, call_id)
        if call is None:
            return (
                settings.default_system_prompt,
                settings.default_opening_line,
                False,
                None,
            )
        return (
            call.system_prompt or settings.default_system_prompt,
            call.opening_line or settings.default_opening_line,
            bool(call.recording_consent),
            call.e164,
        )


def _handle_opt_out(e164: str) -> None:
    with SessionLocal() as db:
        add_to_dnc(e164, SqlComplianceStore(db))


@router.websocket("/twilio/relay")
async def twilio_relay(websocket: WebSocket, call_id: int) -> None:
    """ConversationRelay bridge for Mode 2 (PLAN.md §6.2).

    Receives the human's transcribed turns, drives Claude with the operator's
    system prompt, and streams the AI's reply back to be spoken. The first AI
    utterance is always the compliance disclosure prepended to the opening line.
    """
    await websocket.accept()
    operator_prompt, opening_line, recording_consent, e164 = await asyncio.to_thread(
        _load_call_config, call_id
    )
    # The model is told what it already said; the disclosure is operational.
    system_prompt = (
        f"{operator_prompt}\n\nYou have already opened the call by saying: "
        f'"{opening_line}". Continue the conversation naturally.'
    )
    history: list[dict[str, str]] = []

    try:
        while True:
            try:
                raw = await asyncio.wait_for(
                    websocket.receive_text(), timeout=settings.relay_ws_idle_timeout
                )
            except TimeoutError:
                logger.warning("relay idle timeout", extra={"call_id": call_id})
                return
            message = json.loads(raw)
            mtype = message.get("type")

            if mtype == "setup":
                # ConversationRelay reports the call's numbers; use for opt-out.
                e164 = e164 or message.get("to")
                # Enforced in code: disclosure first, then the operator's opener.
                disclosure = disclosure_line(
                    settings.disclosure_identity, recording=recording_consent
                )
                first = f"{disclosure} {opening_line}"
                await _send_relay_text(websocket, first)
                await _record_turn(call_id, "ai", first, persist=recording_consent)

            elif mtype == "prompt":
                # ConversationRelay may stream partials; act on the final only.
                if not message.get("last", True):
                    continue
                human_text = (message.get("voicePrompt") or "").strip()
                if not human_text:
                    continue
                await _record_turn(call_id, "human", human_text, persist=recording_consent)

                # In-call opt-out (PLAN.md §8.2): add to DNC and end the call.
                if is_opt_out(human_text):
                    if e164:
                        await asyncio.to_thread(_handle_opt_out, e164)
                    bye = "You've been removed from our calling list. Goodbye."
                    await _send_relay_text(websocket, bye)
                    await _record_turn(call_id, "ai", bye, persist=recording_consent)
                    return

                history.append({"role": "user", "content": human_text})
                try:
                    # Run the blocking SDK call off the event loop.
                    reply = await asyncio.to_thread(next_reply, system_prompt, history)
                except LLMError:
                    logger.exception("llm call failed", extra={"call_id": call_id})
                    reply = "Sorry, I'm having trouble responding right now."
                history.append({"role": "assistant", "content": reply})
                await _send_relay_text(websocket, reply)
                await _record_turn(call_id, "ai", reply, persist=recording_consent)

            # interrupt / dtmf / error: ignored for the POC.
    except WebSocketDisconnect:
        return

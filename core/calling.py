"""Outbound calling via Twilio Programmable Voice — Mode 1 (Screen).

This module holds the Twilio integration plus the *pure* logic (status mapping,
answered-by classification, the Mode 1 decision, TwiML generation). Persistence
lives in the API layer (api/db.py); core never imports api.

SAFETY (P5): until the compliance spine (P7) exists, `place_call` refuses to
dial any number that isn't in the configured allow-list (DIAL_ALLOWLIST).
"""

from __future__ import annotations

from typing import Any

from core.config import settings
from core.models import CallMode, CallOutcome, CallStatus, OnHumanAction
from core.retry import is_transient_twilio_error, with_retry
from core.twilio_client import get_client

# Twilio statusCallbackEvents we subscribe to.
_STATUS_EVENTS = ["initiated", "ringing", "answered", "completed"]

# Twilio call status -> our state machine.
_TWILIO_STATUS: dict[str, CallStatus] = {
    "queued": CallStatus.QUEUED,
    "initiated": CallStatus.DIALING,
    "ringing": CallStatus.DIALING,
    "in-progress": CallStatus.IN_PROGRESS,
    "completed": CallStatus.COMPLETED,
    "busy": CallStatus.FAILED,
    "failed": CallStatus.FAILED,
    "no-answer": CallStatus.FAILED,
    "canceled": CallStatus.FAILED,
}


class CallingError(Exception):
    """A Twilio Voice operation failed."""


class DialingNotAllowed(CallingError):
    """The number isn't cleared for dialing (allow-list / compliance gate)."""


def is_allowed(e164: str, allowlist: set[str] | None = None) -> bool:
    """True if `e164` may be dialed under the current safety gate."""
    allowed = allowlist if allowlist is not None else settings.allowlist()
    return e164 in allowed


def map_twilio_status(twilio_status: str | None) -> CallStatus | None:
    if not twilio_status:
        return None
    return _TWILIO_STATUS.get(twilio_status.lower())


def classify_answered_by(answered_by: str | None) -> str:
    """Collapse Twilio AnsweredBy values into human / machine / other."""
    if not answered_by:
        return "other"
    value = answered_by.lower()
    if value == "human":
        return "human"
    if value.startswith("machine"):
        return "machine"
    return "other"  # fax, unknown, ...


def decide_mode1(
    answered_by: str | None, on_human_action: OnHumanAction
) -> tuple[CallOutcome | None, bool]:
    """Return (outcome, should_hang_up) for a screen-mode AMD result.

    None outcome means "no decision yet" (e.g. unknown/fax — keep waiting).
    """
    kind = classify_answered_by(answered_by)
    if kind == "human":
        if on_human_action is OnHumanAction.HANGUP:
            return CallOutcome.HUMAN_CONFIRMED, True
        return CallOutcome.CONNECTED, False
    if kind == "machine":
        return CallOutcome.VOICEMAIL, True
    return None, False


def voice_twiml(mode: CallMode, *, relay_url: str | None = None) -> str:
    """TwiML returned to Twilio when the call is answered.

    Screen mode (Mode 1): hold the line briefly while async AMD runs; the status
    webhook makes the human/machine decision and hangs up via the REST API.
    Converse mode (Mode 2): hand the call to Twilio ConversationRelay, which does
    STT/TTS and bridges to our /twilio/relay WebSocket (PLAN.md §6.2).
    """
    from twilio.twiml.voice_response import Connect, VoiceResponse

    response = VoiceResponse()
    if mode is CallMode.CONVERSE:
        if not relay_url:
            raise CallingError("relay_url is required for converse-mode TwiML.")
        connect = Connect()
        connect.conversation_relay(url=relay_url)
        response.append(connect)
    else:
        # Keep the call up long enough for AMD to resolve, then hang up.
        response.pause(length=20)
        response.hangup()
    return str(response)


def build_call_kwargs(
    e164: str, mode: CallMode, call_id: int, base_url: str, caller_id: str
) -> dict[str, Any]:
    """Assemble kwargs for client.calls.create() for a screen-mode call."""
    base = base_url.rstrip("/")
    voice_url = f"{base}/twilio/voice?call_id={call_id}&mode={mode.value}"
    status_url = f"{base}/twilio/status?call_id={call_id}"
    kwargs: dict[str, Any] = {
        "to": e164,
        "from_": caller_id,
        "url": voice_url,
        "method": "POST",
        "status_callback": status_url,
        "status_callback_event": _STATUS_EVENTS,
        "status_callback_method": "POST",
    }
    if mode is CallMode.SCREEN:
        # Answering Machine Detection; async so the result POSTs to our status
        # webhook where the Mode 1 branch happens. Converse mode connects
        # straight through to ConversationRelay, so no AMD.
        kwargs.update(
            {
                "machine_detection": "Enable",
                "async_amd": "true",
                "async_amd_status_callback": status_url,
                "async_amd_status_callback_method": "POST",
            }
        )
    return kwargs


def place_call(
    e164: str,
    mode: CallMode,
    on_human_action: OnHumanAction,
    *,
    call_id: int,
    client: Any = None,
    base_url: str | None = None,
    caller_id: str | None = None,
    allowlist: set[str] | None = None,
    store: Any = None,
    now: Any = None,
) -> str:
    """Place an outbound call and return its Twilio Call SID.

    If a compliance `store` is supplied, all gates (consent / DNC / calling
    window) must pass first — `core.compliance.check_dialable` raises
    `CallBlocked` and audit-logs any failure (PLAN.md §8). Without a store, the
    P5 allow-list stand-in applies. Raises `CallingError` if Twilio rejects the
    request.
    """
    if store is not None:
        from core import compliance

        compliance.check_dialable(
            e164, store, allowlist=allowlist, now=now, call_id=call_id
        )
    elif not is_allowed(e164, allowlist):
        raise DialingNotAllowed(
            f"{e164} is not in the dial allow-list; refusing to call (P5 safety gate)."
        )

    base = base_url if base_url is not None else settings.public_base_url
    if not base:
        raise CallingError("PUBLIC_BASE_URL is not set; cannot receive webhooks.")
    caller = caller_id if caller_id is not None else settings.twilio_caller_id
    if not caller:
        raise CallingError("TWILIO_CALLER_ID is not set.")

    twilio = client or get_client()
    kwargs = build_call_kwargs(e164, mode, call_id, base, caller)
    try:
        call = with_retry(
            lambda: twilio.calls.create(**kwargs),
            retry_if=is_transient_twilio_error,
            label="twilio.calls.create",
        )
    except Exception as exc:
        raise CallingError(f"Twilio call to {e164} failed: {exc}") from exc
    return str(call.sid)

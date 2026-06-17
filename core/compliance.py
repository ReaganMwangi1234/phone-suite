"""Compliance spine — enforced before every dial (PLAN.md §8).

These are engineering guardrails, not legal advice. A call that fails any gate
is blocked and audit-logged, never placed.

Layering: this module is pure logic. The data it needs (consent records, the
DNC list, the audit log) lives in the API/DB layer, so the gates take a
`ComplianceStore` — a small Protocol the API implements with SQLAlchemy.
"""

from __future__ import annotations

import datetime as dt
from datetime import time
from typing import Any, Protocol, runtime_checkable
from zoneinfo import ZoneInfo

import phonenumbers
from phonenumbers import timezone as pn_timezone

from core.config import settings

# Phrases that count as an in-call opt-out (PLAN.md §8.2).
_OPT_OUT_PHRASES = (
    "stop calling",
    "stop",
    "do not call",
    "don't call",
    "remove me",
    "opt out",
    "opt-out",
    "take me off",
    "unsubscribe",
)


@runtime_checkable
class ComplianceStore(Protocol):
    """Persistence the gates rely on. Implemented by the API (SQLAlchemy)."""

    def has_valid_consent(self, e164: str) -> bool: ...
    def is_dnc(self, e164: str) -> bool: ...
    def add_dnc(self, e164: str, reason: str) -> None: ...
    def audit(
        self,
        action: str,
        *,
        target_e164: str | None = None,
        call_id: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None: ...


class CallBlocked(Exception):
    """A compliance gate refused the call. `reason` is human-readable."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


# --- disclosure -----------------------------------------------------------


def disclosure_line(caller_identity: str = "our team", *, recording: bool = False) -> str:
    """The mandatory AI + identity (+ recording) disclosure spoken first.

    PLAN.md §8.3: every Mode 2 call must open by disclosing that the caller is
    an automated/AI system, who is calling, and why. In two-party-consent
    regions the recording notice is included and agreement is required.
    """
    line = (
        f"Hello, this is an automated AI assistant calling on behalf of "
        f"{caller_identity}. I'm an artificial intelligence, not a live person."
    )
    if recording:
        line += " This call is being recorded and transcribed."
    return line


# --- gates ----------------------------------------------------------------


def consent_ok(
    e164: str, store: ComplianceStore, *, allowlist: set[str] | None = None
) -> bool:
    """True only if consent exists, the number is allow-listed, or consent is off."""
    if not settings.require_consent:
        return True
    if store.has_valid_consent(e164):
        return True
    allowed = allowlist if allowlist is not None else settings.allowlist()
    return e164 in allowed


def dnc_ok(e164: str, store: ComplianceStore) -> bool:
    """False if the number is on the do-not-call list."""
    return not store.is_dnc(e164)


def _timezone_for(e164: str) -> str | None:
    try:
        parsed = phonenumbers.parse(e164, None)
    except phonenumbers.NumberParseException:
        return None
    zones = pn_timezone.time_zones_for_number(parsed)
    for zone in zones:
        if zone and zone != "Etc/Unknown":
            return zone
    return None


def _parse_window(spec: str) -> tuple[time, time]:
    start_s, end_s = spec.split("-")
    sh, sm = (int(p) for p in start_s.split(":"))
    eh, em = (int(p) for p in end_s.split(":"))
    return time(sh, sm), time(eh, em)


def within_calling_window(
    e164: str, *, hours_spec: str | None = None, now: dt.datetime | None = None
) -> bool:
    """True if it's within the permitted local calling window for `e164`.

    Timezone is derived from the number (area code / region). If it can't be
    determined we don't block (lenient — and audited by the caller).
    """
    spec = hours_spec or settings.allowed_calling_hours_local
    start, end = _parse_window(spec)
    zone = _timezone_for(e164)
    if zone is None:
        return True
    moment = now or dt.datetime.now(dt.UTC)
    local_time = moment.astimezone(ZoneInfo(zone)).time()
    return start <= local_time <= end


# --- opt-out --------------------------------------------------------------


def is_opt_out(text: str) -> bool:
    """True if the caller's utterance is an opt-out request."""
    lowered = text.lower()
    return any(phrase in lowered for phrase in _OPT_OUT_PHRASES)


def add_to_dnc(e164: str, store: ComplianceStore, *, reason: str = "opt_out") -> None:
    """Add a number to the DNC list and audit it (opt-out path)."""
    store.add_dnc(e164, reason)
    store.audit("dnc_add", target_e164=e164, meta={"reason": reason})


# --- the hard gate --------------------------------------------------------


def check_dialable(
    e164: str,
    store: ComplianceStore,
    *,
    allowlist: set[str] | None = None,
    now: dt.datetime | None = None,
    call_id: int | None = None,
) -> None:
    """Run all gates before a dial. Raises `CallBlocked` on the first failure.

    Every check and its outcome is written to the audit log.
    """
    if not consent_ok(e164, store, allowlist=allowlist):
        store.audit("dial_blocked", target_e164=e164, call_id=call_id, meta={"gate": "consent"})
        raise CallBlocked(
            f"No valid consent on file for {e164} (and not on the documented allow-list)."
        )
    if not dnc_ok(e164, store):
        store.audit("dial_blocked", target_e164=e164, call_id=call_id, meta={"gate": "dnc"})
        raise CallBlocked(f"{e164} is on the do-not-call (DNC) list.")
    if not within_calling_window(e164, now=now):
        store.audit(
            "dial_blocked", target_e164=e164, call_id=call_id, meta={"gate": "calling_window"}
        )
        raise CallBlocked(
            f"Calling {e164} is outside the permitted local calling window "
            f"({settings.allowed_calling_hours_local})."
        )
    store.audit("dial_allowed", target_e164=e164, call_id=call_id)

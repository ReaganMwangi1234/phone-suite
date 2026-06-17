"""Tests for the compliance spine (core.compliance) and its DB-backed store.

Covers each gate: no-consent block, DNC block, outside-window block, the
recording-consent transcript gate, the calling-window timezone logic, in-call
opt-out, and audit logging.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from core import compliance
from core.compliance import (
    CallBlocked,
    add_to_dnc,
    check_dialable,
    consent_ok,
    disclosure_line,
    dnc_ok,
    is_opt_out,
    within_calling_window,
)

NY = "+12125551234"  # America/New_York
UNKNOWN_TZ = "+15551234567"  # Etc/Unknown
HOURS = "08:00-21:00"

# 2026-01-15 is winter -> stable EST (UTC-5), no DST ambiguity.
INSIDE = dt.datetime(2026, 1, 15, 15, 0, tzinfo=dt.UTC)  # 10:00 EST
OUTSIDE = dt.datetime(2026, 1, 15, 8, 0, tzinfo=dt.UTC)  # 03:00 EST


class FakeStore:
    def __init__(self, *, consent: bool = False, dnc: bool = False) -> None:
        self._consent = consent
        self._dnc = dnc
        self.added: list[tuple[str, str]] = []
        self.audits: list[tuple[str, str | None, dict[str, Any] | None]] = []

    def has_valid_consent(self, e164: str) -> bool:
        return self._consent

    def is_dnc(self, e164: str) -> bool:
        return self._dnc

    def add_dnc(self, e164: str, reason: str) -> None:
        self._dnc = True
        self.added.append((e164, reason))

    def audit(
        self,
        action: str,
        *,
        target_e164: str | None = None,
        call_id: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        self.audits.append((action, target_e164, meta))


# --- disclosure ------------------------------------------------------------


def test_disclosure_discloses_ai_and_identity() -> None:
    line = disclosure_line("Acme Corp")
    assert "artificial intelligence" in line.lower()
    assert "Acme Corp" in line


def test_disclosure_recording_notice_optional() -> None:
    assert "recorded" not in disclosure_line().lower()
    assert "recorded" in disclosure_line(recording=True).lower()


# --- consent ---------------------------------------------------------------


def test_consent_ok_requires_record_or_allowlist() -> None:
    assert consent_ok(NY, FakeStore(consent=True))
    assert not consent_ok(NY, FakeStore(consent=False), allowlist=set())
    assert consent_ok(NY, FakeStore(consent=False), allowlist={NY})


def test_consent_off_allows_all(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compliance.settings, "require_consent", False)
    assert consent_ok(NY, FakeStore(consent=False), allowlist=set())


# --- dnc -------------------------------------------------------------------


def test_dnc_ok() -> None:
    assert dnc_ok(NY, FakeStore(dnc=False))
    assert not dnc_ok(NY, FakeStore(dnc=True))


def test_add_to_dnc_audits() -> None:
    store = FakeStore()
    add_to_dnc(NY, store)
    assert store.added == [(NY, "opt_out")]
    assert any(a[0] == "dnc_add" for a in store.audits)


# --- calling window --------------------------------------------------------


def test_within_window_inside_and_outside() -> None:
    assert within_calling_window(NY, hours_spec=HOURS, now=INSIDE)
    assert not within_calling_window(NY, hours_spec=HOURS, now=OUTSIDE)


def test_within_window_unknown_tz_is_lenient() -> None:
    assert within_calling_window(UNKNOWN_TZ, hours_spec=HOURS, now=OUTSIDE)


# --- opt-out ---------------------------------------------------------------


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Please stop calling me", True),
        ("take me off your list", True),
        ("I'd like to opt out", True),
        ("Yes, tell me more", False),
    ],
)
def test_is_opt_out(text: str, expected: bool) -> None:
    assert is_opt_out(text) is expected


# --- the hard gate ---------------------------------------------------------


def test_check_dialable_blocks_no_consent() -> None:
    store = FakeStore(consent=False)
    with pytest.raises(CallBlocked):
        check_dialable(NY, store, allowlist=set(), now=INSIDE)
    assert ("dial_blocked", NY, {"gate": "consent"}) in store.audits


def test_check_dialable_blocks_dnc() -> None:
    store = FakeStore(consent=True, dnc=True)
    with pytest.raises(CallBlocked):
        check_dialable(NY, store, now=INSIDE)
    assert ("dial_blocked", NY, {"gate": "dnc"}) in store.audits


def test_check_dialable_blocks_outside_window() -> None:
    store = FakeStore(consent=True)
    with pytest.raises(CallBlocked):
        check_dialable(NY, store, now=OUTSIDE)
    assert ("dial_blocked", NY, {"gate": "calling_window"}) in store.audits


def test_check_dialable_allows_when_all_pass() -> None:
    store = FakeStore(consent=True)
    check_dialable(NY, store, now=INSIDE)  # no raise
    assert ("dial_allowed", NY, None) in store.audits


# --- SqlComplianceStore (DB-backed) ---------------------------------------


def test_sql_store_consent_dnc_and_audit() -> None:
    from api.compliance_store import SqlComplianceStore
    from api.db import AuditLog, ConsentRecord, SessionLocal

    with SessionLocal() as db:
        store = SqlComplianceStore(db)
        num = "+13105550123"

        assert store.has_valid_consent(num) is False
        db.add(ConsentRecord(e164=num, basis="prior_express"))
        db.commit()
        assert store.has_valid_consent(num) is True

        assert store.is_dnc(num) is False
        store.add_dnc(num, "opt_out")
        assert store.is_dnc(num) is True

        store.audit("dial_blocked", target_e164=num, meta={"gate": "dnc"})
        logged = db.query(AuditLog).filter(AuditLog.target_e164 == num).all()
        assert any(row.action == "dial_blocked" for row in logged)


def test_sql_store_expired_consent_is_invalid() -> None:
    from api.compliance_store import SqlComplianceStore
    from api.db import ConsentRecord, SessionLocal

    with SessionLocal() as db:
        store = SqlComplianceStore(db)
        num = "+13105550999"
        db.add(
            ConsentRecord(
                e164=num,
                basis="prior_express",
                expires_at=dt.datetime(2000, 1, 1),  # past
            )
        )
        db.commit()
        assert store.has_valid_consent(num) is False

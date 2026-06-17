"""Tests for the call-control endpoints (api.routes_calls).

The allow-list gate and the 'not configured' path are testable without creds;
a real dial needs Twilio + an allow-listed phone (the acceptance scenario).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from api.db import AuditLog, Call, DNCEntry, SessionLocal, TranscriptTurn
from api.main import app
from core import config, twilio_client


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def test_start_call_blocked_no_consent_is_audited(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config.settings, "dial_allowlist", "")
    number = "+15550000000"
    resp = client.post(
        "/calls", json={"number": number, "on_human_action": "hangup"}
    )
    assert resp.status_code == 403
    with SessionLocal() as db:
        # The blocked attempt is recorded on the Call row...
        blocked = db.query(Call).filter(Call.status == "failed").all()
        assert any(c.error and "consent" in c.error for c in blocked)
        # ...and written to the audit log.
        audited = (
            db.query(AuditLog)
            .filter(AuditLog.target_e164 == number, AuditLog.action == "dial_blocked")
            .all()
        )
    assert len(audited) >= 1


def test_start_call_blocked_by_dnc(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    number = "+13125550001"
    # Consent via allow-list so the DNC gate is the one that fires.
    monkeypatch.setattr(config.settings, "dial_allowlist", number)
    with SessionLocal() as db:
        db.add(DNCEntry(e164=number, reason="prior_opt_out"))
        db.commit()

    resp = client.post("/calls", json={"number": number, "on_human_action": "hangup"})
    assert resp.status_code == 403
    assert "do-not-call" in resp.json()["detail"].lower()


def test_dnc_endpoint_adds_number(client: TestClient) -> None:
    number = "+13125559999"
    resp = client.post("/dnc", json={"number": number, "reason": "manual"})
    assert resp.status_code == 200
    with SessionLocal() as db:
        entry = db.query(DNCEntry).filter(DNCEntry.e164 == number).first()
    assert entry is not None


def test_start_call_allowlisted_but_unconfigured_returns_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Clear the number through the gate and provide webhook config, but no creds.
    monkeypatch.setattr(config.settings, "dial_allowlist", "+15551234567")
    monkeypatch.setattr(config.settings, "public_base_url", "https://x.test")
    monkeypatch.setattr(config.settings, "twilio_caller_id", "+15559999999")
    twilio_client.reset_client()

    resp = client.post(
        "/calls", json={"number": "+15551234567", "on_human_action": "hangup"}
    )
    assert resp.status_code == 503


def test_concurrency_cap_returns_429(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config.settings, "max_concurrent_calls", 0)
    resp = client.post("/calls", json={"number": "+15551110000"})
    assert resp.status_code == 429


def test_list_calls_returns_recent(client: TestClient) -> None:
    with SessionLocal() as db:
        db.add(Call(e164="+15551231234", mode="screen", status="completed"))
        db.commit()
    resp = client.get("/calls?limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    assert any(c["e164"] == "+15551231234" for c in body)


def test_transcript_endpoint(client: TestClient) -> None:
    with SessionLocal() as db:
        call = Call(mode="converse", status="completed")
        db.add(call)
        db.commit()
        db.refresh(call)
        db.add(TranscriptTurn(call_id=call.id, speaker="ai", text="Hello."))
        db.add(TranscriptTurn(call_id=call.id, speaker="human", text="Hi."))
        db.commit()
        call_id = call.id

    resp = client.get(f"/calls/{call_id}/transcript")
    assert resp.status_code == 200
    turns = resp.json()
    assert [t["speaker"] for t in turns] == ["ai", "human"]
    assert turns[0]["text"] == "Hello."


def test_get_call_404(client: TestClient) -> None:
    assert client.get("/calls/999999").status_code == 404


def test_get_call_returns_snapshot(client: TestClient) -> None:
    with SessionLocal() as db:
        call = Call(mode="screen", on_human_action="hangup", status="dialing")
        db.add(call)
        db.commit()
        db.refresh(call)
        call_id = call.id

    resp = client.get(f"/calls/{call_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == call_id
    assert body["status"] == "dialing"
    assert body["mode"] == "screen"

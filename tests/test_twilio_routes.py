"""Tests for the Twilio webhooks and the call-status WebSocket (api.routes_twilio)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from api import routes_twilio
from api.db import Call, DNCEntry, SessionLocal, TranscriptTurn
from api.main import app
from core import config


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _make_call(
    mode: str = "screen", on_human: str = "hangup", sid: str | None = None
) -> int:
    with SessionLocal() as db:
        call = Call(
            mode=mode, on_human_action=on_human, status="dialing", twilio_sid=sid
        )
        db.add(call)
        db.commit()
        db.refresh(call)
        return call.id


def test_voice_returns_twiml(client: TestClient) -> None:
    call_id = _make_call()
    resp = client.post(f"/twilio/voice?call_id={call_id}")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/xml")
    assert "<Response>" in resp.text
    assert "<Hangup" in resp.text


def test_status_human_hangup_records_human_confirmed(client: TestClient) -> None:
    call_id = _make_call(on_human="hangup")  # no sid -> live hang-up skipped
    resp = client.post(
        f"/twilio/status?call_id={call_id}",
        data={"CallStatus": "in-progress", "AnsweredBy": "human", "CallSid": "CA1"},
    )
    assert resp.status_code == 204
    with SessionLocal() as db:
        call = db.get(Call, call_id)
    assert call is not None
    assert call.answered_by == "human"
    assert call.outcome == "human_confirmed"
    assert call.status == "in_progress"


def test_status_machine_records_voicemail(client: TestClient) -> None:
    call_id = _make_call(on_human="hangup")
    client.post(
        f"/twilio/status?call_id={call_id}", data={"AnsweredBy": "machine_start"}
    )
    with SessionLocal() as db:
        call = db.get(Call, call_id)
    assert call is not None
    assert call.outcome == "voicemail"


def test_status_human_connect_keeps_line(client: TestClient) -> None:
    call_id = _make_call(on_human="connect")
    client.post(f"/twilio/status?call_id={call_id}", data={"AnsweredBy": "human"})
    with SessionLocal() as db:
        call = db.get(Call, call_id)
    assert call is not None
    assert call.outcome == "connected"


def test_status_completed_sets_status(client: TestClient) -> None:
    call_id = _make_call()
    client.post(f"/twilio/status?call_id={call_id}", data={"CallStatus": "completed"})
    with SessionLocal() as db:
        call = db.get(Call, call_id)
    assert call is not None
    assert call.status == "completed"
    assert call.ended_at is not None


def test_status_no_answer_outcome(client: TestClient) -> None:
    call_id = _make_call()
    client.post(f"/twilio/status?call_id={call_id}", data={"CallStatus": "no-answer"})
    with SessionLocal() as db:
        call = db.get(Call, call_id)
    assert call is not None
    assert call.status == "failed"
    assert call.outcome == "no_answer"


def test_status_unknown_call_is_noop(client: TestClient) -> None:
    resp = client.post("/twilio/status?call_id=999999", data={"AnsweredBy": "human"})
    assert resp.status_code == 204


def test_ws_receives_initial_snapshot(client: TestClient) -> None:
    call_id = _make_call()
    with client.websocket_connect(f"/ws/calls/{call_id}") as ws:
        msg = ws.receive_json()
    assert msg["type"] == "status"
    assert msg["id"] == call_id
    assert msg["status"] == "dialing"


def _make_converse_call(
    recording_consent: bool = True, e164: str = "+12125550001"
) -> int:
    with SessionLocal() as db:
        call = Call(
            e164=e164,
            mode="converse",
            status="dialing",
            system_prompt="Be helpful.",
            opening_line="Hello there.",
            recording_consent=recording_consent,
        )
        db.add(call)
        db.commit()
        db.refresh(call)
        return call.id


def test_voice_converse_returns_conversation_relay(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config.settings, "public_base_url", "https://x.test")
    call_id = _make_converse_call()
    resp = client.post(f"/twilio/voice?call_id={call_id}")
    assert resp.status_code == 200
    assert "<ConversationRelay" in resp.text
    assert f"wss://x.test/twilio/relay?call_id={call_id}" in resp.text


def test_relay_disclosure_then_ai_reply(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Stub Claude so no API key is needed.
    monkeypatch.setattr(
        routes_twilio, "next_reply", lambda system, history, **kw: "AI says hi"
    )
    call_id = _make_converse_call()

    with client.websocket_connect(f"/twilio/relay?call_id={call_id}") as ws:
        ws.send_json({"type": "setup", "callSid": "CA1"})
        first = ws.receive_json()
        assert first["type"] == "text"
        assert "artificial intelligence" in first["token"].lower()
        assert "Hello there." in first["token"]  # operator opening line

        ws.send_json(
            {"type": "prompt", "voicePrompt": "I have a question", "last": True}
        )
        reply = ws.receive_json()
        assert reply["token"] == "AI says hi"

    # Every turn persisted as a TranscriptTurn (ai disclosure, human, ai reply).
    with SessionLocal() as db:
        turns = (
            db.query(TranscriptTurn)
            .filter(TranscriptTurn.call_id == call_id)
            .order_by(TranscriptTurn.id)
            .all()
        )
    assert [t.speaker for t in turns] == ["ai", "human", "ai"]


def test_relay_ignores_partial_prompts(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        routes_twilio, "next_reply", lambda system, history, **kw: "final reply"
    )
    call_id = _make_converse_call()
    with client.websocket_connect(f"/twilio/relay?call_id={call_id}") as ws:
        ws.send_json({"type": "setup"})
        ws.receive_json()  # disclosure
        # Partial (last=false) should be ignored; only the final triggers a reply.
        ws.send_json({"type": "prompt", "voicePrompt": "partial", "last": False})
        ws.send_json({"type": "prompt", "voicePrompt": "done", "last": True})
        reply = ws.receive_json()
        assert reply["token"] == "final reply"


def test_relay_no_persist_without_recording_consent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        routes_twilio, "next_reply", lambda system, history, **kw: "hi"
    )
    call_id = _make_converse_call(recording_consent=False)
    with client.websocket_connect(f"/twilio/relay?call_id={call_id}") as ws:
        ws.send_json({"type": "setup"})
        ws.receive_json()
        ws.send_json({"type": "prompt", "voicePrompt": "hello", "last": True})
        ws.receive_json()

    # Live turns streamed but nothing stored without recording consent.
    with SessionLocal() as db:
        count = (
            db.query(TranscriptTurn).filter(TranscriptTurn.call_id == call_id).count()
        )
    assert count == 0


def test_relay_in_call_opt_out_adds_to_dnc(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        routes_twilio, "next_reply", lambda system, history, **kw: "should not run"
    )
    call_id = _make_converse_call(e164="+12125550777")
    with client.websocket_connect(f"/twilio/relay?call_id={call_id}") as ws:
        ws.send_json({"type": "setup"})
        ws.receive_json()  # disclosure
        ws.send_json(
            {"type": "prompt", "voicePrompt": "Please stop calling me", "last": True}
        )
        bye = ws.receive_json()
        assert "removed" in bye["token"].lower()

    with SessionLocal() as db:
        entry = db.query(DNCEntry).filter(DNCEntry.e164 == "+12125550777").first()
    assert entry is not None

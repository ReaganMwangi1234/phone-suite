"""Tests for core.calling — pure logic + place_call gating (with a fake client)."""

from __future__ import annotations

from typing import Any

import pytest

from core.calling import (
    CallingError,
    DialingNotAllowed,
    build_call_kwargs,
    classify_answered_by,
    decide_mode1,
    is_allowed,
    map_twilio_status,
    place_call,
    voice_twiml,
)
from core.models import CallMode, CallOutcome, CallStatus, OnHumanAction

ALLOW = {"+15551234567"}


@pytest.mark.parametrize(
    "answered_by,expected",
    [
        ("human", "human"),
        ("machine_start", "machine"),
        ("machine_end_beep", "machine"),
        ("fax", "other"),
        ("unknown", "other"),
        (None, "other"),
    ],
)
def test_classify_answered_by(answered_by: str | None, expected: str) -> None:
    assert classify_answered_by(answered_by) == expected


def test_map_twilio_status() -> None:
    assert map_twilio_status("ringing") is CallStatus.DIALING
    assert map_twilio_status("in-progress") is CallStatus.IN_PROGRESS
    assert map_twilio_status("completed") is CallStatus.COMPLETED
    assert map_twilio_status("no-answer") is CallStatus.FAILED
    assert map_twilio_status(None) is None
    assert map_twilio_status("bogus") is None


def test_decide_mode1_human_hangup() -> None:
    assert decide_mode1("human", OnHumanAction.HANGUP) == (
        CallOutcome.HUMAN_CONFIRMED,
        True,
    )


def test_decide_mode1_human_connect() -> None:
    assert decide_mode1("human", OnHumanAction.CONNECT) == (
        CallOutcome.CONNECTED,
        False,
    )


def test_decide_mode1_machine() -> None:
    assert decide_mode1("machine_end_beep", OnHumanAction.HANGUP) == (
        CallOutcome.VOICEMAIL,
        True,
    )


def test_decide_mode1_unknown_waits() -> None:
    assert decide_mode1("fax", OnHumanAction.HANGUP) == (None, False)


def test_is_allowed() -> None:
    assert is_allowed("+15551234567", ALLOW)
    assert not is_allowed("+15550000000", ALLOW)


def test_voice_twiml_screen() -> None:
    xml = voice_twiml(CallMode.SCREEN)
    assert "<Response>" in xml
    assert "<Pause" in xml
    assert "<Hangup" in xml


def test_voice_twiml_converse_has_conversation_relay() -> None:
    xml = voice_twiml(CallMode.CONVERSE, relay_url="wss://x.test/twilio/relay?call_id=1")
    assert "<ConversationRelay" in xml
    assert "wss://x.test/twilio/relay?call_id=1" in xml


def test_voice_twiml_converse_requires_relay_url() -> None:
    with pytest.raises(CallingError):
        voice_twiml(CallMode.CONVERSE)


def test_build_call_kwargs_converse_omits_amd() -> None:
    kw = build_call_kwargs(
        "+15551234567", CallMode.CONVERSE, 3, "https://x.test", "+15559999999"
    )
    assert "machine_detection" not in kw
    assert "mode=converse" in kw["url"]


def test_build_call_kwargs() -> None:
    kw = build_call_kwargs(
        "+15551234567", CallMode.SCREEN, 7, "https://x.test/", "+15559999999"
    )
    assert kw["to"] == "+15551234567"
    assert kw["from_"] == "+15559999999"
    assert kw["machine_detection"] == "Enable"
    assert "/twilio/voice?call_id=7" in kw["url"]
    assert "/twilio/status?call_id=7" in kw["status_callback"]


class _FakeCall:
    def __init__(self, sid: str) -> None:
        self.sid = sid


class _FakeCalls:
    def __init__(self) -> None:
        self.created: dict[str, Any] | None = None

    def create(self, **kwargs: Any) -> _FakeCall:
        self.created = kwargs
        return _FakeCall("CA123")


class _FakeClient:
    def __init__(self) -> None:
        self.calls = _FakeCalls()


def test_place_call_blocked_when_not_allowlisted() -> None:
    with pytest.raises(DialingNotAllowed):
        place_call(
            "+15550000000",
            CallMode.SCREEN,
            OnHumanAction.HANGUP,
            call_id=1,
            client=_FakeClient(),
            base_url="https://x.test",
            caller_id="+15559999999",
            allowlist=ALLOW,
        )


def test_place_call_success_returns_sid() -> None:
    client = _FakeClient()
    sid = place_call(
        "+15551234567",
        CallMode.SCREEN,
        OnHumanAction.HANGUP,
        call_id=5,
        client=client,
        base_url="https://x.test",
        caller_id="+15559999999",
        allowlist=ALLOW,
    )
    assert sid == "CA123"
    assert client.calls.created is not None
    assert client.calls.created["machine_detection"] == "Enable"
    assert "call_id=5" in client.calls.created["url"]


def test_place_call_requires_base_url() -> None:
    with pytest.raises(CallingError):
        place_call(
            "+15551234567",
            CallMode.SCREEN,
            OnHumanAction.HANGUP,
            call_id=1,
            client=_FakeClient(),
            base_url="",
            caller_id="+15559999999",
            allowlist=ALLOW,
        )

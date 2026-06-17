"""Tests for core.retry."""

from __future__ import annotations

import pytest

from core.retry import is_transient_twilio_error, with_retry


def test_with_retry_succeeds_first_try() -> None:
    calls = []
    result = with_retry(lambda: calls.append(1) or "ok", sleep=lambda _d: None)
    assert result == "ok"
    assert len(calls) == 1


def test_with_retry_retries_then_succeeds() -> None:
    attempts = {"n": 0}

    def flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("transient")
        return "ok"

    result = with_retry(flaky, attempts=3, sleep=lambda _d: None)
    assert result == "ok"
    assert attempts["n"] == 3


def test_with_retry_gives_up_and_raises() -> None:
    with pytest.raises(RuntimeError):
        with_retry(
            lambda: (_ for _ in ()).throw(RuntimeError("boom")),
            attempts=2,
            sleep=lambda _d: None,
        )


def test_with_retry_does_not_retry_when_predicate_false() -> None:
    attempts = {"n": 0}

    def fn() -> None:
        attempts["n"] += 1
        raise ValueError("no retry")

    with pytest.raises(ValueError):
        with_retry(fn, attempts=5, retry_if=lambda _e: False, sleep=lambda _d: None)
    assert attempts["n"] == 1


class _HttpError(Exception):
    def __init__(self, status: int) -> None:
        self.status = status


def test_is_transient_twilio_error() -> None:
    assert is_transient_twilio_error(_HttpError(503)) is True
    assert is_transient_twilio_error(_HttpError(400)) is False
    assert is_transient_twilio_error(RuntimeError("network")) is True  # no status

"""Tests for core.llm.next_reply (with a fake Anthropic client)."""

from __future__ import annotations

from typing import Any

import pytest

from core import llm
from core.llm import LLMNotConfigured, next_reply


class _Block:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text


class _Resp:
    def __init__(self, text: str) -> None:
        self.content = [_Block(text)]


class _Messages:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] | None = None

    def create(self, **kwargs: Any) -> _Resp:
        self.kwargs = kwargs
        return _Resp("  Hello from Claude.  ")


class _FakeAnthropic:
    def __init__(self) -> None:
        self.messages = _Messages()


@pytest.fixture(autouse=True)
def _reset() -> None:
    llm.reset_client()


def test_next_reply_returns_stripped_text() -> None:
    client = _FakeAnthropic()
    history = [{"role": "user", "content": "Hi"}]
    reply = next_reply("You are helpful.", history, client=client)
    assert reply == "Hello from Claude."


def test_next_reply_passes_model_system_and_history() -> None:
    client = _FakeAnthropic()
    history = [{"role": "user", "content": "Hi"}]
    next_reply("SYS", history, client=client)
    assert client.messages.kwargs is not None
    assert client.messages.kwargs["model"] == "claude-opus-4-8"
    assert client.messages.kwargs["system"] == "SYS"
    assert client.messages.kwargs["messages"] == history


def test_next_reply_without_api_key_raises() -> None:
    # No ANTHROPIC_API_KEY in the test environment.
    with pytest.raises(LLMNotConfigured):
        next_reply("SYS", [{"role": "user", "content": "Hi"}])

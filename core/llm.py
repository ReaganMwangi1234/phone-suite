"""Claude conversation driver for Mode 2 (PLAN.md §6.2).

Takes the operator's system prompt + running history and returns the next AI
line. Uses the Anthropic Python SDK; the model defaults to claude-opus-4-8
(override with ANTHROPIC_MODEL). Replies are kept short — this is spoken aloud
over a phone call.
"""

from __future__ import annotations

from typing import Any

from core.config import settings

# Keep spoken turns brief; this caps a single reply, not the conversation.
_MAX_TOKENS = 400


class LLMError(Exception):
    """A Claude API call failed."""


class LLMNotConfigured(LLMError):
    """ANTHROPIC_API_KEY is not set."""


_client: Any = None


def _get_client() -> Any:
    global _client
    if _client is not None:
        return _client
    if not settings.anthropic_api_key:
        raise LLMNotConfigured("ANTHROPIC_API_KEY is not set.")
    import anthropic

    # The SDK retries transient errors (429/5xx) with exponential backoff.
    _client = anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=3)
    return _client


def reset_client() -> None:
    """Drop the cached client (used in tests)."""
    global _client
    _client = None


def next_reply(
    system_prompt: str,
    history: list[dict[str, str]],
    *,
    client: Any = None,
    model: str | None = None,
    max_tokens: int = _MAX_TOKENS,
) -> str:
    """Return the AI's next line given the system prompt and message history.

    `history` is a list of {"role": "user"|"assistant", "content": str} dicts
    and must begin with a user turn. Raises `LLMNotConfigured` if no API key is
    set and `LLMError` on an API failure.
    """
    anthropic_client = client or _get_client()
    chosen_model = model or settings.anthropic_model
    try:
        response = anthropic_client.messages.create(
            model=chosen_model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=history,
        )
    except Exception as exc:
        raise LLMError(f"Claude request failed: {exc}") from exc

    text = "".join(
        block.text for block in response.content if getattr(block, "type", None) == "text"
    )
    return text.strip()

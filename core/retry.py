"""Retry-with-exponential-backoff helper for transient API failures (P8).

Used for Twilio Voice/Lookup calls. The Anthropic SDK has its own built-in
retry (configured via max_retries on the client), so it doesn't use this.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

logger = logging.getLogger("phone_suite.retry")

T = TypeVar("T")


def is_transient_twilio_error(exc: Exception) -> bool:
    """Retry on 5xx / network errors; don't retry deterministic 4xx failures."""
    status = getattr(exc, "status", None) or getattr(exc, "code", None)
    if status is None:
        return True  # connection/timeout error — worth retrying
    try:
        return int(status) >= 500
    except (TypeError, ValueError):
        return True


def with_retry(
    fn: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 8.0,
    retry_if: Callable[[Exception], bool] = lambda _exc: True,
    sleep: Callable[[float], None] = time.sleep,
    label: str = "operation",
) -> T:
    """Call `fn`, retrying transient failures with exponential backoff."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - re-raised below
            last = exc
            if attempt == attempts - 1 or not retry_if(exc):
                raise
            delay = min(base_delay * (2**attempt), max_delay)
            logger.warning(
                "retrying after error",
                extra={"label": label, "attempt": attempt + 1, "delay": delay},
            )
            sleep(delay)
    raise last if last else RuntimeError("unreachable")

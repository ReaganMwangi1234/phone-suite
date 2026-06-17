"""Twilio Lookup v2 tiers — refine the offline Tier 0 guess (PLAN.md §5, P3).

- Tier 0: offline only (no-op here; handled by core.validation).
- Tier 1: Fields=line_type_intelligence — authoritative carrier line type.
- Tier 2: Fields=line_status — active/inactive on mobile (beta), gated behind
  TWILIO_LOOKUP_TIER2_ENABLED.

Adds a per-number cache (keyed by e164 + tier) and a ~15 req/sec rate limit on
the actual Twilio calls. Tier 1/2 results override the offline line type and
disposition. Twilio credentials are read server-side only (core.config).
"""

from __future__ import annotations

import threading
import time
from dataclasses import replace
from typing import Any

from core.config import settings
from core.models import Disposition, LineType, Result
from core.retry import is_transient_twilio_error, with_retry
from core.twilio_client import TwilioNotConfigured, get_client

# ~15 requests/sec ceiling on real Twilio calls (PLAN.md P3).
_MAX_REQUESTS_PER_SEC = 15.0


class LookupError(Exception):
    """A Twilio Lookup call failed."""


class LookupNotConfigured(LookupError):
    """A paid tier was requested but credentials/flags aren't available."""


# Twilio line_type_intelligence "type" -> our coarse LineType.
_TWILIO_TYPE_TO_LINE: dict[str, LineType] = {
    "mobile": LineType.MOBILE,
    "landline": LineType.FIXED_LINE,
    "fixedVoip": LineType.VOIP,
    "nonFixedVoip": LineType.VOIP,
    "voip": LineType.VOIP,
    "tollFree": LineType.TOLL_FREE,
    "tollfree": LineType.TOLL_FREE,
}

# line_status values that indicate a mobile is NOT reachable/active.
_INACTIVE_STATUSES = {
    "no-service",
    "inactive",
    "unreachable",
    "disconnected",
    "absent",
}


class _RateLimiter:
    """Minimum-interval limiter, shared across threads."""

    def __init__(self, rate_per_sec: float) -> None:
        self._min_interval = 1.0 / rate_per_sec
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._next_allowed - now
            if wait > 0:
                time.sleep(wait)
                now = time.monotonic()
            self._next_allowed = now + self._min_interval


_limiter = _RateLimiter(_MAX_REQUESTS_PER_SEC)

# TODO(scale): this in-process cache is per-worker and lost on restart. For
# scale-up, back it with Redis (or a `lookups` table) keyed by E.164 so paid
# Lookup results — which rarely change — are shared and survive restarts.
_cache: dict[tuple[str, int], Result] = {}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    """Drop all cached lookups (used in tests)."""
    with _cache_lock:
        _cache.clear()


def _get_client() -> Any:
    """Shared Twilio client, surfaced as LookupNotConfigured if creds are absent."""
    try:
        return get_client()
    except TwilioNotConfigured as exc:
        raise LookupNotConfigured(str(exc)) from exc


def _line_type_from_twilio(type_str: str | None) -> LineType:
    if not type_str:
        return LineType.UNKNOWN
    return _TWILIO_TYPE_TO_LINE.get(type_str, LineType.UNKNOWN)


def _disposition(line_type: LineType, mobile_active: bool | None) -> Disposition:
    """Map an authoritative line type (+ optional active status) to a disposition."""
    if line_type is LineType.FIXED_LINE:
        return Disposition.LANDLINE
    if line_type is LineType.VOIP:
        return Disposition.VOIP
    if line_type is LineType.MOBILE:
        if mobile_active is False:
            return Disposition.MOBILE_INACTIVE
        return Disposition.MOBILE_ACTIVE
    return Disposition.UNKNOWN


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _apply(result: Result, instance: Any, tier: int) -> Result:
    """Fold a Twilio Lookup response onto the offline `result`."""
    lti = _as_dict(getattr(instance, "line_type_intelligence", None))
    line_type = _line_type_from_twilio(lti.get("type"))
    # If Twilio gave us nothing useful, keep the offline guess.
    if line_type is LineType.UNKNOWN:
        line_type = result.line_type
    carrier_name = lti.get("carrier_name") or result.carrier

    mobile_active: bool | None = None
    if tier >= 2:
        status = _as_dict(getattr(instance, "line_status", None)).get("status")
        if status is not None:
            mobile_active = str(status).lower() not in _INACTIVE_STATUSES

    valid_attr = getattr(instance, "valid", None)
    is_valid = result.is_valid if valid_attr is None else bool(valid_attr)

    disposition = (
        _disposition(line_type, mobile_active)
        if is_valid
        else Disposition.INVALID_FORMAT
    )
    return replace(
        result,
        is_valid=is_valid,
        line_type=line_type,
        carrier=carrier_name,
        disposition=disposition,
    )


def _fetch(e164: str, tier: int, client: Any) -> Any:
    fields = "line_type_intelligence"
    if tier >= 2:
        fields = "line_type_intelligence,line_status"
    _limiter.acquire()
    try:
        return with_retry(
            lambda: client.lookups.v2.phone_numbers(e164).fetch(fields=fields),
            retry_if=is_transient_twilio_error,
            label="twilio.lookup",
        )
    except Exception as exc:  # twilio raises various exception types
        raise LookupError(f"Twilio Lookup failed for {e164}: {exc}") from exc


def enrich(result: Result, tier: int, *, client: Any = None) -> Result:
    """Refine `result` with Twilio Lookup data for the given tier.

    Tier 0 is a no-op. Tier 1/2 query Twilio (cached per number+tier) and
    override the offline line type/disposition. Raises `LookupNotConfigured`
    when credentials are missing or Tier 2 is requested while disabled, and
    `LookupError` on an API failure.
    """
    if tier <= 0:
        return result
    # Can't look up something that didn't parse to E.164.
    if result.e164 is None:
        return result
    if tier >= 2 and not settings.twilio_lookup_tier2_enabled:
        raise LookupNotConfigured(
            "Tier 2 (line_status) is disabled; set TWILIO_LOOKUP_TIER2_ENABLED=true."
        )

    key = (result.e164, tier)
    with _cache_lock:
        cached = _cache.get(key)
    if cached is not None:
        return cached

    instance = _fetch(result.e164, tier, client or _get_client())
    enriched = _apply(result, instance, tier)
    with _cache_lock:
        _cache[key] = enriched
    return enriched

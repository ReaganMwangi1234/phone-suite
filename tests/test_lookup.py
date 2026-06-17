"""Tests for core.lookup — tier gating, mapping, caching, and fallback.

The paid Twilio path is exercised with a fake client (no network), since the
acceptance's live-creds path can't run here. The mapping logic is the part
worth pinning down.
"""

from __future__ import annotations

from typing import Any

import pytest

from core import lookup
from core.lookup import LookupNotConfigured, _apply, _disposition, enrich
from core.models import Disposition, LineType
from core.validation import classify


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    lookup.clear_cache()


class _FakeInstance:
    def __init__(self, **kw: Any) -> None:
        self.__dict__.update(kw)


class _FakeClient:
    """Mimics client.lookups.v2.phone_numbers(e164).fetch(fields=...)."""

    def __init__(self, instance: _FakeInstance) -> None:
        self._instance = instance
        self.calls = 0

    @property
    def lookups(self) -> Any:
        return self

    @property
    def v2(self) -> Any:
        return self

    def phone_numbers(self, _e164: str) -> Any:
        return self

    def fetch(self, fields: str) -> _FakeInstance:
        self.calls += 1
        return self._instance


def test_tier0_is_noop() -> None:
    base = classify("+14155552671")
    assert enrich(base, 0) is base


def test_tier1_without_credentials_raises() -> None:
    base = classify("+14155552671")
    with pytest.raises(LookupNotConfigured):
        enrich(base, 1)


def test_tier2_disabled_raises() -> None:
    base = classify("+14155552671")
    # TWILIO_LOOKUP_TIER2_ENABLED defaults to False.
    with pytest.raises(LookupNotConfigured):
        enrich(base, 2, client=_FakeClient(_FakeInstance()))


def test_invalid_number_skips_lookup() -> None:
    base = classify("garbage")
    assert base.e164 is None
    # No client needed; enrich returns the offline result untouched.
    assert enrich(base, 1) is base


def test_tier1_overrides_offline_to_landline() -> None:
    # Offline a US number looks like mobile_active; Twilio says landline.
    base = classify("+14155552671")
    client = _FakeClient(
        _FakeInstance(
            valid=True,
            line_type_intelligence={"type": "landline", "carrier_name": "AT&T"},
        )
    )
    result = enrich(base, 1, client=client)
    assert result.line_type is LineType.FIXED_LINE
    assert result.disposition is Disposition.LANDLINE
    assert result.carrier == "AT&T"


def test_tier1_confirms_mobile() -> None:
    base = classify("+14155552671")
    client = _FakeClient(
        _FakeInstance(
            valid=True,
            line_type_intelligence={"type": "mobile", "carrier_name": "Verizon"},
        )
    )
    result = enrich(base, 1, client=client)
    assert result.line_type is LineType.MOBILE
    assert result.disposition is Disposition.MOBILE_ACTIVE


def test_caching_avoids_second_fetch() -> None:
    base = classify("+14155552671")
    client = _FakeClient(
        _FakeInstance(valid=True, line_type_intelligence={"type": "mobile"})
    )
    enrich(base, 1, client=client)
    enrich(base, 1, client=client)
    assert client.calls == 1


def test_apply_tier2_marks_inactive_mobile() -> None:
    base = classify("+14155552671")
    instance = _FakeInstance(
        valid=True,
        line_type_intelligence={"type": "mobile"},
        line_status={"status": "no-service"},
    )
    result = _apply(base, instance, tier=2)
    assert result.line_type is LineType.MOBILE
    assert result.disposition is Disposition.MOBILE_INACTIVE


def test_apply_tier2_active_mobile() -> None:
    base = classify("+14155552671")
    instance = _FakeInstance(
        valid=True,
        line_type_intelligence={"type": "mobile"},
        line_status={"status": "active"},
    )
    result = _apply(base, instance, tier=2)
    assert result.disposition is Disposition.MOBILE_ACTIVE


def test_disposition_mapping_voip_and_tollfree() -> None:
    assert _disposition(LineType.VOIP, None) is Disposition.VOIP
    assert _disposition(LineType.TOLL_FREE, None) is Disposition.UNKNOWN

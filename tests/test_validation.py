"""Tests for core.validation — normalize() and classify().

Covers the cases called for in PLAN.md P1: known good mobile, known landline,
malformed input, and international numbers, plus VOIP and toll-free.
"""

from __future__ import annotations

import pytest

from core.models import Disposition, LineType
from core.validation import classify, normalize

# --- normalize -------------------------------------------------------------


def test_normalize_us_national_to_e164() -> None:
    assert normalize("(415) 555-2671") == "+14155552671"


def test_normalize_already_e164() -> None:
    assert normalize("+14155552671") == "+14155552671"


def test_normalize_respects_default_region() -> None:
    # A GB national number only resolves with the GB default region.
    assert normalize("020 7946 0958", default_region="GB") == "+442079460958"
    assert normalize("020 7946 0958", default_region="US") is None


@pytest.mark.parametrize("bad", ["abc", "12345", "", "+1", "not a phone"])
def test_normalize_rejects_garbage(bad: str) -> None:
    assert normalize(bad) is None


# --- classify --------------------------------------------------------------


def test_classify_us_mobile() -> None:
    # US numbers are FIXED_LINE_OR_MOBILE offline -> treated as mobile_active.
    r = classify("+14155552671")
    assert r.is_valid is True
    assert r.e164 == "+14155552671"
    assert r.region == "US"
    assert r.line_type is LineType.MOBILE
    assert r.disposition is Disposition.MOBILE_ACTIVE


def test_classify_us_national_input() -> None:
    r = classify("(415) 555-2671")
    assert r.e164 == "+14155552671"
    assert r.disposition is Disposition.MOBILE_ACTIVE


def test_classify_landline_gb() -> None:
    r = classify("+442079460958")
    assert r.is_valid is True
    assert r.region == "GB"
    assert r.line_type is LineType.FIXED_LINE
    assert r.disposition is Disposition.LANDLINE


def test_classify_landline_de() -> None:
    r = classify("+49 30 901820", default_region="DE")
    assert r.region == "DE"
    assert r.line_type is LineType.FIXED_LINE
    assert r.disposition is Disposition.LANDLINE


def test_classify_international_mobile() -> None:
    r = classify("+447911123456")
    assert r.is_valid is True
    assert r.region is not None
    assert r.region != "US"
    assert r.line_type is LineType.MOBILE
    assert r.disposition is Disposition.MOBILE_ACTIVE


def test_classify_voip() -> None:
    r = classify("+445612345678")
    assert r.line_type is LineType.VOIP
    assert r.disposition is Disposition.VOIP


def test_classify_toll_free() -> None:
    r = classify("+18005551212")
    assert r.is_valid is True
    assert r.line_type is LineType.TOLL_FREE
    # toll-free isn't an SMS/outreach target -> unknown disposition.
    assert r.disposition is Disposition.UNKNOWN


@pytest.mark.parametrize("bad", ["abc", "12345", "+1", "garbage"])
def test_classify_malformed(bad: str) -> None:
    r = classify(bad)
    assert r.is_valid is False
    assert r.e164 is None
    assert r.disposition is Disposition.INVALID_FORMAT


def test_disposition_values_match_spec() -> None:
    # Guard the exact enum vocabulary from PLAN.md §5.
    assert {d.value for d in Disposition} == {
        "invalid_format",
        "landline",
        "voip",
        "mobile_inactive",
        "mobile_active",
        "unknown",
    }

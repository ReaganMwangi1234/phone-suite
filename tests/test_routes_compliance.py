"""Tests for the compliance-data endpoints (api.routes_compliance)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core import config, twilio_client


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def test_record_and_query_consent(client: TestClient) -> None:
    number = "+15557770010"
    resp = client.post("/consent", json={"number": number, "basis": "prior_express"})
    assert resp.status_code == 200
    assert resp.json()["e164"] == number

    status = client.get(f"/consent/{number}")
    assert status.status_code == 200
    body = status.json()
    assert body["has_valid_consent"] is True
    assert len(body["records"]) >= 1


def test_consent_recorded_is_audited(client: TestClient) -> None:
    number = "+15557770011"
    client.post("/consent", json={"number": number})
    # Pass via params so the leading "+" is percent-encoded (not read as a space).
    audit = client.get("/audit", params={"target": number})
    assert audit.status_code == 200
    assert any(a["action"] == "consent_recorded" for a in audit.json())


def test_dnc_list(client: TestClient) -> None:
    number = "+15557770012"
    client.post("/dnc", json={"number": number, "reason": "test"})
    rows = client.get("/dnc").json()
    assert any(r["e164"] == number for r in rows)


def test_consent_unblocks_dial(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recording consent lets a non-allow-listed number pass the dial gate."""
    number = "+15557770013"  # unknown tz -> calling-window lenient
    monkeypatch.setattr(config.settings, "dial_allowlist", "")
    monkeypatch.setattr(config.settings, "public_base_url", "https://x.test")
    monkeypatch.setattr(config.settings, "twilio_caller_id", "+15559999999")
    twilio_client.reset_client()

    # Without consent -> blocked.
    blocked = client.post("/calls", json={"number": number})
    assert blocked.status_code == 403

    # Grant consent -> gate passes; fails later at Twilio creds (503), not 403.
    client.post("/consent", json={"number": number})
    allowed = client.post("/calls", json={"number": number})
    assert allowed.status_code == 503

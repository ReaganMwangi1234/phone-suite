"""Tests for the settings & status endpoints (api.routes_settings)."""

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


def test_status_shape(client: TestClient) -> None:
    body = client.get("/status").json()
    for key in (
        "twilio_configured",
        "calling_ready",
        "anthropic_configured",
        "require_consent",
        "allowed_calling_hours_local",
    ):
        assert key in body


def test_get_settings_masks_secrets(client: TestClient) -> None:
    body = client.get("/settings").json()
    # Secrets only ever surface as booleans, never values.
    assert "twilio_api_secret" not in body
    assert "twilio_api_secret_set" in body
    assert "allowed_calling_hours_local" in body


def test_update_settings_applies_and_masks(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Avoid writing the real runtime_settings.json during the test.
    monkeypatch.setattr("api.settings_store.save", lambda: None)

    resp = client.put(
        "/settings",
        json={
            "twilio_caller_id": "+15559990000",
            "allowed_calling_hours_local": "09:00-17:00",
            "twilio_api_secret": "supersecret",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["twilio_caller_id"] == "+15559990000"
    assert body["allowed_calling_hours_local"] == "09:00-17:00"
    assert body["twilio_api_secret_set"] is True  # stored, not echoed
    assert config.settings.twilio_caller_id == "+15559990000"


def test_cli_launch(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from api import routes_settings

    called = {}
    monkeypatch.setattr(routes_settings, "_open_cli_terminal", lambda: called.setdefault("x", True))
    resp = client.post("/cli/launch")
    assert resp.status_code == 200
    assert resp.json()["status"] == "launched"
    assert called.get("x") is True


def test_cli_launch_disabled(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config.settings, "enable_cli_launch", False)
    assert client.post("/cli/launch").status_code == 403


def test_test_endpoints_without_creds(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config.settings, "twilio_account_sid", "")
    monkeypatch.setattr(config.settings, "twilio_api_key", "")
    monkeypatch.setattr(config.settings, "twilio_api_secret", "")
    monkeypatch.setattr(config.settings, "anthropic_api_key", "")
    twilio_client.reset_client()

    twilio = client.post("/settings/test/twilio").json()
    anthropic = client.post("/settings/test/anthropic").json()
    assert twilio["ok"] is False
    assert anthropic["ok"] is False

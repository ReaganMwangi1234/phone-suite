"""Smoke tests for the P0 skeleton.

These confirm the monorepo wiring is sound: core/api/cli import, the CLI app is
defined, and the API healthcheck responds. Real feature tests arrive in later
phases (see PLAN.md §12).
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app as api_app
from cli.pn import app as cli_app
from core import __version__


def test_core_version() -> None:
    assert __version__ == "0.1.0"


def test_cli_app_exists() -> None:
    # The Typer app the `pn` console-script points at must be importable.
    assert cli_app is not None


def test_health_endpoint() -> None:
    client = TestClient(api_app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}

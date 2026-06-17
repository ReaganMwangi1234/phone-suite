"""Tests for the `pn` CLI (cli.pn) via Typer's CliRunner."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from cli import pn
from cli.pn import ApiError, app

runner = CliRunner()


def test_validate_single_mobile() -> None:
    result = runner.invoke(app, ["validate", "+14155552671"])
    assert result.exit_code == 0
    assert "+14155552671" in result.stdout
    assert "mobile_active" in result.stdout


def test_validate_malformed_is_graceful() -> None:
    result = runner.invoke(app, ["validate", "not-a-number"])
    assert result.exit_code == 0
    assert "invalid_format" in result.stdout


def test_validate_respects_region() -> None:
    result = runner.invoke(app, ["validate", "020 7946 0958", "--region", "GB"])
    assert result.exit_code == 0
    assert "+442079460958" in result.stdout
    assert "landline" in result.stdout


def _make_sample(path: Path) -> None:
    pd.DataFrame(
        {"phone": ["+14155552671", "+442079460958", "abc"], "name": ["a", "b", "c"]}
    ).to_excel(path, index=False)


def test_validate_file_writes_expected_dispositions(tmp_path: Path) -> None:
    sample = tmp_path / "sample.xlsx"
    out = tmp_path / "out.xlsx"
    _make_sample(sample)

    result = runner.invoke(app, ["validate-file", str(sample), "--out", str(out)])
    assert result.exit_code == 0
    assert out.exists()

    frame = pd.read_excel(out, dtype=str)
    assert frame["Disposition"].tolist() == [
        "mobile_active",
        "landline",
        "invalid_format",
    ]


def test_validate_file_missing_path() -> None:
    result = runner.invoke(app, ["validate-file", "no_such_file.xlsx"])
    assert result.exit_code == 1


def test_validate_file_unsupported_extension(tmp_path: Path) -> None:
    bad = tmp_path / "data.txt"
    bad.write_text("+14155552671", encoding="utf-8")
    result = runner.invoke(app, ["validate-file", str(bad)])
    assert result.exit_code == 1


def test_tier1_falls_back_to_offline(tmp_path: Path) -> None:
    sample = tmp_path / "s.xlsx"
    out = tmp_path / "o.xlsx"
    _make_sample(sample)

    result = runner.invoke(
        app, ["validate-file", str(sample), "--tier", "1", "--out", str(out)]
    )
    # Tier 1 stub is unavailable -> falls back, still succeeds with Tier 0.
    assert result.exit_code == 0
    assert out.exists()
    frame = pd.read_excel(out, dtype=str)
    assert frame["Disposition"].iloc[0] == "mobile_active"


def test_tier_out_of_range_rejected(tmp_path: Path) -> None:
    sample = tmp_path / "s.xlsx"
    _make_sample(sample)
    result = runner.invoke(app, ["validate-file", str(sample), "--tier", "5"])
    assert result.exit_code != 0


# --- calling / compliance commands (API mocked) ---------------------------


def test_call_command(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_post(path: str, body: dict[str, object]) -> dict[str, object]:
        captured["path"] = path
        captured["body"] = body
        return {"id": 7, "status": "dialing", "mode": "screen", "twilio_sid": "CA1"}

    monkeypatch.setattr(pn, "_post_json", fake_post)
    result = runner.invoke(app, ["call", "+14155552671", "--on-human", "connect"])
    assert result.exit_code == 0
    assert "dialing" in result.stdout
    assert captured["path"] == "/calls"
    assert captured["body"]["on_human_action"] == "connect"  # type: ignore[index]


def test_call_command_api_error_exits_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(path: str, body: dict[str, object]) -> dict[str, object]:
        raise ApiError("Could not reach the API")

    monkeypatch.setattr(pn, "_post_json", boom)
    result = runner.invoke(app, ["call", "+14155552671"])
    assert result.exit_code == 1


def test_calls_command_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pn,
        "_get_json",
        lambda path: [
            {"id": 1, "e164": "+14155552671", "mode": "screen", "status": "completed"}
        ],
    )
    result = runner.invoke(app, ["calls"])
    assert result.exit_code == 0
    assert "+14155552671" in result.stdout


def test_dnc_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pn, "_post_json", lambda path, body: {"status": "ok"})
    result = runner.invoke(app, ["dnc", "+14155552671"])
    assert result.exit_code == 0
    assert "DNC" in result.stdout


def test_consent_command(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        pn, "_post_json", lambda path, body: captured.update(body) or {"id": 1}
    )
    result = runner.invoke(app, ["consent", "+14155552671", "--basis", "prior_written"])
    assert result.exit_code == 0
    assert captured["basis"] == "prior_written"


def test_status_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pn,
        "_get_json",
        lambda path: {
            "twilio_configured": True,
            "calling_ready": False,
            "anthropic_configured": True,
            "require_consent": True,
            "allowed_calling_hours_local": "08:00-21:00",
            "dial_allowlist_count": 2,
        },
    )
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "Integration status" in result.stdout


def test_audit_command(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str] = {}

    def fake_get(path: str) -> list[dict[str, str]]:
        captured["path"] = path
        return [{"ts": "t", "action": "dial_blocked", "target_e164": "+1"}]

    monkeypatch.setattr(pn, "_get_json", fake_get)
    result = runner.invoke(app, ["audit", "--target", "+14155552671"])
    assert result.exit_code == 0
    assert "dial_blocked" in result.stdout
    assert "target=%2B14155552671" in captured["path"]  # "+" url-encoded


def test_transcript_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pn,
        "_get_json",
        lambda path: [{"speaker": "ai", "text": "Hello there."}],
    )
    result = runner.invoke(app, ["transcript", "5"])
    assert result.exit_code == 0
    assert "Hello there." in result.stdout


def test_dnc_list_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pn, "_get_json", lambda path: [{"e164": "+1", "reason": "x", "added_at": "t"}]
    )
    result = runner.invoke(app, ["dnc-list"])
    assert result.exit_code == 0


def test_guide_command() -> None:
    result = runner.invoke(app, ["guide"])
    assert result.exit_code == 0
    assert "phone-suite CLI" in result.stdout
    assert "pn validate" in result.stdout
    assert "pn call" in result.stdout

"""Settings & status endpoints — let the operator configure keys from the UI.

- GET  /settings            current config (secrets shown only as a "_set" flag)
- PUT  /settings            update config (applied live + persisted)
- GET  /status              which integrations are configured / call-ready
- POST /settings/test/twilio    verify Twilio credentials
- POST /settings/test/anthropic verify the Claude key
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException

from api import settings_store
from api.schemas import SettingsUpdate, SettingsView, StatusView, TestResult
from core.config import settings
from core.llm import LLMError, next_reply
from core.twilio_client import TwilioNotConfigured, get_client

router = APIRouter()
logger = logging.getLogger("phone_suite.settings")

_PROJECT_ROOT = Path(__file__).resolve().parents[1]


@router.get("/settings", response_model=SettingsView)
def get_settings_view() -> SettingsView:
    return SettingsView(**settings_store.current_public())


@router.put("/settings", response_model=SettingsView)
def update_settings(payload: SettingsUpdate) -> SettingsView:
    settings_store.apply_overrides(payload.model_dump(exclude_unset=True))
    logger.info("settings updated")
    return SettingsView(**settings_store.current_public())


@router.get("/status", response_model=StatusView)
def status() -> StatusView:
    has_creds = settings.has_twilio_auth()
    return StatusView(
        twilio_configured=has_creds,
        calling_ready=bool(
            has_creds and settings.twilio_caller_id and settings.public_base_url
        ),
        anthropic_configured=bool(settings.anthropic_api_key),
        require_consent=settings.require_consent,
        allowed_calling_hours_local=settings.allowed_calling_hours_local,
        dial_allowlist_count=len(settings.allowlist()),
    )


@router.post("/settings/test/twilio", response_model=TestResult)
def test_twilio() -> TestResult:
    try:
        client = get_client()
        account = client.api.v2010.accounts(settings.twilio_account_sid).fetch()
        return TestResult(ok=True, detail=f"Connected to Twilio: {account.friendly_name}")
    except TwilioNotConfigured as exc:
        return TestResult(ok=False, detail=str(exc))
    except Exception as exc:
        return TestResult(ok=False, detail=f"Twilio check failed: {exc}")


def _open_cli_terminal() -> None:
    """Open a new terminal running the `pn` CLI on the host.

    Uses the `pn` that lives next to the running Python (the venv's Scripts/bin),
    so it works whether or not `uv` is on the PATH — we just prepend that folder.
    """
    scripts = str(Path(sys.executable).parent)  # venv Scripts (Windows) / bin
    if sys.platform == "win32":
        ps = f"$env:Path = '{scripts};' + $env:Path; pn guide"
        subprocess.Popen(
            ["cmd", "/c", "start", "phone-suite CLI", "powershell", "-NoExit",
             "-Command", ps],
            cwd=str(_PROJECT_ROOT),
        )
    elif sys.platform == "darwin":
        cmd = f'cd \\"{_PROJECT_ROOT}\\" && PATH=\\"{scripts}:$PATH\\" pn guide'
        subprocess.Popen(
            ["osascript", "-e", f'tell app "Terminal" to do script "{cmd}"']
        )
    else:  # linux / other
        inner = f'cd "{_PROJECT_ROOT}"; PATH="{scripts}:$PATH" pn guide; exec bash'
        subprocess.Popen(["x-terminal-emulator", "-e", f"bash -lc '{inner}'"])


@router.post("/cli/launch")
def launch_cli() -> dict[str, str]:
    """Open the CLI in a new terminal window (local convenience)."""
    if not settings.enable_cli_launch:
        raise HTTPException(
            status_code=403,
            detail="CLI launch is disabled (set ENABLE_CLI_LAUNCH=true to enable).",
        )
    try:
        _open_cli_terminal()
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Could not launch a terminal: {exc}"
        ) from exc
    logger.info("cli launched")
    return {"status": "launched"}


@router.post("/settings/test/anthropic", response_model=TestResult)
def test_anthropic() -> TestResult:
    try:
        reply = next_reply(
            "Reply with the single word OK.",
            [{"role": "user", "content": "ping"}],
            max_tokens=5,
        )
        return TestResult(ok=True, detail=f"Claude responded: {reply[:60]}")
    except LLMError as exc:
        return TestResult(ok=False, detail=str(exc))
    except Exception as exc:
        return TestResult(ok=False, detail=f"Claude check failed: {exc}")

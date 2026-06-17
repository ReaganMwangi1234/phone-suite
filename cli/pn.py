"""Typer entry point for the `pn` CLI (PLAN.md §12, P2).

Commands:
  Validation (offline / local):
    pn validate <number>        one-row table: e164, line_type, carrier, disposition
    pn validate-file <path>     ingest a file, validate each number, write .xlsx
  Calling (via the API):
    pn call <number>            place a guarded outbound call
    pn calls                    list recent calls
    pn call-get <id>            show one call's status/outcome
    pn transcript <id>          print a call's stored transcript
  Compliance (via the API):
    pn consent <number>         record dialing consent
    pn consent-status <number>  show consent records for a number
    pn dnc <number>             add a number to the do-not-call list
    pn dnc-list                 list the do-not-call list
    pn audit                    show the compliance audit log
  Other:
    pn status                   show integration status (Twilio/Claude/calling)
    pn version                  print the version

Validation runs locally via `core`. The calling/compliance commands talk to the
running FastAPI backend (PHONE_SUITE_API_URL, default http://localhost:8000),
keeping one implementation behind the API and honouring its compliance gates.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import track
from rich.table import Table

from core import __version__
from core.ingest import read_numbers
from core.lookup import LookupNotConfigured, enrich
from core.models import Disposition, Result
from core.validation import classify

app = typer.Typer(
    name="pn",
    help="phone-suite CLI - phone validation and AI calling.",
    no_args_is_help=True,
)

console = Console()
err_console = Console(stderr=True)

# Disposition -> Rich style, for color-coded output.
_DISPOSITION_STYLE: dict[Disposition, str] = {
    Disposition.MOBILE_ACTIVE: "green",
    Disposition.MOBILE_INACTIVE: "yellow",
    Disposition.LANDLINE: "cyan",
    Disposition.VOIP: "magenta",
    Disposition.UNKNOWN: "dim",
    Disposition.INVALID_FORMAT: "red",
}


def _styled(disposition: Disposition) -> str:
    style = _DISPOSITION_STYLE.get(disposition, "white")
    return f"[{style}]{disposition.value}[/{style}]"


# --- API client (for calling / compliance commands) -----------------------


class ApiError(Exception):
    """The API request failed or was unreachable."""


def _api_base() -> str:
    return os.environ.get("PHONE_SUITE_API_URL", "http://localhost:8000").rstrip("/")


def _request(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    url = f"{_api_base()}{path}"
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - local API
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode()).get("detail", exc.reason)
        except Exception:
            detail = exc.reason
        raise ApiError(f"API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ApiError(
            f"Could not reach the API at {_api_base()} ({exc.reason}). "
            "Is it running? (uv run uvicorn api.main:app)"
        ) from exc


def _post_json(path: str, body: dict[str, Any]) -> Any:
    return _request("POST", path, body)


def _get_json(path: str) -> Any:
    return _request("GET", path)


def _validate_one(raw: str, tier: int, warned: dict[str, bool]) -> Result:
    """Classify offline, then apply Tier 1/2 enrichment if requested.

    Falls back to the offline result (warning once) when a paid tier is
    unavailable.
    """
    result = classify(raw)
    if tier > 0:
        try:
            result = enrich(result, tier)
        except LookupNotConfigured as exc:
            if not warned["shown"]:
                err_console.print(
                    f"[yellow]Tier {tier} unavailable:[/] {exc}\n"
                    "Falling back to offline Tier 0 results."
                )
                warned["shown"] = True
    return result


@app.callback()
def main() -> None:
    """phone-suite command line. Run a subcommand below."""


@app.command()
def version() -> None:
    """Print the phone-suite version."""
    typer.echo(f"phone-suite {__version__}")


@app.command()
def validate(
    number: str = typer.Argument(..., help="A phone number in any format."),
    region: str = typer.Option(
        "US", "--region", "-r", help="Default region for national-format numbers."
    ),
) -> None:
    """Validate a single number and print a one-row table."""
    result = classify(number, default_region=region)

    table = Table(title=f"Validation: {number}")
    table.add_column("E164")
    table.add_column("Line type")
    table.add_column("Carrier")
    table.add_column("Disposition")
    table.add_row(
        result.e164 or "-",
        result.line_type.value,
        result.carrier or "-",
        _styled(result.disposition),
    )
    console.print(table)


@app.command(name="validate-file")
def validate_file(
    path: Path = typer.Argument(..., help="Path to an .xlsx or .csv file."),
    tier: int = typer.Option(
        0, "--tier", "-t", min=0, max=2, help="Validation tier (0 offline, 1-2 Twilio)."
    ),
    out: Path = typer.Option(
        Path("results.xlsx"), "--out", "-o", help="Output .xlsx path."
    ),
) -> None:
    """Ingest a file, validate the first column, and write results to .xlsx."""
    if not path.exists():
        err_console.print(f"[red]Error:[/] file not found: {path}")
        raise typer.Exit(code=1)

    try:
        numbers = read_numbers(path)
    except ValueError as exc:
        err_console.print(f"[red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if not numbers:
        err_console.print(f"[yellow]No numbers found in {path}.[/]")
        raise typer.Exit(code=1)

    warned = {"shown": False}
    results: list[Result] = [
        _validate_one(raw, tier, warned)
        for raw in track(numbers, description=f"Validating {len(numbers)} numbers...")
    ]

    # Summary count per disposition.
    counts = Counter(r.disposition for r in results)
    summary = Table(title="Summary by disposition")
    summary.add_column("Disposition")
    summary.add_column("Count", justify="right")
    for disposition in Disposition:
        if counts.get(disposition):
            summary.add_row(_styled(disposition), str(counts[disposition]))
    summary.add_row("[bold]Total[/bold]", f"[bold]{len(results)}[/bold]")
    console.print(summary)

    # Lazy import keeps pandas/openpyxl out of the fast `validate` path.
    from core.export import write_results

    written = write_results(results, out)
    console.print(f"[green]Wrote[/] {len(results)} rows to {written}")


@app.command()
def call(
    number: str = typer.Argument(..., help="Number to call (must pass compliance gates)."),
    mode: str = typer.Option("screen", "--mode", "-m", help="screen | converse"),
    on_human: str = typer.Option(
        "hangup", "--on-human", help="screen mode: hangup | connect"
    ),
    system_prompt: str = typer.Option(
        None, "--system-prompt", help="Mode 2 system prompt."
    ),
    opening_line: str = typer.Option(None, "--opening-line", help="Mode 2 opener."),
) -> None:
    """Place a guarded outbound call through the API (PLAN.md §6)."""
    body: dict[str, Any] = {
        "number": number,
        "mode": mode,
        "on_human_action": on_human,
        "system_prompt": system_prompt,
        "opening_line": opening_line,
    }
    try:
        result = _post_json("/calls", body)
    except ApiError as exc:
        err_console.print(f"[red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title=f"Call to {number}")
    for col in ("ID", "Status", "Mode", "Twilio SID", "Outcome"):
        table.add_column(col)
    table.add_row(
        str(result.get("id", "-")),
        result.get("status") or "-",
        result.get("mode") or "-",
        result.get("twilio_sid") or "-",
        result.get("outcome") or "-",
    )
    console.print(table)
    console.print(
        f"[dim]Watch live status: ws {_api_base().replace('http', 'ws')}"
        f"/ws/calls/{result.get('id')}[/dim]"
    )


@app.command()
def calls(limit: int = typer.Option(20, "--limit", "-n", min=1, max=200)) -> None:
    """List recent calls."""
    try:
        rows = _get_json(f"/calls?limit={limit}")
    except ApiError as exc:
        err_console.print(f"[red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if not rows:
        console.print("[dim]No calls yet.[/dim]")
        return
    table = Table(title="Recent calls")
    for col in ("ID", "Number", "Mode", "Status", "Answered by", "Disposition"):
        table.add_column(col)
    for r in rows:
        table.add_row(
            str(r.get("id", "-")),
            r.get("e164") or "-",
            r.get("mode") or "-",
            r.get("status") or "-",
            r.get("answered_by") or "-",
            r.get("outcome") or "-",
        )
    console.print(table)


@app.command()
def dnc(
    number: str = typer.Argument(..., help="Number to add to the do-not-call list."),
    reason: str = typer.Option("manual", "--reason", "-r"),
) -> None:
    """Add a number to the do-not-call (DNC) list."""
    try:
        _post_json("/dnc", {"number": number, "reason": reason})
    except ApiError as exc:
        err_console.print(f"[red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Added[/] {number} to the DNC list.")


@app.command()
def consent(
    number: str = typer.Argument(..., help="Number to record dialing consent for."),
    basis: str = typer.Option("prior_express", "--basis", "-b"),
    source: str = typer.Option(None, "--source", "-s"),
) -> None:
    """Record dialing consent so the compliance gate allows this number."""
    body: dict[str, Any] = {"number": number, "basis": basis, "source": source}
    try:
        _post_json("/consent", body)
    except ApiError as exc:
        err_console.print(f"[red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Recorded[/] {basis} consent for {number}.")


def _get_or_exit(path: str) -> Any:
    try:
        return _get_json(path)
    except ApiError as exc:
        err_console.print(f"[red]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


@app.command()
def status() -> None:
    """Show which integrations are configured (Twilio, Claude, calling)."""
    s = _get_or_exit("/status")
    table = Table(title="Integration status")
    table.add_column("Check")
    table.add_column("Value")
    table.add_row("Twilio configured", "yes" if s.get("twilio_configured") else "no")
    table.add_row("Calling ready", "yes" if s.get("calling_ready") else "no")
    table.add_row("Claude configured", "yes" if s.get("anthropic_configured") else "no")
    table.add_row("Require consent", str(s.get("require_consent")))
    table.add_row("Calling hours", str(s.get("allowed_calling_hours_local")))
    table.add_row("Allow-list size", str(s.get("dial_allowlist_count")))
    console.print(table)


@app.command(name="consent-status")
def consent_status(number: str = typer.Argument(..., help="Number to check.")) -> None:
    """Show consent records for a number."""
    data = _get_or_exit(f"/consent/{number}")
    valid = "[green]yes[/]" if data.get("has_valid_consent") else "[red]no[/]"
    console.print(f"{number}: valid consent = {valid}")
    for rec in data.get("records", []):
        console.print(
            f"  - {rec.get('basis')} (captured {rec.get('captured_at')}, "
            f"expires {rec.get('expires_at') or 'never'})"
        )


@app.command(name="dnc-list")
def dnc_list(limit: int = typer.Option(50, "--limit", "-n", min=1, max=500)) -> None:
    """List numbers on the do-not-call list."""
    rows = _get_or_exit(f"/dnc?limit={limit}")
    if not rows:
        console.print("[dim]DNC list is empty.[/dim]")
        return
    table = Table(title="Do-not-call list")
    table.add_column("Number")
    table.add_column("Reason")
    table.add_column("Added")
    for r in rows:
        table.add_row(r.get("e164") or "-", r.get("reason") or "-", r.get("added_at") or "-")
    console.print(table)


@app.command()
def audit(
    limit: int = typer.Option(20, "--limit", "-n", min=1, max=500),
    target: str = typer.Option(None, "--target", "-t", help="Filter by phone number."),
) -> None:
    """Show the compliance audit log (dials, consent checks, blocks, opt-outs)."""
    query: dict[str, Any] = {"limit": limit}
    if target:
        query["target"] = target
    rows = _get_or_exit(f"/audit?{urllib.parse.urlencode(query)}")
    table = Table(title="Audit log")
    table.add_column("When")
    table.add_column("Action")
    table.add_column("Number")
    for r in rows:
        table.add_row(r.get("ts") or "-", r.get("action") or "-", r.get("target_e164") or "-")
    console.print(table)


@app.command(name="call-get")
def call_get(call_id: int = typer.Argument(..., help="Call id.")) -> None:
    """Show a single call's status and outcome."""
    c = _get_or_exit(f"/calls/{call_id}")
    table = Table(title=f"Call #{call_id}")
    for key in ("status", "e164", "mode", "answered_by", "outcome", "twilio_sid", "error"):
        table.add_row(key, str(c.get(key) or "-"))
    console.print(table)


@app.command()
def transcript(call_id: int = typer.Argument(..., help="Call id.")) -> None:
    """Print a call's stored transcript."""
    turns = _get_or_exit(f"/calls/{call_id}/transcript")
    if not turns:
        console.print("[dim]No stored transcript (recording consent may be off).[/dim]")
        return
    for t in turns:
        console.print(f"[bold]{t.get('speaker')}:[/] {t.get('text')}")


_GUIDE: list[tuple[str, list[tuple[str, str, str]]]] = [
    (
        "Validation - offline & free (no backend needed)",
        [
            ("validate <number>", "Check one number", "pn validate +14155552671"),
            (
                "validate-file <path>",
                "Bulk-validate a spreadsheet -> .xlsx",
                "pn validate-file leads.xlsx --out out.xlsx --tier 1",
            ),
        ],
    ),
    (
        "Calling - needs the backend running",
        [
            (
                "call <number>",
                "Place a guarded outbound call",
                "pn call +14155552671 --mode screen --on-human hangup",
            ),
            ("calls", "List recent calls", "pn calls -n 20"),
            ("call-get <id>", "Show one call's status/outcome", "pn call-get 7"),
            ("transcript <id>", "Print a call's transcript", "pn transcript 7"),
        ],
    ),
    (
        "Compliance - needs the backend running",
        [
            (
                "consent <number>",
                "Record dialing consent",
                "pn consent +14155552671 --basis prior_express",
            ),
            (
                "consent-status <number>",
                "Check consent for a number",
                "pn consent-status +14155552671",
            ),
            ("dnc <number>", "Add to the do-not-call list", "pn dnc +14155550123"),
            ("dnc-list", "List the do-not-call list", "pn dnc-list"),
            ("audit", "Compliance audit log", "pn audit --target +14155552671"),
        ],
    ),
    (
        "Other",
        [
            ("status", "Integration status (Twilio/Claude)", "pn status"),
            ("guide", "Show this guide", "pn guide"),
            ("version", "Print the version", "pn version"),
        ],
    ),
]


@app.command()
def guide() -> None:
    """Show every command with an example (colorful overview)."""
    console.print(
        Panel.fit(
            "[bold magenta]phone-suite CLI[/]  ([cyan]pn[/])\n"
            "[dim]Validate numbers, place AI calls, manage compliance[/]",
            border_style="magenta",
        )
    )
    for group, rows in _GUIDE:
        table = Table(
            title=f"[bold]{group}[/]",
            title_justify="left",
            border_style="bright_black",
            header_style="bold white",
            expand=True,
        )
        table.add_column("Command", style="bold cyan", no_wrap=True)
        table.add_column("What it does", style="white")
        table.add_column("Example", style="green")
        for cmd, desc, example in rows:
            table.add_row(f"pn {cmd}", desc, example)
        console.print(table)
    api = os.environ.get("PHONE_SUITE_API_URL", "http://localhost:8000")
    console.print(
        f"[dim]Calling/compliance commands use the API at [cyan]{api}[/] — start "
        "the backend first. Add [bold]--help[/] to any command for its options.[/]"
    )


if __name__ == "__main__":
    app()

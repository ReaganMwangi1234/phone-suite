"""Write validation Results to an .xlsx file, including the Disposition column.

Mirrors the ingest contract: one row per validated number, with the shared
disposition vocabulary in the `Disposition` column (PLAN.md §5).
"""

from __future__ import annotations

import io
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from core.models import Result

# Column order for the exported sheet.
COLUMNS = ["Input", "E164", "Valid", "Region", "LineType", "Carrier", "Disposition"]


def results_to_rows(results: Iterable[Result]) -> list[dict[str, object]]:
    """Flatten Results into row dicts keyed by the export columns."""
    return [
        {
            "Input": r.raw,
            "E164": r.e164 or "",
            "Valid": r.is_valid,
            "Region": r.region or "",
            "LineType": r.line_type.value,
            "Carrier": r.carrier or "",
            "Disposition": r.disposition.value,
        }
        for r in results
    ]


def _frame(results: Iterable[Result]) -> pd.DataFrame:
    return pd.DataFrame(results_to_rows(results), columns=COLUMNS)


# TODO(scale): Zoho write-back — instead of (or alongside) exporting to .xlsx,
# push each Result's disposition to the contact's `phone_status` field via the
# Zoho CRM API, replacing the manual CSV/Excel round-trip.
def write_results(results: Iterable[Result], path: str | Path) -> Path:
    """Write `results` to an .xlsx at `path` and return the path."""
    out = Path(path)
    _frame(results).to_excel(out, index=False)
    return out


def write_results_to_buffer(results: Iterable[Result]) -> io.BytesIO:
    """Write `results` to an in-memory .xlsx buffer (for streaming responses)."""
    buffer = io.BytesIO()
    _frame(results).to_excel(buffer, index=False)
    buffer.seek(0)
    return buffer

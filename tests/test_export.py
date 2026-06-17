"""Tests for core.export.write_results — round-trips through ingest/pandas."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.export import COLUMNS, write_results
from core.validation import classify


def test_write_results_creates_xlsx_with_disposition(tmp_path: Path) -> None:
    results = [classify(n) for n in ["+14155552671", "+442079460958", "abc"]]
    out = write_results(results, tmp_path / "out.xlsx")
    assert out.exists()

    frame = pd.read_excel(out, dtype=str)
    assert list(frame.columns) == COLUMNS
    assert len(frame) == 3

    # Disposition column carries the shared vocabulary, in input order.
    assert frame["Disposition"].tolist() == [
        "mobile_active",
        "landline",
        "invalid_format",
    ]
    # Malformed input has a blank E164 cell.
    assert pd.isna(frame["E164"].iloc[2]) or frame["E164"].iloc[2] == ""


def test_write_results_empty(tmp_path: Path) -> None:
    out = write_results([], tmp_path / "empty.xlsx")
    frame = pd.read_excel(out)
    assert list(frame.columns) == COLUMNS
    assert len(frame) == 0

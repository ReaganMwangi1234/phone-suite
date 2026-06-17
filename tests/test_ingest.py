"""Tests for core.ingest.read_numbers (first column, header skipped)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from core.ingest import read_numbers


def _write_csv(path: Path, rows: list[list[str]]) -> None:
    path.write_text("\n".join(",".join(r) for r in rows), encoding="utf-8")


def test_read_csv_first_column_skips_header(tmp_path: Path) -> None:
    csv = tmp_path / "numbers.csv"
    _write_csv(
        csv,
        [
            ["phone", "name"],
            ["+14155552671", "Alice"],
            ["(415) 555-2671", "Bob"],
            ["+442079460958", "Carol"],
        ],
    )
    assert read_numbers(csv) == ["+14155552671", "(415) 555-2671", "+442079460958"]


def test_read_csv_ignores_other_columns(tmp_path: Path) -> None:
    csv = tmp_path / "two_col.csv"
    _write_csv(csv, [["number", "extra"], ["+14155552671", "ignored"]])
    assert read_numbers(csv) == ["+14155552671"]


def test_read_csv_skips_blank_cells(tmp_path: Path) -> None:
    csv = tmp_path / "blanks.csv"
    _write_csv(
        csv,
        [["phone", "x"], ["+14155552671", "a"], [",b"], ["+18005551212", "c"]],
    )
    # The middle row has an empty first cell -> dropped.
    assert read_numbers(csv) == ["+14155552671", "+18005551212"]


def test_read_xlsx_first_column_skips_header(tmp_path: Path) -> None:
    xlsx = tmp_path / "numbers.xlsx"
    pd.DataFrame(
        {"phone": ["+14155552671", "+442079460958"], "note": ["x", "y"]}
    ).to_excel(xlsx, index=False)
    assert read_numbers(xlsx) == ["+14155552671", "+442079460958"]


def test_read_preserves_long_numbers_as_strings(tmp_path: Path) -> None:
    # Guard against float/scientific coercion of long numeric values.
    xlsx = tmp_path / "long.xlsx"
    pd.DataFrame({"phone": ["14155552671"]}).to_excel(xlsx, index=False)
    assert read_numbers(xlsx) == ["14155552671"]


def test_unsupported_extension_raises(tmp_path: Path) -> None:
    bad = tmp_path / "data.txt"
    bad.write_text("+14155552671", encoding="utf-8")
    with pytest.raises(ValueError):
        read_numbers(bad)

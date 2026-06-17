"""Read phone numbers from an .xlsx or .csv file (or uploaded bytes).

Takes the FIRST column only, skips the header row, and returns a clean list of
non-empty string values. See PLAN.md §5 — the importer ignores everything but
the first column so users can drop in arbitrary spreadsheets.
"""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

_CSV_SUFFIXES = {".csv"}
_EXCEL_SUFFIXES = {".xlsx", ".xls"}
_SUPPORTED = sorted(_CSV_SUFFIXES | _EXCEL_SUFFIXES)


def _read_frame(source: str | Path | io.BytesIO, suffix: str) -> pd.DataFrame:
    # header=0 treats the first row as the header, so it is skipped from data.
    # dtype=str keeps long numbers from being coerced to floats / scientific.
    if suffix in _CSV_SUFFIXES:
        return pd.read_csv(source, header=0, dtype=str)
    if suffix in _EXCEL_SUFFIXES:
        return pd.read_excel(source, header=0, dtype=str)
    raise ValueError(f"Unsupported file type {suffix!r}; expected one of {_SUPPORTED}")


def _first_column(frame: pd.DataFrame) -> list[str]:
    if frame.shape[1] == 0:
        return []
    numbers: list[str] = []
    for value in frame.iloc[:, 0]:
        if pd.isna(value):
            continue
        text = str(value).strip()
        if text:
            numbers.append(text)
    return numbers


def read_numbers(path: str | Path) -> list[str]:
    """Return the first column of the file at `path` (header skipped)."""
    p = Path(path)
    return _first_column(_read_frame(p, p.suffix.lower()))


def read_numbers_from_bytes(data: bytes, filename: str) -> list[str]:
    """Return the first column of an uploaded file given its raw bytes + name."""
    suffix = Path(filename).suffix.lower()
    return _first_column(_read_frame(io.BytesIO(data), suffix))

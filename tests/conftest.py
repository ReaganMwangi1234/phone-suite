"""Shared test setup.

Point DATABASE_URL at a throwaway sqlite file *before* any api/core module
imports settings, so tests never touch the real ./phone.db.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

_test_db = Path(tempfile.mkdtemp(prefix="phone_suite_test_")) / "test.db"
os.environ["DATABASE_URL"] = "sqlite:///" + _test_db.as_posix()


@pytest.fixture(scope="session", autouse=True)
def _create_tables() -> Iterator[None]:
    """Create all tables once, so DB tests don't depend on the API lifespan."""
    from api.db import init_db

    init_db()
    yield

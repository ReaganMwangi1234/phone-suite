"""Tests for the FastAPI backend (api.main).

Covers the offline path the acceptance guarantees without creds: /health,
POST /validate (mobile + landline), batch upload + persistence + /export.
The Tier 1 path returns 503 without Twilio creds.
"""

from __future__ import annotations

import io
from collections.abc import Iterator

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.db import Contact, SessionLocal
from api.main import app

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def client() -> Iterator[TestClient]:
    # The context manager runs the lifespan (init_db) on the test database.
    with TestClient(app) as test_client:
        yield test_client


def _sample_xlsx() -> bytes:
    buffer = io.BytesIO()
    pd.DataFrame(
        {"phone": ["+14155552671", "+442079460958", "abc"], "name": ["a", "b", "c"]}
    ).to_excel(buffer, index=False)
    return buffer.getvalue()


def test_health(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_validate_mobile_offline(client: TestClient) -> None:
    resp = client.post("/validate", json={"number": "+14155552671", "tier": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["e164"] == "+14155552671"
    assert body["is_valid"] is True
    assert body["line_type"] == "mobile"
    assert body["disposition"] == "mobile_active"


def test_validate_landline_offline(client: TestClient) -> None:
    resp = client.post("/validate", json={"number": "+442079460958", "tier": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["region"] == "GB"
    assert body["line_type"] == "fixed_line"
    assert body["disposition"] == "landline"


def test_validate_persists_contact(client: TestClient) -> None:
    client.post("/validate", json={"number": "+14155552671", "tier": 0})
    with SessionLocal() as db:
        rows = db.query(Contact).filter(Contact.e164 == "+14155552671").all()
    assert any(r.disposition == "mobile_active" for r in rows)


def test_validate_tier1_without_creds_returns_503(client: TestClient) -> None:
    resp = client.post("/validate", json={"number": "+14155552671", "tier": 1})
    assert resp.status_code == 503


def test_batch_upload_and_export(client: TestClient) -> None:
    resp = client.post(
        "/validate/batch",
        files={"file": ("sample.xlsx", _sample_xlsx(), _XLSX_MEDIA_TYPE)},
        data={"tier": "0"},
    )
    assert resp.status_code == 200
    body = resp.json()
    batch_id = body["batch_id"]
    assert body["count"] == 3
    dispositions = [r["disposition"] for r in body["results"]]
    assert dispositions == ["mobile_active", "landline", "invalid_format"]

    # Contacts persisted under the batch id.
    with SessionLocal() as db:
        persisted = db.query(Contact).filter(Contact.batch_id == batch_id).count()
    assert persisted == 3

    # Export streams a valid xlsx that round-trips through pandas.
    export = client.get(f"/export/{batch_id}")
    assert export.status_code == 200
    assert export.headers["content-type"] == _XLSX_MEDIA_TYPE
    frame = pd.read_excel(io.BytesIO(export.content), dtype=str)
    assert frame["Disposition"].tolist() == [
        "mobile_active",
        "landline",
        "invalid_format",
    ]


def test_export_unknown_batch_404(client: TestClient) -> None:
    resp = client.get("/export/does-not-exist")
    assert resp.status_code == 404


def test_batch_too_large_413(client: TestClient) -> None:
    from api.routes_validate import MAX_BATCH_NUMBERS

    rows = "phone\n" + "\n".join(["+14155552671"] * (MAX_BATCH_NUMBERS + 1))
    resp = client.post(
        "/validate/batch",
        files={"file": ("big.csv", rows.encode(), "text/csv")},
        data={"tier": "0"},
    )
    assert resp.status_code == 413


def test_batch_bad_extension_400(client: TestClient) -> None:
    resp = client.post(
        "/validate/batch",
        files={"file": ("data.txt", b"+14155552671", "text/plain")},
        data={"tier": "0"},
    )
    assert resp.status_code == 400

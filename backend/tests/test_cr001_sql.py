"""Real SQL regression tests, hard-pinned to the isolated CR-001 database."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_CR001_SQL") != "1", reason="Dedicated CR-001 SQL environment required"
)
SCHEMA = "MEDICAID_PROVIDER_DEMOGRAPHICS_V1"
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def api(monkeypatch):
    assert os.environ.get("DB_NAME") == "agent_parser_cr001_test"
    monkeypatch.setenv("LOCAL_ONLY", "true")
    from tests.cr001_browser import create_browser_app

    with TestClient(create_browser_app()) as client:
        yield client


def upload(api, content=b"NPI,First Name\n0123456789,Asha\n", name=None):
    response = api.post(
        "/api/files",
        files={"file": (name or f"cr001_{uuid4().hex}.csv", content)},
        data={"output_schema_id": SCHEMA},
    )
    assert response.status_code == 201, response.text
    file = response.json()
    sheet = file["sheets"][0]["source_sheet_id"]
    return file, f"/api/files/{file['source_file_id']}/sheets/{sheet}"


def extract(api, url, row=0, revision=0, confirm=False):
    return api.post(
        url + "/extract",
        json={"header_row": row, "expected_revision": revision, "confirm_reextraction": confirm},
    )


def test_pending_gate_then_current_revision_and_same_filename(api):
    name = f"same_{uuid4().hex}.csv"
    file, url = upload(api, name=name)
    other, _ = upload(api, name=name)
    assert file["source_file_id"] != other["source_file_id"]
    assert file["extraction"]["state"] == "pending"
    for suffix in ["mapping", "mapping/export"]:
        assert api.get(url + "/" + suffix).status_code == 409
    for suffix in ["memory/resolve", "semantic/retrieve"]:
        assert api.post(url + "/" + suffix).status_code == 409
    result = extract(api, url)
    assert result.status_code == 200, result.text
    assert result.json()["extraction"]["mapping_enabled"]
    assert api.get(url + "/mapping?expected_revision=1").status_code == 200
    assert api.get(url + "/mapping?expected_revision=2").status_code == 409
    assert api.get(url + "/mapping?expected_header_row=2").status_code == 409
    assert api.post(url + "/semantic/retrieve?expected_revision=2").status_code == 409
    file = api.get(f"/api/files/{file['source_file_id']}").json()
    assert file["extraction"]["header_count"] == 2
    listing = api.get("/api/files", params={"output_schema_id": SCHEMA}).json()
    assert (
        next(x for x in listing if x["source_file_id"] == file["source_file_id"])["extraction"][
            "state"
        ]
        == "extracted"
    )
    assert not any(
        x["source_file_id"] == file["source_file_id"]
        for x in api.get("/api/files?output_schema_id=").json()
    )


def test_reextraction_preserves_decisions_and_history(api):
    file, url = upload(api, b"NPI,First Name\n0123456789,Asha\n\n")
    response = extract(api, url)
    header = response.json()["headers"][0]
    proposal = {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": "medicaid.v1.provider_npi",
        "lob_target_id": "medicaid.v1.NPI",
        "status": "approved",
        "revision_number": 0,
    }
    response = api.put(url + "/mapping?expected_revision=1", json={"decisions": [proposal]})
    assert response.status_code == 200, response.text
    decision = response.json()["decisions"][0]
    assert decision["status"] == "approved"
    assert extract(api, url, revision=1).status_code == 409
    assert extract(api, url, revision=1, confirm=True).status_code == 200
    assert api.get(url + "/mapping?expected_revision=1").status_code == 409
    assert extract(api, url, revision=1, confirm=True).status_code == 409
    current = api.get(url + "/mapping?expected_revision=2").json()
    assert current["decisions"] == []
    assert current["headers"][0]["source_header_id"] != header["source_header_id"]
    history = api.get("/api/mapping-history/" + decision["mapping_decision_id"])
    assert history.status_code == 200
    assert history.json()["status"] == "approved" and not history.json()["source_header_active"]
    events = api.get("/api/mapping-history/" + decision["mapping_decision_id"] + "/events").json()
    assert events["items"]
    with open_connection(load_settings()) as c:
        assert c.execute("SELECT DB_NAME()").fetchone()[0] == "agent_parser_cr001_test"
        assert (
            c.execute(
                "SELECT COUNT(*) FROM agent_mapper.source_headers WHERE source_header_id=?",
                header["source_header_id"],
            ).fetchone()[0]
            == 1
        )


def test_retryable_bad_row_preserves_previous_extraction(api):
    file, url = upload(api, b"NPI,First Name\n0123456789,Asha\n,\n")
    assert extract(api, url).status_code == 200
    assert extract(api, url, row=2, revision=1).status_code == 422
    current = api.get(f"/api/files/{file['source_file_id']}").json()["extraction"]
    assert current["mapping_enabled"] and current["revision"] == 1


def test_mapping_reject_does_not_reject_file(api):
    file, url = upload(api, b"NPI\n0123456789\n")
    header = extract(api, url).json()["headers"][0]
    response = api.put(
        url + "/mapping",
        json={
            "decisions": [
                {
                    "source_header_id": header["source_header_id"],
                    "standardized_col_id": "medicaid.v1.provider_npi",
                    "lob_target_id": "medicaid.v1.NPI",
                    "status": "rejected",
                    "revision_number": 0,
                }
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert (
        api.get(f"/api/files/{file['source_file_id']}").json()["extraction"]["state"] == "extracted"
    )


def test_multisheet_selection_preserves_independent_extractions(api):
    file, _ = upload(
        api, (FIXTURES / "multiple_sheets.xlsx").read_bytes(), f"cr001_{uuid4().hex}.xlsx"
    )
    a, b = file["sheets"][:2]
    first = f"/api/files/{file['source_file_id']}/sheets/{a['source_sheet_id']}"
    second = f"/api/files/{file['source_file_id']}/sheets/{b['source_sheet_id']}"
    assert extract(api, first).status_code == 200
    assert api.get(second + "/mapping").status_code == 409
    assert extract(api, second, row=3).status_code == 200
    assert api.get(first + "/mapping").status_code == 200
    assert api.get(second + "/mapping").status_code == 200
    assert (
        api.get(second.replace(file["source_file_id"], str(uuid4())) + "/mapping").status_code
        == 404
    )


@pytest.mark.parametrize(
    "name,content",
    [("empty.csv", b""), ("bad.xls", b"bad"), ("bad.xlsx", b"bad"), ("binary.csv", b"\x00bad")],
)
def test_invalid_upload_has_no_fake_persistence(api, name, content):
    before = len(api.get("/api/files?limit=100").json())
    response = api.post("/api/files", files={"file": (name, content)})
    assert response.status_code in {413, 422}
    assert len(api.get("/api/files?limit=100").json()) == before

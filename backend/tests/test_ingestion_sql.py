"""Opt-in SQL integration for Phase 2; synthetic extraction history is retained."""

import hashlib
import os
from pathlib import Path
from uuid import uuid4

import pyodbc
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection
from app.db.source_headers import get_source_headers, replace_source_headers
from app.extraction.headers import extract_headers
from app.ingestion_config import load_ingestion_settings
from app.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


@pytest.fixture
def api(tmp_path):
    identifiers = []
    settings = {**load_ingestion_settings({}), "storage_dir": tmp_path / "uploads"}
    with TestClient(create_app(ingestion_settings=settings)) as client:

        def upload(name):
            content = (FIXTURES / name).read_bytes()
            response = client.post("/api/files", files={"file": (f"phase2_test_{name}", content)})
            assert response.status_code == 201, response.text
            metadata = response.json()
            identifiers.append(metadata["source_file_id"])
            return metadata

        # Retain extraction fingerprints and historical revision evidence.
        yield client, upload, settings


def test_real_upload_preview_extract_reopen_and_sheet_change(api):
    client, upload, settings = api
    file = upload("multiple_sheets.xlsx")
    assert (
        file["file_hash"]
        == hashlib.sha256((FIXTURES / "multiple_sheets.xlsx").read_bytes()).hexdigest()
    )
    assert [sheet["sheet_name"] for sheet in file["sheets"]] == ["Overview", "Roster", "Empty"]
    file_url = f"/api/files/{file['source_file_id']}"
    sheet = next(sheet for sheet in file["sheets"] if sheet["sheet_name"] == "Roster")
    url = f"{file_url}/sheets/{sheet['source_sheet_id']}"
    response = client.get(f"{url}/preview")
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["suggested_header_row"] == 3
    assert len(preview["rows"]) <= 9
    assert preview["rows"][1]["values"] == [""] * 5
    assert client.get(f"{url}/headers").json() == []
    response = client.post(f"{url}/extract", json={"header_row": 3})
    assert response.status_code == 200, response.text
    headers = response.json()["headers"]
    assert [header["raw_header"] for header in headers] == [
        " Name ",
        "Address",
        "Address",
        "",
        "DOB",
    ]
    assert headers[0]["normalized_header"] == "name"
    assert len({header["source_header_id"] for header in headers}) == 5
    assert headers[3]["sample_values"][0] == "x" * 100
    assert len(headers[0]["sample_values"]) == 5
    assert headers[2]["neighbor_headers"] == {"left": "Address", "right": ""}
    assert client.get(f"{url}/headers").json() == headers
    reopened = client.get(file_url).json()
    assert reopened["status"] == "parsed"
    assert (
        next(sheet for sheet in reopened["sheets"] if sheet["is_selected"])["selected_header_row"]
        == 3
    )
    # Header-row override creates a new active revision, preserving earlier headers.
    response = client.post(f"{url}/extract", json={"header_row": 4})
    assert response.status_code == 200 and len(response.json()["headers"]) == 5
    assert response.json()["headers"][0]["raw_header"] == "Synthetic Person 0"
    assert response.json()["headers"][0]["source_header_id"] != headers[0]["source_header_id"]
    # Each sheet retains its own active extraction; selection changes transactionally.
    overview = file["sheets"][0]
    other = f"{file_url}/sheets/{overview['source_sheet_id']}"
    assert client.post(f"{other}/extract", json={"header_row": 0}).status_code == 200
    assert len(client.get(f"{url}/headers").json()) == 5
    reopened = client.get(file_url).json()
    selected = [sheet for sheet in reopened["sheets"] if sheet["is_selected"]]
    assert len(selected) == 1 and selected[0]["sheet_name"] == "Overview"
    assert len(list(settings["storage_dir"].glob("*.xlsx"))) == 1


def test_csv_happy_path_and_input_bounds(api):
    client, upload, _ = api
    file = upload("simple.csv")
    assert len(file["sheets"]) == 1 and file["sheets"][0]["sheet_name"] == "CSV"
    url = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
    assert client.get(f"{url}/preview").json()["suggested_header_row"] == 0
    response = client.post(f"{url}/extract", json={"header_row": 0})
    assert response.status_code == 200, response.text
    assert [header["inferred_data_type"] for header in response.json()["headers"]] == [
        "string",
        "integer",
        "boolean",
    ]
    for row in [-1, "0", True, 10000]:
        assert client.post(f"{url}/extract", json={"header_row": row}).status_code == 422
    assert client.get(f"{url}/preview?row=10000").status_code == 422
    assert client.get(f"/api/files/{uuid4()}").status_code == 404
    assert (
        client.get(f"/api/files/{file['source_file_id']}/sheets/{uuid4()}/headers").status_code
        == 404
    )


def test_failed_reextraction_preserves_rows_and_selection(api):
    client, upload, _ = api
    file = upload("multiple_sheets.xlsx")
    sheet_id = file["sheets"][1]["source_sheet_id"]
    url = f"/api/files/{file['source_file_id']}/sheets/{sheet_id}"
    prior = client.post(f"{url}/extract", json={"header_row": 3}).json()["headers"]
    assert client.post(f"{url}/extract", json={"header_row": 1}).status_code == 422
    assert client.get(f"{url}/headers").json() == prior
    invalid_headers = extract_headers([["A", "B"], [1, 2]], 0, sheet_id)
    invalid_headers[1]["column_index"] = 0  # Force a real unique-constraint failure after deletion.
    with open_connection(load_settings()) as connection:
        with pytest.raises(pyodbc.Error):
            replace_source_headers(
                connection, file["source_file_id"], sheet_id, 0, "confident", invalid_headers
            )
        assert [header["raw_header"] for header in get_source_headers(connection, sheet_id)] == [
            " Name ",
            "Address",
            "Address",
            "",
            "DOB",
        ]
    assert client.get(f"{url}/headers").json() == prior
    selected = next(
        sheet
        for sheet in client.get(f"/api/files/{file['source_file_id']}").json()["sheets"]
        if sheet["is_selected"]
    )
    assert selected["selected_header_row"] == 3


def test_empty_sheets_no_candidate_and_missing_stored_file(api):
    client, upload, settings = api
    blank = upload("blank.csv")
    url = f"/api/files/{blank['source_file_id']}/sheets/{blank['sheets'][0]['source_sheet_id']}"
    assert client.get(f"{url}/preview").json()["detection_status"] == "no_candidate"
    assert client.post(f"{url}/extract", json={"header_row": 0}).status_code == 422
    file = upload("multiple_sheets.xlsx")
    sheet = next(sheet for sheet in file["sheets"] if sheet["sheet_name"] == "Empty")
    url = f"/api/files/{file['source_file_id']}/sheets/{sheet['source_sheet_id']}"
    assert client.get(f"{url}/preview").json()["rows"] == []
    (settings["storage_dir"] / file["stored_filename"]).unlink()
    assert client.get(f"{url}/preview").status_code == 503


def test_schema_foreign_keys_and_no_mapping_tables():
    with open_connection(load_settings()) as connection:
        tables = {
            row[0]
            for row in connection.execute("""
            SELECT t.name FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id
            WHERE s.name='agent_mapper'
        """).fetchall()
        }
        assert tables == {
            "applied_scripts",
            "canonical_columns",
            "lob_targets",
            "source_files",
            "source_sheets",
            "source_headers",
            "mapping_decisions",
            "canonical_aliases",
            "canonical_lob_applicability",
            "catalogue_versions",
            "audit_events",
            "structure_fingerprints",
            "approved_mapping_memory",
            "tier3_mapping_staging",
            "tier3_mapping_registry",
            "semantic_index_versions",
            "canonical_embeddings",
            "mapping_policy_versions",
            "output_schemas",
            "canonical_transformation_rules",
            "sheet_workflows",
            "header_confirmations",
            "sheet_mapping_runs",
            "model_call_captures",
        }
        with pytest.raises(pyodbc.Error):
            connection.execute(
                """
                INSERT INTO agent_mapper.source_sheets
                (source_sheet_id, source_file_id, sheet_name, sheet_index)
                VALUES (?, ?, 'Synthetic orphan', 0)
            """,
                str(uuid4()),
                str(uuid4()),
            )
        connection.rollback()
        with pytest.raises(pyodbc.Error):
            connection.execute(
                """
                INSERT INTO agent_mapper.source_headers
                  (source_header_id,source_sheet_id,column_index,column_letter,raw_header,
                   normalized_header,inferred_data_type,sample_values_json,neighbor_headers_json)
                VALUES (?, ?, 0, 'A', 'Synthetic', 'synthetic', 'string', '[]', '{}')
            """,
                str(uuid4()),
                str(uuid4()),
            )
        connection.rollback()

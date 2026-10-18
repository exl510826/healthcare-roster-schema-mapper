import csv
import io
import os
from pathlib import Path
from uuid import uuid4

import pyodbc
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import load_settings
from app.db.connection import open_connection
from app.ingestion_config import load_ingestion_settings
from app.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"
CANONICAL = "synthetic.member_first_name"
OTHER_CANONICAL = "synthetic.member_last_name"
LOB = "synthetic.demographics"
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


@pytest.fixture
def mapping_api(tmp_path):
    identifiers = []
    inactive = "synthetic.test_inactive_" + uuid4().hex
    settings = {**load_ingestion_settings({}), "storage_dir": tmp_path / "uploads"}
    with TestClient(create_app(ingestion_settings=settings)) as client:

        def roster():
            workbook = load_workbook(FIXTURES / "multiple_sheets.xlsx")
            workbook["Roster"].cell(4, 1).value = "Name " + uuid4().hex
            payload = io.BytesIO()
            workbook.save(payload)
            workbook.close()
            response = client.post(
                "/api/files",
                files={
                    "file": (
                        "phase3_test_multiple_sheets.xlsx",
                        payload.getvalue(),
                    )
                },
            )
            assert response.status_code == 201, response.text
            file = response.json()
            identifiers.append(file["source_file_id"])
            sheet = next(sheet for sheet in file["sheets"] if sheet["sheet_name"] == "Roster")
            scope = f"/api/files/{file['source_file_id']}/sheets/{sheet['source_sheet_id']}"
            extraction = client.post(f"{scope}/extract", json={"header_row": 3})
            assert extraction.status_code == 200, extraction.text
            return file, scope, extraction.json()["headers"]

        try:
            yield client, roster, inactive
        finally:
            with open_connection(load_settings()) as connection:
                # Retain synthetic governed decisions and their memory/audit evidence.
                connection.execute(
                    "UPDATE agent_mapper.canonical_columns SET active=0 WHERE canonical_id=?",
                    inactive,
                )
                connection.execute(
                    "UPDATE agent_mapper.lob_targets SET active=0 WHERE lob_target_id=?", inactive
                )
                connection.commit()


def decision(header, status="draft", canonical=CANONICAL, lob=LOB, revision=0):
    return {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": canonical,
        "lob_target_id": lob,
        "status": status,
        "revision_number": revision,
    }


def save(client, scope, decisions):
    current = {
        item["source_header_id"]: item["revision_number"]
        for item in client.get(f"{scope}/mapping").json()["decisions"]
    }
    decisions = [
        {**item, "revision_number": current.get(item["source_header_id"], 0)} for item in decisions
    ]
    response = client.put(f"{scope}/mapping", json={"decisions": decisions})
    assert response.status_code == 200, response.text
    return response.json()["decisions"]


def test_create_batch_upsert_duplicates_statuses_and_export(mapping_api):
    client, roster, _ = mapping_api
    _, scope, headers = roster()
    assert client.get(f"{scope}/mapping").json()["decisions"] == []
    values = [
        decision(headers[1]),
        decision(headers[2], canonical=OTHER_CANONICAL),
        decision(headers[3], "no_mapping", None, None),
    ]
    saved = save(client, scope, values)
    assert len(saved) == 3 and len({value["source_header_id"] for value in saved}) == 3
    assert saved[0]["standardized_col_id"] != saved[1]["standardized_col_id"]
    assert all(value["tier_used"] == "manual" and value["confidence"] is None for value in saved)
    assert saved[2]["status"] == "no_mapping" and saved[2]["lob_target_id"] is None
    identifier = saved[0]["mapping_decision_id"]
    approved = save(client, scope, [decision(headers[1], "approved")])[0]
    assert approved["reviewed_at"] is not None and approved["mapping_decision_id"] == identifier
    edited = save(client, scope, [decision(headers[1], "approved", OTHER_CANONICAL)])[0]
    assert edited["status"] == "draft" and edited["reviewed_at"] is None
    rejected = save(client, scope, [decision(headers[1], "rejected", OTHER_CANONICAL)])[0]
    assert (
        rejected["status"] == "rejected"
        and rejected["reasoning_summary"] == "Mapping rejected by user."
    )
    assert rejected["standardized_col_id"] == OTHER_CANONICAL
    edited = save(client, scope, [decision(headers[1], "approved", CANONICAL)])[0]
    assert edited["status"] == "draft" and edited["mapping_decision_id"] == identifier
    json_response = client.get(f"{scope}/mapping/export?format=json")
    assert json_response.status_code == 200
    rows = json_response.json()
    assert len(rows) == 3 and rows[0]["standardized_col_name"] == "MEMBER_FIRST_NAME"
    assert (
        rows[0]["lob_target_name"] == "Demographics"
        and rows[-1]["standardized_col_name"] == "NO_VALID_MAPPING"
    )
    assert rows[-1]["raw_col"] == "" and rows[-1]["confidence"] is None
    csv_response = client.get(f"{scope}/mapping/export?format=csv")
    csv_rows = list(csv.DictReader(io.StringIO(csv_response.text)))
    assert len(csv_rows) == 3 and csv_rows[0]["lob_target_id"] == LOB
    assert csv_rows[-1]["standardized_col_id"] == ""
    assert "attachment" in csv_response.headers["content-disposition"]
    assert client.get(f"{scope}/mapping/export?format=xml").status_code == 422
    assert client.get("/api/files").status_code == 200


def test_authoritative_scope_active_lookups_and_atomic_validation(mapping_api):
    client, roster, inactive = mapping_api
    file, scope, headers = roster()
    before = save(client, scope, [decision(headers[0])])
    with open_connection(load_settings()) as connection:
        connection.execute(
            """
            INSERT INTO agent_mapper.canonical_columns
                (canonical_id,canonical_name,description,domain,data_type,active,is_synthetic)
            VALUES (?, 'TEST_INACTIVE', 'Synthetic test only', 'Test', 'string', 0, 1)
        """,
            inactive,
        )
        connection.execute(
            """
            INSERT INTO agent_mapper.lob_targets
                (lob_target_id,lob_target_name,lob,active,is_synthetic)
            VALUES (?, 'TEST_INACTIVE', 'Test', 0, 1)
        """,
            inactive,
        )
        connection.commit()
    bad = [
        decision(headers[1], canonical=inactive),
        decision(headers[1], lob=inactive),
        decision(headers[1], canonical="missing"),
        decision(headers[1], lob="missing"),
        decision(headers[1], canonical=None),
        decision(headers[1], "no_mapping", CANONICAL, None),
        decision(headers[1], "no_mapping", None, LOB),
    ]
    for value in bad:
        response = client.put(
            f"{scope}/mapping",
            json={
                "decisions": [
                    decision(headers[0], "approved", revision=before[0]["revision_number"]),
                    value,
                ]
            },
        )
        assert response.status_code == 422, response.text
        assert client.get(f"{scope}/mapping").json()["decisions"] == before
    _, other_scope, _ = roster()
    assert (
        client.put(f"{other_scope}/mapping", json={"decisions": [decision(headers[0])]}).status_code
        == 422
    )
    wrong_sheet = scope.rsplit("/", 1)[0] + "/" + str(uuid4())
    assert client.get(f"{wrong_sheet}/mapping").status_code == 404
    overview = file["sheets"][0]["source_sheet_id"]
    existing_other_sheet = scope.rsplit("/", 1)[0] + "/" + overview
    assert (
        client.put(
            f"{existing_other_sheet}/mapping", json={"decisions": [decision(headers[0])]}
        ).status_code
        == 409
    )
    assert (
        client.put(
            f"{scope}/mapping", json={"decisions": [decision(headers[1]), decision(headers[1])]}
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"{scope}/mapping",
            json={"decisions": [{**decision(headers[1]), "reasoning_summary": "fake"}]},
        ).status_code
        == 422
    )


def test_real_batch_sql_failure_rolls_back(mapping_api, monkeypatch):
    from app.db import mapping_decisions

    client, roster, _ = mapping_api
    _, scope, headers = roster()
    before = save(client, scope, [decision(headers[0])])
    transition = mapping_decisions.apply_status_transition

    def fail_second(request, previous, now):
        result = transition(request, previous, now)
        return (
            {**result, "status": "invalid"}
            if request["source_header_id"] == headers[1]["source_header_id"]
            else result
        )

    monkeypatch.setattr(mapping_decisions, "apply_status_transition", fail_second)
    response = client.put(
        f"{scope}/mapping",
        json={
            "decisions": [
                decision(headers[0], "approved", revision=before[0]["revision_number"]),
                decision(headers[1]),
            ]
        },
    )
    assert response.status_code == 503
    assert client.get(f"{scope}/mapping").json()["decisions"] == before


def test_reextraction_requires_confirmation_and_preserves_mappings_on_failure(mapping_api):
    from app.db.source_headers import replace_source_headers
    from app.extraction.headers import extract_headers

    client, roster, _ = mapping_api
    file, scope, headers = roster()
    saved = save(client, scope, [decision(headers[0])])
    assert client.post(f"{scope}/extract", json={"header_row": 3}).status_code == 409
    assert client.get(f"{scope}/mapping").json()["decisions"] == saved
    sheet_id = headers[0]["source_sheet_id"]
    invalid = extract_headers([["A", "B"], [1, 2]], 0, sheet_id)
    invalid[1]["column_index"] = 0
    with open_connection(load_settings()) as connection:
        with pytest.raises(pyodbc.Error):
            replace_source_headers(
                connection,
                file["source_file_id"],
                sheet_id,
                0,
                "confident",
                invalid,
                discard_mappings=True,
            )
    assert client.get(f"{scope}/mapping").json()["decisions"] == saved
    assert (
        client.post(
            f"{scope}/extract", json={"header_row": 1, "discard_mappings": True}
        ).status_code
        == 422
    )
    assert client.get(f"{scope}/mapping").json()["decisions"] == saved
    assert (
        client.post(
            f"{scope}/extract", json={"header_row": 3, "discard_mappings": True}
        ).status_code
        == 200
    )
    assert client.get(f"{scope}/mapping").json()["decisions"] == []


def test_mapping_constraints_and_exact_schema(mapping_api):
    client, roster, _ = mapping_api
    _, scope, headers = roster()
    save(client, scope, [decision(headers[0])])
    with open_connection(load_settings()) as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.canonical_columns "
                "WHERE canonical_name='NO_VALID_MAPPING'"
            ).fetchone()[0]
            == 0
        )
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id "
                "WHERE s.name='agent_mapper'"
            ).fetchone()[0]
            == 20
        )
        catalogue_id = connection.execute(
            "SELECT TOP(1) catalogue_version_id FROM agent_mapper.catalogue_versions "
            "ORDER BY version_number DESC"
        ).fetchone()[0]
        cases = [
            (headers[0]["source_header_id"], CANONICAL, LOB, catalogue_id),
            (str(uuid4()), CANONICAL, LOB, catalogue_id),
            (headers[1]["source_header_id"], "missing", LOB, catalogue_id),
            (headers[1]["source_header_id"], CANONICAL, "missing", catalogue_id),
            (headers[1]["source_header_id"], CANONICAL, LOB, str(uuid4())),
            (headers[1]["source_header_id"], CANONICAL, LOB, None),
        ]
        for header_id, canonical_id, lob_id, version_id in cases:
            with pytest.raises(pyodbc.Error):
                connection.execute(
                    """
                    INSERT INTO agent_mapper.mapping_decisions
                        (mapping_decision_id,source_header_id,standardized_col_id,lob_target_id,
                         tier_used,reasoning_summary,status,confidence,catalogue_version_id)
                    VALUES (?, ?, ?, ?, 'manual', 'Synthetic constraint check', 'draft', NULL, ?)
                """,
                    str(uuid4()),
                    header_id,
                    canonical_id,
                    lob_id,
                    version_id,
                )
            connection.rollback()

import os

import pytest
from fastapi.testclient import TestClient

from app.api.catalogue import editable
from app.certification.workflow import FIXTURES, checked, fixture_manifest, proposal
from app.config import load_settings
from app.db.connection import open_connection
from app.main import create_app
from app.output_schema.catalogue import SCHEMA_ID, load_manifest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


@pytest.fixture
def roster():
    with TestClient(create_app()) as client:
        file = checked(
            client.post(
                "/api/files",
                data={"output_schema_id": SCHEMA_ID},
                files={"file": ("phase10_sql_synthetic.csv", b"NPI\n0000001000\n")},
            ),
            201,
        )
        scope = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
        headers = checked(client.post(scope + "/extract", json={"header_row": 0}))["headers"]
        yield client, file, scope, headers[0]


def test_v1_scope_save_reopen_export_and_audit(roster):
    client, file, scope, header = roster
    workspace = checked(client.get(scope + "/mapping"))
    assert len(workspace["canonical_columns"]) == len(workspace["lob_targets"]) == 33
    assert all(item["lob_target_name"] != "Demographics" for item in workspace["lob_targets"])
    item = load_manifest()[0]
    saved = checked(
        client.put(scope + "/mapping", json={"decisions": [proposal(header, item, "approved")]})
    )["decisions"][0]
    assert saved["lob_target_name"] == "NPI"
    assert saved["provenance_json"]["output_schema"] == {
        "id": SCHEMA_ID,
        "version": 1,
        "source_lob": "MEDICAID",
    }
    exported = checked(client.get(scope + "/mapping/export?format=json"))[0]
    assert exported["raw_col"] == "NPI" and exported["source_lob"] == "MEDICAID"
    assert exported["output_schema_version"] == 1
    assert exported["output_column_name"] == "NPI" and exported["catalogue_version"]
    assert exported["provenance"]["output_schema"]["id"] == SCHEMA_ID
    assert (
        checked(client.get("/api/files/" + file["source_file_id"]))["output_schema_id"] == SCHEMA_ID
    )
    assert (
        checked(client.get("/api/mapping-history/" + saved["mapping_decision_id"] + "/events"))[
            "total"
        ]
        > 0
    )


def test_invalid_target_blocked_by_backend(roster):
    client, _, scope, header = roster
    value = proposal(header, load_manifest()[0], "approved")
    value["lob_target_id"] = "medicaid.v1.DateOfBirth"
    assert client.put(scope + "/mapping", json={"decisions": [value]}).status_code == 422
    assert checked(client.get(scope + "/mapping"))["decisions"] == []


def test_schema_context_mismatch_and_foreign_registry_are_rejected(roster):
    client, _, _, _ = roster
    response = client.post(
        "/api/files",
        data={"output_schema_id": SCHEMA_ID},
        files={"file": ("COMMERCIAL_TX_R1_Example_20261001T090000.csv", b"NPI\n0000001000\n")},
    )
    assert response.status_code == 422
    response = client.post(
        "/api/tier3/staging",
        json={
            "normalized_header": "npi",
            "canonical_id": "synthetic.provider_npi",
            "lob_target_id": "synthetic.demographics",
            "output_schema_id": SCHEMA_ID,
            "decision_kind": "mapping",
            "reasoning_summary": "Wrong output schema test",
        },
    )
    assert response.status_code == 422


def test_frozen_v1_structure_and_archived_sources_are_readonly(roster):
    client, file, scope, header = roster
    original = checked(client.get("/api/canonical-columns/medicaid.v1.provider_npi"))
    changed = {
        **editable(original),
        "default_lob_target_id": "medicaid.v1.DateOfBirth",
        "valid_lob_target_ids": ["medicaid.v1.DateOfBirth"],
    }
    assert (
        client.put("/api/canonical-columns/medicaid.v1.provider_npi", json=changed).status_code
        == 422
    )
    with open_connection(load_settings()) as connection:
        connection.execute(
            "UPDATE agent_mapper.source_files SET archived=1,is_demo=1 WHERE source_file_id=?",
            file["source_file_id"],
        )
        connection.commit()
    assert (
        client.put(
            scope + "/mapping", json={"decisions": [proposal(header, load_manifest()[0])]}
        ).status_code
        == 409
    )


def test_all_workbooks_have_45_synthetic_rows_and_string_identifiers():
    import hashlib

    from openpyxl import load_workbook

    for fixture in fixture_manifest()["fixtures"]:
        path = FIXTURES / fixture["filename"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == fixture["sha256"]
        workbook = load_workbook(path, read_only=True)
        sheet = workbook["Providers"]
        assert sum(1 for _ in sheet.iter_rows()) == 46
        if fixture["scenario"] == "baseline":
            assert sheet["A2"].value == "0000001000" and sheet["A2"].data_type == "s"
        workbook.close()

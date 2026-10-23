import io
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import load_settings
from app.db.catalogue import current_version, snapshot
from app.db.connection import open_connection
from app.services.vector_fields import ensure_vector_target
from tests.test_cr002_sql import approve, confirm, extract, start

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_VECTOR_SQL") != "1", reason="Requires isolated vector SQL suite"
)
SCHEMA = "MEDICAID_PROVIDER_DEMOGRAPHICS_V2"
LANGUAGE = "medicaid.v2.provider_language"
SPECIALTY = "medicaid.v2.provider_specialty"


@pytest.fixture
def api(monkeypatch):
    assert load_settings()["database"] == "agent_parser_cr001_test"
    monkeypatch.setenv("LOCAL_ONLY", "true")
    with open_connection(load_settings()) as connection:
        connection.execute(
            "UPDATE agent_mapper.approved_mapping_memory SET active=0 WHERE canonical_id IN (?,?)",
            LANGUAGE,
            SPECIALTY,
        )
        connection.execute(
            "UPDATE agent_mapper.tier3_mapping_registry SET active=0 WHERE canonical_id IN (?,?)",
            LANGUAGE,
            SPECIALTY,
        )
        connection.commit()
    from tests.vector_browser import create_browser_app

    with TestClient(create_browser_app()) as client:
        yield client


def upload(api, headers, schema=SCHEMA):
    name = f"MEDICAID_TX_{uuid4().hex[:10]}_VectorTest_20261020T100000.csv"
    content = (",".join(headers) + "\n" + ",".join(["Synthetic"] * len(headers)) + "\n").encode()
    response = api.post(
        "/api/files", files={"file": (name, content)}, data={"output_schema_id": schema}
    )
    assert response.status_code == 201, response.text
    file = response.json()
    root = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
    extract(api, root)
    confirm(api, root)
    return root


def test_ai_assignment_approval_export_and_memory(api):
    headers = [
        "Primary Specialty",
        "Secondary Specialty",
        "Addl Specialty",
        "Language 1",
        "Language42",
    ]
    root = upload(api, headers)
    with open_connection(load_settings()) as connection:
        before = current_version(connection)
    run = start(api, root)
    names = [r["lob_target_name"] for r in run["rows"]]
    assert names == [
        "Specialty_1",
        "Specialty_2",
        "Specialty_3",
        "Provider_language_1",
        "Provider_language_42",
    ]
    assert all(r["tier_used"] == "slm" for r in run["rows"])
    result = approve(api, run)
    assert result.status_code == 200, result.text
    url = "/api/sheet-runs/" + run["run_id"]
    exported = api.get(url + "/export?format=json").json()
    assert [d["lob_target_name"] for d in exported["decisions"]] == names
    assert not any("*" in d["lob_target_name"] for d in exported["decisions"])
    book = load_workbook(io.BytesIO(api.get(url + "/export?format=xlsx").content))
    assert [row[4] for row in list(book.active.values)[1:]] == names
    book.close()
    with open_connection(load_settings()) as connection:
        assert current_version(connection)["catalogue_version_id"] == before["catalogue_version_id"]
        assert all(
            t.get("vector_canonical_id") is None for t in snapshot(connection)["lob_targets"]
        )
    # Same context/name bytes: a fresh upload still gets a draft; approved memory is reusable.
    duplicate = start(api, upload(api, headers))
    assert [r["lob_target_name"] for r in duplicate["rows"]] == names
    assert all(r["tier_used"] in {"tier_0", "tier_1", "tier_2"} for r in duplicate["rows"])


def test_missing_occurrence_manual_resolution_and_duplicate_block(api):
    root = upload(api, ["Language", "Language 2"])
    run = start(api, root)
    assert run["rows"][0]["status"] == "needs_review"
    identifier = run["rows"][0]["source_header_id"]
    payload = {"source_header_id": identifier, "canonical_id": LANGUAGE, "expected_revision": 1}
    assert api.post(root + "/vector-target", json=payload).status_code == 422
    target = api.post(root + "/vector-target", json={**payload, "occurrence": 2500})
    assert target.status_code == 200, target.text
    assert target.json()["lob_target_name"] == "Provider_language_2500"
    edits = [
        {
            "source_header_id": r["source_header_id"],
            "standardized_col_id": LANGUAGE,
            "lob_target_id": target.json()["lob_target_id"],
            "no_mapping": False,
        }
        for r in run["rows"]
    ]
    saved = api.put(
        "/api/sheet-runs/" + run["run_id"],
        json={"edit_version": run["edit_version"], "edits": edits},
    )
    assert saved.status_code == 200, saved.text
    validation = api.get("/api/sheet-runs/" + run["run_id"] + "/validation").json()
    assert all(
        any(
            g["rule_id"] == "vector_target_unique" and g["result"] == "block"
            for g in v["guardrails"]
        )
        for v in validation
    )
    assert approve(api, saved.json()).status_code == 409


def test_concurrent_occurrence_creation_is_one_instance():
    from concurrent.futures import ThreadPoolExecutor

    assert load_settings()["database"] == "agent_parser_cr001_test"
    number = int(uuid4().hex[:12], 16) + 1

    def create():
        with open_connection(load_settings()) as connection:
            target = ensure_vector_target(connection, LANGUAGE, occurrence=number)
            connection.commit()
            return target["lob_target_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        identifiers = list(pool.map(lambda _: create(), range(2)))
    assert len(set(identifiers)) == 1
    with open_connection(load_settings()) as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.lob_targets "
                "WHERE vector_canonical_id=? AND vector_occurrence=?",
                LANGUAGE,
                number,
            ).fetchone()[0]
            == 1
        )


def test_large_slots_idempotent_and_cross_schema_rejected(api):
    root = upload(api, ["Language 99999"])
    run = start(api, root)
    assert run["rows"][0]["lob_target_name"] == "Provider_language_99999"
    with open_connection(load_settings()) as connection:
        a = ensure_vector_target(connection, LANGUAGE, occurrence=99999)
        b = ensure_vector_target(connection, LANGUAGE, occurrence=99999)
        assert a["lob_target_id"] == b["lob_target_id"]
        connection.rollback()
    payload = {
        "source_header_id": run["rows"][0]["source_header_id"],
        "canonical_id": "medicaid.v1.provider_specialty",
        "expected_revision": 1,
    }
    assert api.post(root + "/vector-target", json=payload).status_code == 422
    assert (
        api.post(
            root + "/vector-target", json={**payload, "canonical_id": LANGUAGE, "occurrence": 0}
        ).status_code
        == 422
    )

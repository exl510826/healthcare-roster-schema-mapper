import csv
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

import pyodbc
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection
from app.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]
CANONICAL = "synthetic.member_id"
OTHER = "synthetic.member_first_name"
LOB = "synthetic.demographics"


def check(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def governed():
    with TestClient(create_app()) as client:
        name = "phase5_test_" + uuid4().hex + ".csv"
        file = check(
            client.post(
                "/api/files",
                files={
                    "file": (
                        name,
                        (
                            "Name "
                            + uuid4().hex
                            + ",Address "
                            + uuid4().hex
                            + "\nSYNTHETIC_SECRET_SAMPLE,Example\nSecond,Other\n"
                        ).encode(),
                    )
                },
            ),
            201,
        )
        sheet = file["sheets"][0]
        scope = f"/api/files/{file['source_file_id']}/sheets/{sheet['source_sheet_id']}"
        headers = check(client.post(scope + "/extract", json={"header_row": 0}))["headers"]
        yield client, file, sheet, scope, headers


def input_for(header, status="draft", canonical=CANONICAL, revision=0):
    return {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": canonical,
        "lob_target_id": LOB if canonical else None,
        "status": status,
        "revision_number": revision,
    }


def save(client, scope, values):
    return check(client.put(scope + "/mapping", json={"decisions": values}))["decisions"]


def events(client, identifier):
    return check(client.get("/api/mapping-history/" + identifier + "/events"))["items"]


def test_revision_lifecycle_bulk_grouping_and_stale_atomicity(governed):
    client, _, _, scope, headers = governed
    saved = save(client, scope, [input_for(headers[0])])[0]
    identifier = saved["mapping_decision_id"]
    assert (
        saved["revision_number"] == 1
        and events(client, identifier)[0]["event_type"] == "mapping_created"
    )
    approved = save(client, scope, [input_for(headers[0], "approved", revision=1)])[0]
    assert approved["revision_number"] == 2 and approved["reviewed_at"]
    reopened = save(client, scope, [input_for(headers[0], "approved", OTHER, 2)])[0]
    assert (
        reopened["revision_number"] == 3
        and reopened["status"] == "draft"
        and reopened["reviewed_at"] is None
    )
    same = save(client, scope, [input_for(headers[0], "draft", OTHER, 3)])[0]
    assert same["revision_number"] == 3 and len(events(client, identifier)) == 3
    rejected = save(client, scope, [input_for(headers[0], "rejected", OTHER, 3)])[0]
    assert rejected["revision_number"] == 4 and rejected["standardized_col_id"] == OTHER
    final = save(client, scope, [input_for(headers[0], "no_mapping", None, 4)])[0]
    assert final["revision_number"] == 5 and final["reviewed_at"] and final["lob_target_id"] is None
    assert [item["event_type"] for item in events(client, identifier)] == [
        "mapping_created",
        "mapping_approved",
        "mapping_reopened",
        "mapping_rejected",
        "mapping_no_mapping",
    ]
    bad = client.put(
        scope + "/mapping",
        json={"decisions": [input_for(headers[1]), input_for(headers[0], revision=4)]},
    )
    assert bad.status_code == 409
    assert check(client.get(scope + "/mapping"))["decisions"] == [final]
    assert (
        client.put(
            scope + "/mapping",
            json={
                "decisions": [
                    {
                        key: value
                        for key, value in input_for(headers[0]).items()
                        if key != "revision_number"
                    }
                ]
            },
        ).status_code
        == 409
    )
    result = save(
        client, scope, [input_for(headers[0], revision=5), input_for(headers[1], "approved")]
    )
    first = events(client, result[0]["mapping_decision_id"])[-1]
    second = events(client, result[1]["mapping_decision_id"])[-1]
    assert first["operation_id"] == second["operation_id"]
    assert first["metadata"] == {"bulk_operation": True, "selected_count": 2}
    assert first["after_state"]["revision_number"] == 6


def test_mapping_and_audit_failures_roll_back_each_other(governed, monkeypatch):
    from app.db import mapping_decisions

    client, _, _, scope, headers = governed
    saved = save(client, scope, [input_for(headers[0])])[0]
    old_events = events(client, saved["mapping_decision_id"])
    original = mapping_decisions.append_event

    def fail(*args, **kwargs):
        raise pyodbc.Error("42000", "Synthetic audit insert failure")

    monkeypatch.setattr(mapping_decisions, "append_event", fail)
    assert (
        client.put(
            scope + "/mapping", json={"decisions": [input_for(headers[0], "approved", revision=1)]}
        ).status_code
        == 503
    )
    assert check(client.get(scope + "/mapping"))["decisions"] == [saved]
    assert events(client, saved["mapping_decision_id"]) == old_events
    monkeypatch.setattr(mapping_decisions, "append_event", original)
    transition = mapping_decisions.apply_status_transition
    monkeypatch.setattr(
        mapping_decisions,
        "apply_status_transition",
        lambda *args: {**transition(*args), "status": "invalid"},
    )
    assert (
        client.put(
            scope + "/mapping", json={"decisions": [input_for(headers[0], "approved", revision=1)]}
        ).status_code
        == 503
    )
    assert events(client, saved["mapping_decision_id"]) == old_events


def test_baseline_truthfulness_and_immutable_audit(governed):
    client, _, _, scope, headers = governed
    # Build this test's own legacy baseline instead of relying on old database data.
    from app.db.audit import append_event

    legacy = save(client, scope, [input_for(headers[1])])[0]
    with open_connection(load_settings()) as connection:
        append_event(
            connection,
            str(uuid4()),
            "mapping_decision",
            legacy["mapping_decision_id"],
            "mapping_baseline",
            after={"revision_number": 1},
            metadata={"backfilled": True, "reason": "Phase 5 audit baseline"},
            catalogue_version_id=legacy["catalogue_version_id"],
            actor_type="system",
            actor_id=None,
        )
        connection.commit()
    baseline = check(
        client.get(
            "/api/audit-events?entity_type=mapping_decision&entity_id="
            + legacy["mapping_decision_id"]
        )
    )["items"]
    entry = next(event for event in baseline if event["event_type"] == "mapping_baseline")
    assert entry["actor_type"] == "system" and entry["before_state"] is None
    assert entry["metadata"] == {"backfilled": True, "reason": "Phase 5 audit baseline"}
    assert entry["after_state"]["revision_number"] == 1
    assert "sample_values" not in json.dumps(entry)
    save(client, scope, [input_for(headers[0])])
    with open_connection(load_settings()) as connection:
        for sql in [
            "UPDATE agent_mapper.audit_events SET event_type=event_type WHERE audit_event_id=?",
            "DELETE FROM agent_mapper.audit_events WHERE audit_event_id=?",
        ]:
            with pytest.raises(pyodbc.Error):
                connection.execute(sql, entry["audit_event_id"])
            connection.rollback()
    assert client.delete("/api/audit-events/" + entry["audit_event_id"]).status_code in (404, 405)


def test_reextraction_preserves_history_and_rolls_back_on_audit_failure(governed, monkeypatch):
    from app.db import source_headers

    client, file, sheet, scope, headers = governed
    saved = save(client, scope, [input_for(headers[0])])[0]
    assert client.post(scope + "/extract", json={"header_row": 1}).status_code == 409
    fresh = check(
        client.post(scope + "/extract", json={"header_row": 1, "discard_mappings": True})
    )["headers"]
    assert (
        fresh[0]["extraction_revision"] == 2
        and fresh[0]["source_header_id"] != headers[0]["source_header_id"]
    )
    assert check(client.get(scope + "/mapping"))["decisions"] == []
    old = check(client.get("/api/mapping-history/" + saved["mapping_decision_id"]))
    assert (
        not old["source_header_active"] and old["superseded_at"] and old["extraction_revision"] == 1
    )
    with open_connection(load_settings()) as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.source_headers WHERE source_sheet_id=?",
                sheet["source_sheet_id"],
            ).fetchone()[0]
            == 4
        )
    audit = check(client.get("/api/audit-events", params={"entity_id": sheet["source_sheet_id"]}))[
        "items"
    ][-1]
    assert audit["event_type"] == "source_sheet_reextracted"
    assert audit["before_state"]["current_extraction_revision"] == 1
    assert audit["after_state"]["current_extraction_revision"] == 2
    assert "SYNTHETIC_SECRET_SAMPLE" not in json.dumps(audit)

    def fail(*args, **kwargs):
        raise pyodbc.Error("42000", "Synthetic extraction audit failure")

    monkeypatch.setattr(source_headers, "append_event", fail)
    assert client.post(scope + "/extract", json={"header_row": 0}).status_code == 503
    assert check(client.get(scope + "/headers")) == fresh
    detail = check(client.get("/api/files/" + file["source_file_id"]))
    assert detail["sheets"][0]["current_extraction_revision"] == 2


def test_history_filters_pagination_timeline_and_private_exports(governed):
    client, file, sheet, scope, headers = governed
    saved = save(
        client, scope, [input_for(headers[0], "approved"), input_for(headers[1], canonical=OTHER)]
    )
    query = {"filename": file["original_filename"]}
    page = check(client.get("/api/mapping-history", params={**query, "page_size": 1}))
    assert page["total"] == 2 and page["page_size"] == 1
    second = check(client.get("/api/mapping-history", params={**query, "page_size": 1, "page": 2}))
    assert page["items"][0]["mapping_decision_id"] != second["items"][0]["mapping_decision_id"]
    assert page["items"][0]["updated_at"] >= second["items"][0]["updated_at"]
    for filters, count in [
        ({"raw_header": "Name"}, 1),
        ({"sheet": sheet["sheet_name"]}, 2),
        ({"status": "approved"}, 1),
        ({"canonical_id": CANONICAL}, 1),
        ({"lob_target_id": LOB}, 2),
        ({"catalogue_version_id": saved[0]["catalogue_version_id"]}, 2),
        ({"start_date": datetime.now(timezone.utc).date().isoformat()}, 2),
        ({"end_date": "2000-01-01"}, 0),
        ({"filename": "not-a-file"}, 0),
    ]:
        assert (
            check(client.get("/api/mapping-history", params={**query, **filters}))["total"] == count
        )
    assert client.get("/api/mapping-history?page_size=201").status_code == 422
    assert (
        client.get("/api/mapping-history?start_date=2026-10-17&end_date=2026-10-16").status_code
        == 422
    )
    assert (
        check(
            client.get(
                "/api/mapping-history/" + saved[0]["mapping_decision_id"] + "/events?page_size=1"
            )
        )["total"]
        == 1
    )
    for format in ("json", "csv"):
        response = client.get(
            "/api/mapping-history/export", params={**query, "raw_header": "Name", "format": format}
        )
        assert response.status_code == 200
        records = (
            response.json()
            if format == "json"
            else list(csv.DictReader(io.StringIO(response.text)))
        )
        assert len(records) == 1 and records[0]["entity_id"] == saved[0]["mapping_decision_id"]
        assert (
            "SYNTHETIC_SECRET_SAMPLE" not in response.text and "sample_values" not in response.text
        )


def test_configuration_event_types_import_summary_and_atomic_failure(governed, monkeypatch):
    from app.db import audit, catalogue

    client, _, _, _, _ = governed
    identifier = "test.p5." + uuid4().hex
    body = {
        "canonical_id": identifier,
        "canonical_name": "P5_TEST",
        "domain": "Test",
        "data_type": "string",
        "aliases": ["P5 alias"],
        "valid_lob_target_ids": [LOB],
    }
    created = check(client.post("/api/canonical-columns", json=body), 201)
    version = created["version"]["catalogue_version_id"]
    with open_connection(load_settings()) as connection:
        result = catalogue.rows(
            connection,
            "SELECT event_type,operation_id FROM agent_mapper.audit_events "
            "WHERE catalogue_version_id=?",
            version,
        )
    assert {item["event_type"] for item in result} == {
        "canonical_created",
        "alias_created",
        "applicability_updated",
    }
    assert len({str(item["operation_id"]) for item in result}) == 1
    body["description"] = "Updated synthetic definition"
    check(client.put("/api/canonical-columns/" + identifier, json=body))
    for action in ("deactivate", "activate"):
        check(client.post("/api/canonical-columns/" + identifier + "/" + action))
    types = {
        event["event_type"]
        for event in check(client.get("/api/audit-events", params={"entity_id": identifier}))[
            "items"
        ]
    }
    assert {
        "canonical_created",
        "canonical_updated",
        "canonical_deactivated",
        "canonical_reactivated",
    } <= types
    old_version = check(client.get("/api/catalogue/version"))

    def fail(*args, **kwargs):
        raise pyodbc.Error("42000", "Synthetic configuration audit failure")

    original = audit.append_event
    monkeypatch.setattr(audit, "append_event", fail)
    assert (
        client.put(
            "/api/canonical-columns/" + identifier, json={**body, "description": "MUST ROLLBACK"}
        ).status_code
        == 503
    )
    assert (
        check(client.get("/api/canonical-columns/" + identifier))["description"]
        == body["description"]
    )
    assert check(client.get("/api/catalogue/version")) == old_version
    monkeypatch.setattr(audit, "append_event", original)
    payload = [{**body, "description": "Imported"}]
    imported = check(
        client.post(
            "/api/catalogue/import?format=json",
            files={"file": ("p5.json", json.dumps(payload).encode())},
        )
    )
    with open_connection(load_settings()) as connection:
        record = catalogue.rows(
            connection,
            "SELECT * FROM agent_mapper.audit_events WHERE catalogue_version_id=?",
            imported["version"]["catalogue_version_id"],
        )
    assert (
        len(record) == 1
        and record[0]["event_type"] == "catalogue_imported"
        and record[0]["actor_type"] == "import"
    )
    assert record[0]["before_state_json"] is None and record[0]["after_state_json"] is None
    check(client.post("/api/canonical-columns/" + identifier + "/deactivate"))


def test_concurrent_editors_cannot_overwrite_the_winning_revision(governed):
    client, _, _, scope, headers = governed
    saved = save(client, scope, [input_for(headers[0])])[0]

    def update(status):
        with TestClient(create_app()) as editor:
            return editor.put(
                scope + "/mapping", json={"decisions": [input_for(headers[0], status, revision=1)]}
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(update, ["approved", "rejected"]))
    assert sorted(response.status_code for response in replies) == [200, 409]
    assert check(client.get(scope + "/mapping"))["decisions"][0]["revision_number"] == 2
    assert len(events(client, saved["mapping_decision_id"])) == 2

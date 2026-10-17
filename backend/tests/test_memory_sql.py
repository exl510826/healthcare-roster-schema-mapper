"""Opt-in real SQL Server memory lifecycle, promotion, provenance and rollback tests."""

import os
from uuid import uuid4

import pyodbc
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection
from app.db.memory import initialize_memory, lock_memory, sync_mapping_memory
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
def client():
    with TestClient(create_app()) as value:
        yield value


def roster(client, names, context=None):
    context = context or f"MEDICAID_TX_R{uuid4().hex}_Example"
    file = check(
        client.post(
            "/api/files",
            files={
                "file": (
                    context + "_20261016T183000.csv",
                    (
                        ",".join(names) + "\n" + ",".join("SYNTHETIC_SAMPLE" for _ in names) + "\n"
                    ).encode(),
                )
            },
        ),
        201,
    )
    sheet = file["sheets"][0]
    scope = f"/api/files/{file['source_file_id']}/sheets/{sheet['source_sheet_id']}"
    headers = check(client.post(scope + "/extract", json={"header_row": 0}))["headers"]
    return scope, headers, file


def decision(header, status="approved", canonical=CANONICAL, revision=0, **extra):
    return {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": canonical,
        "lob_target_id": LOB if canonical else None,
        "status": status,
        "revision_number": revision,
        **extra,
    }


def save(client, scope, values):
    return check(client.put(scope + "/mapping", json={"decisions": values}))["decisions"]


def resolve(client, scope):
    return check(client.post(scope + "/memory/resolve"))


def memory_rows(identifier):
    with open_connection(load_settings()) as connection:
        return connection.execute(
            "SELECT mapping_revision_number,active,invalidated_at FROM "
            "agent_mapper.approved_mapping_memory WHERE mapping_decision_id=? ORDER BY "
            "mapping_revision_number",
            identifier,
        ).fetchall()


def stage(client, name, **extra):
    return check(
        client.post(
            "/api/tier3/staging",
            json={
                "normalized_header": name,
                "canonical_id": CANONICAL,
                "lob_target_id": LOB,
                "decision_kind": "mapping",
                "reasoning_summary": "Manually curated synthetic evidence.",
                **extra,
            },
        ),
        201,
    )["tier3_staging_id"]


def test_filename_persistence_and_fingerprint_all_revision_backfill(client):
    name = "phase6 " + uuid4().hex
    scope, _, file = roster(client, [name, "", name], "MEDICAID_TX_R123_Aetna")
    assert [
        file[key] for key in ("lob", "state", "roster_id", "provider_name", "filename_parse_status")
    ] == ["MEDICAID", "TX", "R123", "Aetna", "parsed"]
    check(client.post(scope + "/extract", json={"header_row": 0, "confirm_reextraction": True}))
    malformed = check(
        client.post(
            "/api/files",
            files={"file": ("ambiguous_more_than_five_parts_here.csv", b"a\nSYNTHETIC\n")},
        ),
        201,
    )
    assert malformed["filename_parse_status"] == "invalid_format"
    with open_connection(load_settings()) as connection:
        before = connection.execute("SELECT COUNT(*) FROM agent_mapper.audit_events").fetchone()[0]
        initialize_memory(connection)
        connection.commit()
        missing = connection.execute("""SELECT COUNT(*) FROM
            (SELECT source_sheet_id,extraction_revision FROM agent_mapper.source_headers
                GROUP BY source_sheet_id,extraction_revision) r
            LEFT JOIN agent_mapper.structure_fingerprints f
                ON f.source_sheet_id=r.source_sheet_id
                AND f.extraction_revision=r.extraction_revision
            WHERE f.structure_fingerprint_id IS NULL OPTION (LOOP JOIN)""").fetchone()[0]
        assert missing == 0
        ids = connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.structure_fingerprints WHERE source_sheet_id=?",
            file["sheets"][0]["source_sheet_id"],
        ).fetchone()[0]
        assert ids == 2
        assert (
            connection.execute("SELECT COUNT(*) FROM agent_mapper.audit_events").fetchone()[0]
            == before
        )


def test_memory_lifecycle_negative_reapproval_and_rebuild(client):
    scope, headers, _ = roster(client, ["lifecycle " + uuid4().hex])
    saved = save(client, scope, [decision(headers[0], "draft")])[0]
    identifier = saved["mapping_decision_id"]
    assert memory_rows(identifier) == []
    save(client, scope, [decision(headers[0], revision=1)])
    assert memory_rows(identifier)[0][:2] == (2, True)
    save(client, scope, [decision(headers[0], "approved", OTHER, 2)])
    assert memory_rows(identifier)[0][1] is False
    save(client, scope, [decision(headers[0], "rejected", OTHER, 3)])
    assert not any(row[1] for row in memory_rows(identifier))
    save(client, scope, [decision(headers[0], "approved", OTHER, 4)])
    assert [(row[0], row[1]) for row in memory_rows(identifier)] == [(2, False), (5, True)]
    save(client, scope, [decision(headers[0], "no_mapping", None, 5)])
    assert [(row[0], row[1]) for row in memory_rows(identifier)] == [
        (2, False),
        (5, False),
        (6, True),
    ]
    with open_connection(load_settings()) as connection:
        lock_memory(connection)
        before = connection.execute("SELECT COUNT(*) FROM agent_mapper.audit_events").fetchone()[0]
        first = sync_mapping_memory(connection)
        second = sync_mapping_memory(connection)
        assert first == second
        assert (
            connection.execute("SELECT COUNT(*) FROM agent_mapper.audit_events").fetchone()[0]
            == before
        )
        connection.commit()


def test_tiers_and_conflict_stop_are_deterministic_without_writes(client):
    token = uuid4().hex
    names = [f"{token} field {i}" for i in range(10)]
    context = f"MEDICAID_TX_R{token}_Example"
    source, source_headers, _ = roster(client, names, context)
    save(client, source, [decision(source_headers[0])])
    exact, _, _ = roster(client, names)
    assert resolve(client, exact)["suggestions"][0]["tier"] == "tier_0"
    same, _, _ = roster(client, [names[0], "different " + token], context)
    assert resolve(client, same)["suggestions"][0]["tier"] == "tier_1"
    similar, _, _ = roster(client, [*names, "extra " + token])
    row = resolve(client, similar)["suggestions"][0]
    assert row["tier"] == "tier_2" and row["evidence"]["structure_overlap_score"] == 10 / 11
    conflicting, conflict_headers, _ = roster(client, names)
    save(client, conflicting, [decision(conflict_headers[0], canonical=OTHER)])
    staging = stage(client, names[0])
    check(client.post(f"/api/tier3/staging/{staging}/approve"))
    with open_connection(load_settings()) as connection:
        count = connection.execute("SELECT COUNT(*) FROM agent_mapper.audit_events").fetchone()[0]
    first = resolve(client, exact)
    assert first == resolve(client, exact)
    assert first["suggestions"][0]["resolution"] == "conflict"
    assert len(first["suggestions"][0]["trace"]) == 1
    assert check(client.get(exact + "/mapping"))["decisions"] == []
    with open_connection(load_settings()) as connection:
        assert (
            connection.execute("SELECT COUNT(*) FROM agent_mapper.audit_events").fetchone()[0]
            == count
        )


def test_provenance_revalidation_negative_drafts_and_manual_override(client):
    name = "provenance " + uuid4().hex
    old_scope, old_headers, _ = roster(client, [name])
    old = save(client, old_scope, [decision(old_headers[0])])[0]
    scope, headers, _ = roster(client, [name])
    original = decision(headers[0], "draft", accept_memory=True)
    for extra in (
        {"tier_used": "tier_0"},
        {"provenance_json": {"memory_entry_ids": ["forged"]}},
        {"structure_overlap_score": 1},
    ):
        assert (
            client.put(scope + "/mapping", json={"decisions": [{**original, **extra}]}).status_code
            == 422
        )
    saved = save(client, scope, [original])[0]
    assert saved["tier_used"] == "tier_0" and saved["confidence"] is None
    assert saved["provenance_json"]["memory_entry_ids"]
    assert memory_rows(saved["mapping_decision_id"]) == []
    manual = save(client, scope, [decision(headers[0], "draft", OTHER, 1)])[0]
    assert manual["tier_used"] == "manual" and set(manual["provenance_json"]) == {"governance"}
    save(client, old_scope, [decision(old_headers[0], "no_mapping", None, old["revision_number"])])
    negative_scope, negative_headers, _ = roster(client, [name])
    negative = save(
        client, negative_scope, [decision(negative_headers[0], "draft", None, accept_memory=True)]
    )[0]
    assert negative["status"] == "draft" and negative["reviewed_at"] is None
    assert memory_rows(negative["mapping_decision_id"]) == []
    final = save(
        client,
        negative_scope,
        [decision(negative_headers[0], "no_mapping", None, 1, accept_memory=True)],
    )[0]
    assert final["reviewed_at"] and memory_rows(final["mapping_decision_id"])[0][1]
    stale_scope, stale_headers, _ = roster(client, [name])
    assert (
        client.put(
            stale_scope + "/mapping",
            json={
                "decisions": [decision(stale_headers[0], "draft", CANONICAL, accept_memory=True)]
            },
        ).status_code
        == 409
    )


def test_memory_sync_failure_rolls_back_mapping_and_audit(client, monkeypatch):
    from app.db import memory

    scope, headers, _ = roster(client, ["rollback " + uuid4().hex])
    old = save(client, scope, [decision(headers[0], "draft")])[0]
    before = check(client.get(f"/api/mapping-history/{old['mapping_decision_id']}/events"))

    def fail(*args):
        raise pyodbc.Error("42000", "Synthetic memory sync failure")

    monkeypatch.setattr(memory, "sync_mapping_memory", fail)
    assert (
        client.put(
            scope + "/mapping", json={"decisions": [decision(headers[0], revision=1)]}
        ).status_code
        == 503
    )
    assert check(client.get(scope + "/mapping"))["decisions"] == [old]
    assert check(client.get(f"/api/mapping-history/{old['mapping_decision_id']}/events")) == before
    assert memory_rows(old["mapping_decision_id"]) == []


def test_staging_runtime_isolation_review_filters_and_negative_registry(client):
    name = "registry " + uuid4().hex
    scope, _, _ = roster(client, [name])
    staging = stage(client, name)
    assert resolve(client, scope)["suggestions"][0]["resolution"] == "no_match"
    rejected = stage(client, name, canonical_id=OTHER)
    check(client.post(f"/api/tier3/staging/{rejected}/reject"))
    assert resolve(client, scope)["suggestions"][0]["resolution"] == "no_match"
    approved = check(client.post(f"/api/tier3/staging/{staging}/approve"))
    registry_id = approved["tier3_mapping_id"]
    row = resolve(client, scope)["suggestions"][0]
    assert row["tier"] == "tier_3" and row["provenance"]["tier3_mapping_id"] == registry_id
    assert client.post(f"/api/tier3/staging/{staging}/approve").status_code == 409
    listing = check(
        client.get(
            "/api/tier3/staging",
            params={
                "normalized_header": name,
                "review_status": "rejected",
                "canonical_id": OTHER,
                "start_date": "2020-01-01",
                "end_date": "2099-01-01",
                "page_size": 1,
            },
        )
    )
    assert listing["total"] == 1 and listing["items"][0]["tier3_staging_id"] == rejected
    assert listing["items"][0]["reviewed_by"] == "local_user"
    check(client.post(f"/api/tier3/registry/{registry_id}/deactivate"))
    assert resolve(client, scope)["suggestions"][0]["resolution"] == "no_match"
    negative = stage(
        client, name, decision_kind="no_mapping", canonical_id=None, lob_target_id=None
    )
    check(client.post(f"/api/tier3/staging/{negative}/approve"))
    assert resolve(client, scope)["suggestions"][0]["decision_kind"] == "no_mapping"
    for identifier, expected in [
        (staging, "tier3_staging_approved"),
        (rejected, "tier3_staging_rejected"),
    ]:
        events = check(
            client.get(
                "/api/audit-events",
                params={"entity_type": "tier3_staging", "entity_id": identifier},
            )
        )["items"]
        assert expected in [event["event_type"] for event in events]


def test_tier3_promotion_rolls_back_registry_and_review_when_audit_fails(client, monkeypatch):
    from app.db import tier3

    staging = stage(client, "atomic registry " + uuid4().hex)

    def fail(*args, **kwargs):
        raise pyodbc.Error("42000", "Synthetic promotion audit failure")

    monkeypatch.setattr(tier3, "append_event", fail)
    assert client.post(f"/api/tier3/staging/{staging}/approve").status_code == 503
    with open_connection(load_settings()) as connection:
        assert (
            connection.execute(
                "SELECT review_status FROM agent_mapper.tier3_mapping_staging WHERE "
                "tier3_staging_id=?",
                staging,
            ).fetchone()[0]
            == "pending"
        )
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.tier3_mapping_registry WHERE "
                "approved_from_staging_id=?",
                staging,
            ).fetchone()[0]
            == 0
        )


def test_registry_safety_revalidated_at_promotion_and_lookup(client):
    from app.api.catalogue import editable
    from app.db.catalogue import get_record, save_records

    name = "safety " + uuid4().hex
    identifier = "synthetic.memory_" + uuid4().hex
    with open_connection(load_settings()) as connection:
        record = editable(get_record(connection, CANONICAL))
        record.update(canonical_id=identifier, canonical_name="MEMORY_TEST", alias_records=[])
        save_records(connection, [record], create_only=True)
    try:
        staging = stage(client, name, canonical_id=identifier)
        check(client.post(f"/api/tier3/staging/{staging}/approve"))
        pending = stage(client, name + " pending", canonical_id=identifier)
        check(client.post(f"/api/canonical-columns/{identifier}/deactivate"))
        scope, _, _ = roster(client, [name])
        assert resolve(client, scope)["suggestions"][0]["resolution"] == "no_match"
        assert client.post(f"/api/tier3/staging/{pending}/approve").status_code == 422
    finally:
        check(client.post(f"/api/canonical-columns/{identifier}/deactivate"))

"""Tier 0 approval uses real SQL snapshots/audit and never calls hosted providers."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection
from app.services import bulk_mapping
from tests.test_cr002_sql import approve, card, confirm, extract, start, upload

pytestmark = pytest.mark.skipif(os.environ.get("RUN_CR002_SQL") != "1", reason="Isolated SQL only")
FIRST = "medicaid.v1.provider_first_name"
LAST = "medicaid.v1.provider_last_name"


@pytest.fixture
def api(monkeypatch, tmp_path):
    from app.ingestion_config import load_ingestion_settings
    from app.main import create_app

    settings = load_settings()
    assert settings["database"] == "agent_parser_cr001_test"
    monkeypatch.setenv("LOCAL_ONLY", "true")
    monkeypatch.setenv("EMBEDDING_MODEL_REVISION", "tier0-no-index-test")
    calls = []

    def unexpected(*args):
        calls.append("provider")
        raise AssertionError("Unexpected model call")

    with TestClient(
        create_app(
            settings=settings,
            ingestion_settings={**load_ingestion_settings(), "storage_dir": tmp_path},
            semantic_embed=unexpected,
            jev_batch_invoke=unexpected,
            qwen_batch_invoke=unexpected,
        )
    ) as client:
        yield client
    assert calls == []


def prepared(api, header, values, schema=None):
    if schema is None:
        _, root = upload(api, content_override=f"{header}\n{values}\n".encode())
    else:
        response = api.post(
            "/api/files",
            files={"file": (f"tier0_{uuid4().hex}.csv", f"{header}\n{values}\n".encode())},
            data={"output_schema_id": schema},
        )
        assert response.status_code == 201, response.text
        file = response.json()
        root = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
    extract(api, root)
    confirm(api, root)
    return root


def teach(api, header, canonicals=(FIRST, LAST), values="Asha,Rao"):
    root = prepared(api, header, values)
    run = start(api, root)
    assert run["status"] == "draft"
    edits = [
        {
            "source_header_id": row["source_header_id"],
            "standardized_col_id": canonical,
            "no_mapping": canonical is None,
        }
        for row, canonical in zip(run["rows"], canonicals, strict=True)
    ]
    draft = api.put(
        f"/api/sheet-runs/{run['run_id']}",
        json={"edit_version": run["edit_version"], "edits": edits},
    )
    assert draft.status_code == 200, draft.text
    result = approve(api, draft.json())
    assert result.status_code == 200, result.text
    assert result.json()["approval_mode"] == "manual"
    return result.json()


@pytest.mark.parametrize("batched", [True, False])
def test_all_tier0_approves_atomically_and_exports(api, monkeypatch, batched):
    monkeypatch.setenv("MAPPING_BATCH_ENABLED", str(batched).lower())
    token = uuid4().hex
    header = f"First name {token},Last name {token}"
    original = teach(api, header)
    root = prepared(api, header, "Maya,Lee")
    run = start(api, root)
    assert run["status"] == "approved"
    assert run["approval_mode"] == "automatic_tier_0"
    assert run["approved_by"] == bulk_mapping.TIER0_APPROVER
    assert run["metrics"]["final_sources"] == {"tier_0": 2}
    assert card(api, root)["mapping"]["approval_mode"] == "automatic_tier_0"
    feed = api.get("/api/sheet-runs/auto-approvals")
    assert feed.status_code == 200
    assert feed.headers["cache-control"] == "no-store"
    notices = {notice["run_id"]: notice for notice in feed.json()}
    assert original["run_id"] not in notices
    assert notices[run["run_id"]].pop("approved_at").endswith("Z")
    assert notices[run["run_id"]] == {
        "run_id": run["run_id"],
        "file_id": run["config"]["file_id"],
        "sheet_id": run["source_sheet_id"],
        "extraction_revision": run["extraction_revision"],
        "filename": card(api, root)["parent_filename"],
        "sheet_name": card(api, root)["sheet_name"],
    }
    assert start(api, root) == run
    export_url = f"/api/sheet-runs/{run['run_id']}/export"
    export = api.get(export_url)
    assert export.status_code == 200
    snapshot = export.json()
    assert snapshot["approval_mode"] == "automatic_tier_0"
    assert [d["tier_used"] for d in snapshot["decisions"]] == ["tier_0", "tier_0"]
    assert all(d["status"] == "approved" for d in snapshot["decisions"])
    assert snapshot["governance"] == []
    assert api.get(export_url + "?format=xlsx").content.startswith(b"PK")
    with open_connection(load_settings()) as conn:
        audits = conn.execute(
            "SELECT actor_type,actor_id FROM agent_mapper.audit_events "
            "WHERE operation_id=? AND event_type='mapping_sheet_approved'",
            run["run_id"],
        ).fetchall()
        assert [tuple(item) for item in audits] == [("system", bulk_mapping.TIER0_APPROVER)]
        for decision in snapshot["decisions"]:
            assert decision["provenance_json"]["approval_mode"] == "automatic_tier_0"
            assert (
                conn.execute(
                    "SELECT COUNT(*) FROM agent_mapper.approved_mapping_memory "
                    "WHERE source_header_id=?",
                    decision["source_header_id"],
                ).fetchone()[0]
                == 0
            )
            assert (
                conn.execute(
                    "SELECT actor_type FROM agent_mapper.audit_events WHERE entity_id=? "
                    "AND event_type LIKE 'mapping_%'",
                    decision["mapping_decision_id"],
                ).fetchone()[0]
                == "system"
            )
    assert (
        api.get(f"/api/sheet-runs/{original['run_id']}/export").json()["approval_mode"] == "manual"
    )
    edited = start(api, root, action="edit", expected_run=run["run_id"])
    assert edited["status"] == "draft" and edited["approval_mode"] is None
    assert api.get(export_url).json() == snapshot
    assert approve(api, edited).json()["approval_mode"] == "manual"


def test_rerun_can_auto_approve_without_replacing_human_decisions(api):
    token = uuid4().hex
    header = f"First name {token},Last name {token}"
    source = teach(api, header)
    root = prepared(api, header, "Maya,Lee")
    replay = start(api, root)
    assert replay["status"] == "approved"
    edit = start(api, root, action="edit", expected_run=replay["run_id"])
    human = approve(api, edit).json()
    assert human["approval_mode"] == "manual"
    manual_export = api.get(f"/api/sheet-runs/{human['run_id']}/export").json()
    rerun = start(api, root, action="rerun", expected_run=human["run_id"])
    assert rerun["approval_mode"] == "automatic_tier_0"
    rerun_export = api.get(f"/api/sheet-runs/{rerun['run_id']}/export").json()
    assert [d["tier_used"] for d in rerun_export["decisions"]] == ["tier_0", "tier_0"]
    with open_connection(load_settings()) as conn:
        for decision in manual_export["decisions"]:
            record = conn.execute(
                "SELECT revision_number,JSON_VALUE(provenance_json,'$.approval_mode') "
                "FROM agent_mapper.mapping_decisions WHERE mapping_decision_id=?",
                decision["mapping_decision_id"],
            ).fetchone()
            assert tuple(record) == (decision["revision_number"], None)
    assert api.get(f"/api/sheet-runs/{human['run_id']}/export").json() == manual_export
    assert start(api, root)["run_id"] == rerun["run_id"]
    assert source["approved_by"] == "synthetic_reviewer"


def test_tier0_replays_approved_no_mapping_and_skips_manual_checks(api, monkeypatch):
    token = uuid4().hex
    header = f"First name {token},Routing note {token}"
    teach(api, header, (FIRST, None), values="Asha,Operations")
    root = prepared(api, header, "18,Delivery")

    def unexpected(*args):
        raise AssertionError("Tier 0 must not invoke manual policy checks")

    monkeypatch.setattr(bulk_mapping, "evaluate_run", unexpected)
    monkeypatch.setattr("app.policy.service.prepare_policy", unexpected)
    monkeypatch.setattr("app.policy.service.evaluate_record", unexpected)
    run = start(api, root)
    assert run["approval_mode"] == "automatic_tier_0"
    assert run["metrics"]["final_sources"] == {"tier_0": 2}
    assert run["metrics"]["no_mapping"] == 1
    export = api.get(f"/api/sheet-runs/{run['run_id']}/export").json()
    assert [d["status"] for d in export["decisions"]] == ["approved", "no_mapping"]
    assert export["governance"] == []
    assert all("governance" not in d["provenance_json"] for d in export["decisions"])


@pytest.mark.parametrize("scenario", ["mixed", "schema", "changed_memory"])
def test_tier0_approval_stays_in_review_when_ineligible(api, monkeypatch, scenario):
    monkeypatch.setenv("MAPPING_BATCH_ENABLED", "true")
    token = uuid4().hex
    header = f"First name {token},Last name {token}"
    original = teach(api, header)
    if scenario == "changed_memory":
        finish = bulk_mapping.finish_run

        def deactivate_before_finalizing(factory, run_id, sheet_id, records, mode):
            # The worker has already selected both Tier 0 mappings. Withdraw one before commit.
            assert bulk_mapping.all_tier0_decisions(records)
            with factory() as conn:
                conn.execute(
                    "UPDATE agent_mapper.approved_mapping_memory SET active=0 "
                    "WHERE source_header_id=?",
                    original["rows"][0]["source_header_id"],
                )
                conn.commit()
            return finish(factory, run_id, sheet_id, records, mode)

        monkeypatch.setattr(bulk_mapping, "finish_run", deactivate_before_finalizing)
    if scenario == "mixed":
        # Simulate a partial legacy memory projection for this exact layout.
        with open_connection(load_settings()) as conn:
            conn.execute(
                "UPDATE agent_mapper.approved_mapping_memory SET active=0 WHERE source_header_id=?",
                original["rows"][1]["source_header_id"],
            )
            conn.commit()
    root = prepared(
        api,
        header,
        "Maya,Lee",
        "MEDICAID_PROVIDER_DEMOGRAPHICS_V2" if scenario == "schema" else None,
    )
    run = start(api, root)
    assert run["status"] == "draft" and run["approval_mode"] is None
    if scenario == "changed_memory":
        assert run["metrics"]["final_sources"] == {"tier_0": 2}
    if scenario == "mixed":
        assert run["metrics"]["final_sources"] == {"tier_0": 1, "needs_review": 1}
    assert api.get(f"/api/sheet-runs/{run['run_id']}/export").status_code == 409

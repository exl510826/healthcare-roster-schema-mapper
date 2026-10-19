"""Regression for approval SQL 2628: full model explanations must survive storage."""

import json
import os
from uuid import uuid4

import pytest

from app.config import load_settings
from app.db.connection import open_connection
from app.reasoning.qwen_schema import validate_qwen_output
from app.services.bulk_mapping import get_run, persist_rows
from tests.test_cr002_followup_sql import api as api
from tests.test_cr002_followup_sql import save_headers, upload
from tests.test_cr002_sql import approve

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_CR002_SQL") != "1", reason="Requires the isolated SQL database"
)


def set_model_summary(run_id, summary):
    assert load_settings()["database"] == "agent_parser_cr001_test"
    with open_connection(load_settings()) as connection:
        run = get_run(connection, run_id)
        row = run["rows"][0]
        assert row["tier_used"] == "slm"
        validated = validate_qwen_output(
            {
                "decision": "map",
                "canonical_id": row["standardized_col_id"],
                "confidence": 0.91,
                "reasoning_summary": summary,
            },
            row["candidates"],
        )
        row["reasoning_summary"] = validated["reasoning_summary"]
        row["recommendation"]["reasoning_summary"] = summary
        row["recommendation"]["qwen"]["reasoning_summary"] = summary
        row["provenance_json"]["original_recommendation"]["reasoning_summary"] = summary
        persist_rows(connection, run_id, run["rows"], "draft")
        connection.commit()


@pytest.mark.parametrize(
    "summary",
    ["A" * 208, "B" * 500, "\U0001f642" * 500],
    ids=["reported-208", "ascii-limit-500", "unicode-limit-500"],
)
def test_full_model_summary_survives_insert_update_audit_and_frozen_export(api, summary):
    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    _, root = upload(api, f"summary_capacity_{token}.csv", f"{token} NPI\n0123456789\n".encode())
    save_headers(api, root)
    response = api.post(root + "/workflow/runs", json={"expected_revision": 1})
    assert response.status_code == 200, response.text
    run_id = response.json()["run_id"]
    original_export = None
    for cycle, value in enumerate([summary, summary[:-1] + "Z"]):
        set_model_summary(run_id, value)
        run = api.get("/api/sheet-runs/" + run_id).json()
        response = approve(api, run)
        assert response.status_code == 200, response.text
        approved = response.json()
        decision = approved["approved_snapshot"]["decisions"][0]
        assert decision["reasoning_summary"] == value
        exported = api.get("/api/sheet-runs/" + run_id + "/export?format=json").json()
        assert exported["decisions"][0]["reasoning_summary"] == value
        with open_connection(load_settings()) as connection:
            saved = connection.execute(
                "SELECT reasoning_summary FROM agent_mapper.mapping_decisions "
                "WHERE source_header_id=?",
                run["rows"][0]["source_header_id"],
            ).fetchone()[0]
            assert saved == value
            audit = connection.execute(
                "SELECT TOP(1) after_state_json FROM agent_mapper.audit_events "
                "WHERE entity_id=? AND event_type='mapping_approved' ORDER BY created_at DESC",
                decision["mapping_decision_id"],
            ).fetchone()
            assert json.loads(audit[0])["reasoning_summary"] == value
        if cycle == 0:
            original_run = run_id
            original_export = exported
            response = api.post(
                root + "/workflow/runs",
                json={"expected_revision": 1, "action": "edit", "expected_run": run_id},
            )
            assert response.status_code == 200, response.text
            run_id = response.json()["run_id"]
    assert (
        api.get("/api/sheet-runs/" + original_run + "/export?format=json").json() == original_export
    )

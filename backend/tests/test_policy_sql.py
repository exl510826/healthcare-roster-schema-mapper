import json
import os
from uuid import uuid4

import pyodbc
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection
from app.main import create_app
from app.policy.store import activate_policy, active_policy

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


def check(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def client():
    with TestClient(create_app()) as value:
        yield value


def roster(client, count=1, value="SYNTHETIC"):
    names = ["policy " + uuid4().hex for _ in range(count)]
    file = check(
        client.post(
            "/api/files",
            files={
                "file": (
                    "phase9_" + uuid4().hex + ".csv",
                    (",".join(names) + "\n" + ",".join([value] * count) + "\n").encode(),
                )
            },
        ),
        201,
    )
    scope = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
    return scope, check(client.post(scope + "/extract", json={"header_row": 0}))["headers"]


def selection(header, **changes):
    return {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": "synthetic.member_id",
        "lob_target_id": "synthetic.demographics",
        "status": "draft",
        "revision_number": 0,
        **changes,
    }


def test_preview_is_readonly_and_requires_single_review_without_calibration(client):
    scope, headers = roster(client, 2)
    values = [selection(header) for header in headers]
    evaluated = check(client.post(scope + "/mapping/evaluate-policy", json={"decisions": values}))[
        "evaluations"
    ]
    assert all(
        item["policy_outcome"] == "needs_review" and item["calibrated_confidence"] is None
        for item in evaluated
    )
    assert any(
        item["rule_id"] == "duplicate_canonical" and item["result"] == "review"
        for item in evaluated[0]["guardrails"]
    )
    assert check(client.get(scope + "/mapping"))["decisions"] == []
    assert (
        client.put(
            scope + "/mapping",
            json={"decisions": [{**item, "status": "approved"} for item in values]},
        ).status_code
        == 409
    )
    saved = check(
        client.put(
            scope + "/mapping", json={"decisions": [selection(headers[0], status="approved")]}
        )
    )["decisions"][0]
    assert (
        saved["status"] == "approved"
        and saved["provenance_json"]["governance"]["policy_outcome"] == "needs_review"
    )


def test_hard_datatype_blocks_approval_but_draft_can_be_corrected(client):
    scope, headers = roster(client, value="true")
    value = selection(headers[0], standardized_col_id="synthetic.member_date_of_birth")
    evaluated = check(client.post(scope + "/mapping/evaluate-policy", json={"decisions": [value]}))[
        "evaluations"
    ][0]
    assert evaluated["policy_outcome"] == "blocked"
    assert (
        client.put(
            scope + "/mapping", json={"decisions": [{**value, "status": "approved"}]}
        ).status_code
        == 409
    )
    draft = check(client.put(scope + "/mapping", json={"decisions": [value]}))["decisions"][0]
    assert (
        draft["status"] == "draft"
        and draft["provenance_json"]["governance"]["policy_outcome"] == "blocked"
    )
    fixed = check(
        client.put(
            scope + "/mapping",
            json={"decisions": [selection(headers[0], revision_number=1, status="approved")]},
        )
    )["decisions"][0]
    assert fixed["status"] == "approved"


def test_override_reason_audited_and_hard_override_rejected(client):
    scope, headers = roster(client, 2)
    check(
        client.put(
            scope + "/mapping", json={"decisions": [selection(header) for header in headers]}
        )
    )
    value = selection(
        headers[0],
        revision_number=1,
        status="approved",
        rule_overrides=[
            {
                "rule_id": "duplicate_canonical",
                "reason": "Reviewed legitimate duplicate source field",
            }
        ],
    )
    saved = check(client.put(scope + "/mapping", json={"decisions": [value]}))["decisions"][0]
    events = check(client.get("/api/mapping-history/" + saved["mapping_decision_id"] + "/events"))[
        "items"
    ]
    event = next(item for item in events if item["event_type"] == "mapping_rule_overridden")
    assert event["actor_id"] == "local_user"
    metadata = event.get("metadata_json", event.get("metadata"))
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    assert metadata["override_reason"] == value["rule_overrides"][0]["reason"]
    assert metadata["mapping_revision_number"] == 2
    invalid = {
        **value,
        "revision_number": 2,
        "rule_overrides": [{"rule_id": "memory_conflict", "reason": "ignore"}],
    }
    assert client.put(scope + "/mapping", json={"decisions": [invalid]}).status_code == 422


def test_policy_switch_preserves_history_and_rejects_stale_client_version(client):
    scope, headers = roster(client)
    saved = check(client.put(scope + "/mapping", json={"decisions": [selection(headers[0])]}))[
        "decisions"
    ][0]
    old_id = saved["provenance_json"]["governance"]["policy_version_id"]
    with open_connection(load_settings()) as connection:
        config = active_policy(connection)["config"]
        new_id = activate_policy(connection, config, "Phase 9 synthetic version transition")
        connection.commit()
    assert new_id != old_id
    assert (
        check(client.get(scope + "/mapping"))["decisions"][0]["provenance_json"]["governance"][
            "policy_version_id"
        ]
        == old_id
    )
    assert (
        client.put(
            scope + "/mapping",
            json={
                "decisions": [
                    selection(
                        headers[0], revision_number=1, status="approved", policy_version_id=old_id
                    )
                ]
            },
        ).status_code
        == 409
    )
    assert check(client.get("/api/policy/status"))["policy_version_id"] == new_id
    with open_connection(load_settings()) as connection:
        with pytest.raises(pyodbc.Error):
            connection.execute(
                "UPDATE agent_mapper.mapping_policy_versions SET policy_name='mutated' "
                "WHERE policy_version_id=?",
                old_id,
            )
        connection.rollback()
        with pytest.raises(pyodbc.Error):
            connection.execute(
                "DELETE agent_mapper.mapping_policy_versions WHERE policy_version_id=?", old_id
            )
        connection.rollback()


def test_stale_extraction_cannot_approve_and_forged_policy_results_are_rejected(client):
    scope, headers = roster(client)
    check(client.post(scope + "/extract", json={"header_row": 0}))
    assert (
        client.put(
            scope + "/mapping", json={"decisions": [selection(headers[0], status="approved")]}
        ).status_code
        == 422
    )
    scope, headers = roster(client)
    for field in ("calibrated_confidence", "policy_outcome", "guardrails", "provenance_json"):
        assert (
            client.put(
                scope + "/mapping", json={"decisions": [selection(headers[0], **{field: "forged"})]}
            ).status_code
            == 422
        )

import hashlib
import os
from uuid import uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection
from app.main import create_app
from app.semantic.config import load_semantic_settings
from app.semantic.index import rebuild_index

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


def connection_factory():
    return open_connection(load_settings())


def embed(texts, settings):
    return [
        np.random.default_rng(int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)).normal(
            size=settings["dimension"]
        )
        for text in texts
    ]


def check(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def make_client(monkeypatch):
    monkeypatch.setenv("LOCAL_ONLY", "false")
    monkeypatch.setenv("EMBEDDING_MODEL_REVISION", "phase8-synthetic-" + uuid4().hex)
    assert rebuild_index(connection_factory, load_semantic_settings(), embed)["status"] == "ready"
    clients = []

    def make(mode="clear", decision="map"):
        calls = []

        def jev(payload, candidates, settings):
            calls.append("jev")
            if mode in {"unavailable", "invalid", "timeout"}:
                return {"status": mode}
            candidate = next(
                item for item in candidates if item["canonical_id"].startswith("synthetic.")
            )
            return {
                "status": "ok",
                "decision": decision,
                "canonical_id": candidate["canonical_id"] if decision == "map" else None,
                "probability": 0.95 if mode == "clear" else 0.5,
                "runner_up_probability": 0.02 if mode == "clear" else 0.45,
                "raw_choice": candidate["canonical_id"]
                if decision == "map"
                else "NO_VALID_MAPPING",
                "model": "jev-test",
            }

        def qwen(messages, candidates, settings):
            calls.append("qwen")
            if mode == "both_failed":
                raise TimeoutError("PRIVATE_PROVIDER_ERROR")
            candidate = next(
                item for item in candidates if item["canonical_id"].startswith("synthetic.")
            )
            return {
                "decision": decision,
                "canonical_id": candidate["canonical_id"] if decision == "map" else None,
                "confidence": 0.91,
                "reasoning_summary": "Synthetic candidate matches the header.",
            }

        if mode == "both_failed":

            def jev(*_):
                calls.append("jev")
                return {"status": "unavailable"}

        client = TestClient(create_app(semantic_embed=embed, jev_invoke=jev, qwen_invoke=qwen))
        client.__enter__()
        clients.append(client)
        return client, calls

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def roster(client, header=None):
    header = header or "phase8 unresolved " + uuid4().hex
    file = check(
        client.post(
            "/api/files",
            files={
                "file": (
                    f"MEDICAID_TX_R{uuid4().hex}_Example_20261017T120000.csv",
                    (header + "\nSYNTHETIC_PRIVATE_SAMPLE\n").encode(),
                )
            },
        ),
        201,
    )
    scope = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
    header = check(client.post(scope + "/extract", json={"header_row": 0}))["headers"][0]
    return scope, header


def reason(client, scope, header):
    return check(
        client.post(scope + "/reason", json={"source_header_id": header["source_header_id"]})
    )


def selection(header, result, **changes):
    return {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": result["canonical_id"],
        "lob_target_id": result.get("default_lob_target_id"),
        "status": "draft",
        "revision_number": 0,
        "accept_ai": True,
        "recommendation_token": result["recommendation_token"],
        **changes,
    }


@pytest.mark.parametrize(
    "mode,expected",
    [("clear", "jev"), ("ambiguous", "slm"), ("unavailable", "slm"), ("timeout", "slm")],
)
def test_human_acceptance_saves_verified_ai_provenance_without_more_paid_calls(
    make_client, mode, expected
):
    client, calls = make_client(mode)
    scope, header = roster(client)
    result = reason(client, scope, header)
    assert result["recommendation_source"] == ("jev" if expected == "jev" else "qwen")
    assert calls == (["jev"] if expected == "jev" else ["jev", "qwen"])
    assert result["default_lob_target_id"] == "synthetic.demographics"
    assert check(client.get(scope + "/mapping"))["decisions"] == []
    saved = check(client.put(scope + "/mapping", json={"decisions": [selection(header, result)]}))[
        "decisions"
    ][0]
    assert (
        saved["tier_used"] == expected
        and saved["confidence"] is None
        and saved["reviewed_at"] is None
    )
    assert (
        saved["provenance_json"]["original_recommendation"]["canonical_id"]
        == result["canonical_id"]
    )
    assert (
        saved["provenance_json"]["semantic_index_version_id"] == result["semantic_index_version_id"]
    )
    assert calls == (["jev"] if expected == "jev" else ["jev", "qwen"])
    # After reload, human approval retains original AI provenance without re-invocation.
    approved = check(
        client.put(
            scope + "/mapping",
            json={
                "decisions": [
                    {
                        "source_header_id": header["source_header_id"],
                        "standardized_col_id": saved["standardized_col_id"],
                        "lob_target_id": saved["lob_target_id"],
                        "status": "approved",
                        "revision_number": 1,
                    }
                ]
            },
        )
    )["decisions"][0]
    assert approved["tier_used"] == expected and {
        k: v for k, v in approved["provenance_json"].items() if k != "governance"
    } == {k: v for k, v in saved["provenance_json"].items() if k != "governance"}
    with connection_factory() as connection:
        staged = connection.execute(
            "SELECT review_status,decision_source FROM agent_mapper.tier3_mapping_staging "
            "WHERE tier3_staging_id=?",
            result["tier3_staging_id"],
        ).fetchone()
        assert staged[0] == "pending" and staged[1] in {"jev", "qwen"}


def test_manual_override_and_lob_override_keep_original_ai_evidence(make_client):
    client, _ = make_client()
    scope, header = roster(client)
    result = reason(client, scope, header)
    other = (
        "synthetic.member_id"
        if result["canonical_id"] != "synthetic.member_id"
        else "synthetic.member_first_name"
    )
    value = selection(header, result, standardized_col_id=other, accept_ai=False)
    saved = check(client.put(scope + "/mapping", json={"decisions": [value]}))["decisions"][0]
    assert saved["tier_used"] == "manual"
    assert (
        saved["provenance_json"]["original_recommendation"]["canonical_id"]
        == result["canonical_id"]
    )
    scope, header = roster(client)
    result = reason(client, scope, header)
    workspace = check(client.get(scope + "/mapping"))
    alternative = next(
        item["lob_target_id"]
        for item in workspace["lob_targets"]
        if item["lob_target_id"] != "synthetic.demographics"
    )
    value = selection(header, result, lob_target_id=alternative, lob_target_override=True)
    saved = check(client.put(scope + "/mapping", json={"decisions": [value]}))["decisions"][0]
    assert saved["tier_used"] == "manual" and saved["lob_target_id"] == alternative
    assert saved["provenance_json"]["lob_selection"]["human_override"] is True


@pytest.mark.parametrize("mode", ["clear", "ambiguous"])
def test_negative_ai_discovery_is_staged_and_requires_human_confirmation(make_client, mode):
    client, _ = make_client(mode, "no_valid_mapping")
    scope, header = roster(client)
    result = reason(client, scope, header)
    assert result["canonical_id"] is None and result["default_lob_target_id"] is None
    assert result["tier3_staging_id"]
    saved = check(client.put(scope + "/mapping", json={"decisions": [selection(header, result)]}))[
        "decisions"
    ][0]
    assert saved["status"] == "draft" and saved["reviewed_at"] is None
    assert saved["standardized_col_id"] is None and saved["lob_target_id"] is None


def test_pending_deduplication_rejection_retention_and_registry_isolation(make_client):
    client, _ = make_client()
    scope, header = roster(client)
    first, second = reason(client, scope, header), reason(client, scope, header)
    assert first["tier3_staging_id"] == second["tier3_staging_id"]
    with connection_factory() as connection:
        assert (
            connection.execute(
                "SELECT occurrence_count FROM agent_mapper.tier3_mapping_staging "
                "WHERE tier3_staging_id=?",
                first["tier3_staging_id"],
            ).fetchone()[0]
            == 2
        )
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.tier3_mapping_registry "
                "WHERE approved_from_staging_id=?",
                first["tier3_staging_id"],
            ).fetchone()[0]
            == 0
        )
    check(client.post(f"/api/tier3/staging/{first['tier3_staging_id']}/reject"))
    third = reason(client, scope, header)
    assert third["tier3_staging_id"] != first["tier3_staging_id"]


def test_forged_evidence_is_rejected_and_both_ai_failures_leave_manual_working(make_client):
    client, _ = make_client()
    scope, header = roster(client)
    result = reason(client, scope, header)
    for extra in ({"provenance_json": {}}, {"tier_used": "jev"}, {"jev_probability": 1}):
        assert (
            client.put(
                scope + "/mapping", json={"decisions": [selection(header, result, **extra)]}
            ).status_code
            == 422
        )
    assert (
        client.put(
            scope + "/mapping",
            json={
                "decisions": [
                    selection(
                        header, result, recommendation_token=result["recommendation_token"] + "x"
                    )
                ]
            },
        ).status_code
        == 409
    )
    failed, _ = make_client("both_failed")
    scope, header = roster(failed)
    result = reason(failed, scope, header)
    assert result["decision"] == "needs_review" and len(result["candidates"]) == 5
    assert result["tier3_staging_id"] is None and "PRIVATE" not in str(result)
    saved = check(
        failed.put(
            scope + "/mapping",
            json={
                "decisions": [
                    {
                        "source_header_id": header["source_header_id"],
                        "standardized_col_id": "synthetic.member_id",
                        "lob_target_id": None,
                        "status": "draft",
                        "revision_number": 0,
                    }
                ]
            },
        )
    )["decisions"][0]
    assert saved["tier_used"] == "manual" and saved["lob_target_id"] == "synthetic.demographics"


def test_human_promotion_is_separate_and_reusable_registry_blocks_new_ai(make_client):
    client, calls = make_client()
    scope, header = roster(client)
    result = reason(client, scope, header)
    stage = result["tier3_staging_id"]
    promoted = check(client.post(f"/api/tier3/staging/{stage}/approve"))
    assert promoted["review_status"] == "approved" and promoted["tier3_mapping_id"]
    again = reason(client, scope, header)
    assert again["retrieval_status"] == "memory_resolved" and calls == ["jev"]


def test_stale_ai_acceptance_is_blocked_but_explicit_manual_override_keeps_history(make_client):
    from app.api.catalogue import editable

    client, calls = make_client()
    scope, header = roster(client)
    result = reason(client, scope, header)
    original = check(client.get("/api/canonical-columns/synthetic.member_id"))
    changed = {**editable(original), "description": original["description"] + " Phase8 stale test."}
    try:
        check(client.put("/api/canonical-columns/synthetic.member_id", json=changed))
        assert (
            client.put(
                scope + "/mapping", json={"decisions": [selection(header, result)]}
            ).status_code
            == 409
        )
        chosen = (
            "synthetic.member_first_name"
            if result["canonical_id"] == "synthetic.member_id"
            else "synthetic.member_id"
        )
        saved = check(
            client.put(
                scope + "/mapping",
                json={
                    "decisions": [
                        selection(header, result, standardized_col_id=chosen, accept_ai=False)
                    ]
                },
            )
        )["decisions"][0]
        assert saved["tier_used"] == "manual"
        assert saved["provenance_json"]["recommendation_evidence"] == "historical"
        assert (
            saved["provenance_json"]["original_recommendation"]["canonical_id"]
            == result["canonical_id"]
        )
        assert calls == ["jev"]
    finally:
        check(client.put("/api/canonical-columns/synthetic.member_id", json=editable(original)))

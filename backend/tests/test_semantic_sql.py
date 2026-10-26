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
from app.semantic.evaluation import evaluate_retrieval
from app.semantic.index import rebuild_index

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]
LOB = "synthetic.demographics"


def check(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def connection_factory():
    return open_connection(load_settings())


def synthetic_embed(texts, settings):
    return [
        np.random.default_rng(int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)).normal(
            size=settings["dimension"]
        )
        for text in texts
    ]


@pytest.fixture
def semantic(monkeypatch):
    # Fake vectors are explicitly identified by a synthetic test revision, never
    # represented as the real deployed Qwen revision.
    monkeypatch.setenv("EMBEDDING_MODEL_REVISION", "synthetic-test-" + uuid4().hex)
    settings = load_semantic_settings()
    built = rebuild_index(connection_factory, settings, synthetic_embed)
    assert built["status"] == "ready"
    with TestClient(create_app(semantic_embed=synthetic_embed)) as client:
        yield client, settings, built


def roster(client, name=None):
    name = name or "semantic " + uuid4().hex
    file = check(
        client.post(
            "/api/files",
            files={
                "file": (
                    f"MEDICAID_TX_R{uuid4().hex}_Example_20261016T183000.csv",
                    (name + "\nSENSITIVE_SYNTHETIC_SAMPLE\n").encode(),
                )
            },
        ),
        201,
    )
    scope = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
    header = check(client.post(scope + "/extract", json={"header_row": 0}))["headers"][0]
    return scope, header


def request_for(header, canonical, revision=0, **extra):
    return {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": canonical,
        "lob_target_id": LOB,
        "lob_target_override": True,
        "status": "draft",
        "revision_number": revision,
        **extra,
    }


def test_index_persistence_identity_bytes_and_idempotence(semantic):
    client, settings, index = semantic

    def must_not_embed(*_):
        raise AssertionError("An unchanged ready index must be reused.")

    again = rebuild_index(connection_factory, settings, must_not_embed)
    assert (
        again["semantic_index_version_id"] == index["semantic_index_version_id"] and again["reused"]
    )
    status = check(client.get("/api/semantic/status"))
    assert status["status"] == "ready" and status["embedding_dimension"] == 1024
    with connection_factory() as connection:
        records = connection.execute(
            "SELECT embedding_dimension,embedding_dtype,embedding_vector FROM "
            "agent_mapper.canonical_embeddings WHERE semantic_index_version_id=?",
            index["semantic_index_version_id"],
        ).fetchall()
        assert len(records) == index["canonical_count"]
        for dimension, dtype, vector in records:
            assert dimension == 1024 and dtype == "float32" and len(vector) == 4096
            assert np.linalg.norm(np.frombuffer(vector, dtype="<f4")) == pytest.approx(1)


def test_retrieval_is_readonly_selection_provenance_is_system_owned(semantic):
    client, _, index = semantic
    scope, header = roster(client)
    first = check(client.post(scope + "/semantic/retrieve"))
    assert first == check(client.post(scope + "/semantic/retrieve"))
    row = first["rows"][0]
    assert row["retrieval_status"] == "semantic_retrieved"
    assert len(row["candidates"]) == 5
    assert all(c["retrieval_method"] == "bm25-cosine-rrf-v1" for c in row["candidates"])
    assert all(c["retrieval_window"] == 10 for c in row["candidates"])
    assert all(c["rrf_score"] > 0 for c in row["candidates"])
    assert check(client.get(scope + "/mapping"))["decisions"] == []
    chosen = next(
        candidate
        for candidate in row["candidates"]
        if check(client.get(f"/api/canonical-columns/{candidate['canonical_id']}/lob-default"))[
            "default_lob_target_id"
        ]
    )
    target = check(client.get(f"/api/canonical-columns/{chosen['canonical_id']}/lob-default"))[
        "default_lob_target_id"
    ]
    value = request_for(
        header,
        chosen["canonical_id"],
        accept_semantic=True,
        lob_target_id=target,
        lob_target_override=False,
    )
    for extra in (
        {"semantic_index_version_id": "forged"},
        {"candidate_rank": 1},
        {"similarity_score": 1},
        {"provenance_json": {"source": "semantic_retrieval"}},
        {"tier_used": "semantic"},
    ):
        assert (
            client.put(scope + "/mapping", json={"decisions": [{**value, **extra}]}).status_code
            == 422
        )
    saved = check(client.put(scope + "/mapping", json={"decisions": [value]}))["decisions"][0]
    assert (
        saved["status"] == "draft"
        and saved["tier_used"] == "manual"
        and saved["confidence"] is None
    )
    assert saved["reasoning_summary"] == "Manually selected from semantic Top-K candidates."
    expected_provenance = {
        "source": "semantic_retrieval",
        "selected_by": "user",
        "semantic_index_version_id": index["semantic_index_version_id"],
        "candidate_rank": chosen["rank"],
        "similarity_score": chosen["similarity_score"],
    }
    assert all(saved["provenance_json"][key] == value for key, value in expected_provenance.items())
    assert saved["provenance_json"]["retrieval_evidence"]["rrf_score"] == chosen["rrf_score"]
    with connection_factory() as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.approved_mapping_memory WHERE "
                "mapping_decision_id=?",
                saved["mapping_decision_id"],
            ).fetchone()[0]
            == 0
        )
    # Explicit manual selection clears semantic provenance even if IDs are unchanged.
    manual = check(
        client.put(
            scope + "/mapping",
            json={
                "decisions": [
                    request_for(
                        header,
                        chosen["canonical_id"],
                        1,
                        lob_target_id=target,
                        lob_target_override=False,
                    )
                ]
            },
        )
    )["decisions"][0]
    assert not (manual["provenance_json"] or {}).get("source") and manual["revision_number"] == 2
    events = check(client.get(f"/api/mapping-history/{saved['mapping_decision_id']}/events"))[
        "items"
    ]
    assert events[0]["after_state"]["provenance_json"]["candidate_rank"] == chosen["rank"]


def test_catalogue_change_marks_stale_blocks_retrieval_and_semantic_save(semantic):
    client, settings, index = semantic
    scope, header = roster(client)
    candidate = check(client.post(scope + "/semantic/retrieve"))["rows"][0]["candidates"][0]
    target = check(client.get(f"/api/canonical-columns/{candidate['canonical_id']}/lob-default"))[
        "default_lob_target_id"
    ]
    record = check(client.get("/api/canonical-columns/synthetic.member_id"))
    from app.api.catalogue import editable

    payload = editable(record)
    payload["description"] += " Synthetic Phase 7 version test."
    try:
        check(client.put("/api/canonical-columns/synthetic.member_id", json=payload))
        assert check(client.get("/api/semantic/status"))["status"] == "stale"
        with connection_factory() as connection:
            assert (
                connection.execute(
                    "SELECT status FROM agent_mapper.semantic_index_versions WHERE "
                    "semantic_index_version_id=?",
                    index["semantic_index_version_id"],
                ).fetchone()[0]
                == "stale"
            )
        unavailable = check(client.post(scope + "/semantic/retrieve"))["rows"][0]
        assert (
            unavailable["retrieval_status"] == "semantic_unavailable"
            and not unavailable["candidates"]
        )
        assert (
            client.put(
                scope + "/mapping",
                json={
                    "decisions": [
                        request_for(
                            header,
                            candidate["canonical_id"],
                            accept_semantic=True,
                            lob_target_id=target,
                            lob_target_override=False,
                        )
                    ]
                },
            ).status_code
            == 409
        )
        assert (
            client.put(
                scope + "/mapping",
                json={
                    "decisions": [
                        request_for(
                            header,
                            candidate["canonical_id"],
                            lob_target_id=target,
                            lob_target_override=False,
                        )
                    ]
                },
            ).status_code
            == 200
        )
        assert rebuild_index(connection_factory, settings, synthetic_embed)["status"] == "ready"
    finally:
        check(client.put("/api/canonical-columns/synthetic.member_id", json=editable(record)))


def test_failed_model_preserves_startup_manual_memory_and_no_false_provenance(
    semantic, monkeypatch
):
    client, settings, _ = semantic

    def broken(*_):
        raise TimeoutError("SENSITIVE_PROVIDER_EXCEPTION")

    with TestClient(create_app(semantic_embed=broken)) as failed:
        assert check(failed.get("/api/health"))["database"] == "connected"
        assert check(failed.get("/api/semantic/status"))["status"] == "model_unavailable"
        scope, header = roster(failed)
        result = check(failed.post(scope + "/semantic/retrieve"))
        assert result["rows"][0]["retrieval_status"] == "semantic_unavailable"
        assert "SENSITIVE_PROVIDER_EXCEPTION" not in str(result)
        assert failed.post(scope + "/memory/resolve").status_code == 200
        assert (
            failed.put(
                scope + "/mapping", json={"decisions": [request_for(header, "synthetic.member_id")]}
            ).status_code
            == 200
        )
    broken_settings = {**settings, "revision": "missing-test-" + uuid4().hex}
    assert rebuild_index(connection_factory, broken_settings, broken)["status"] == "failed"


def test_memory_match_and_conflict_block_model_calls_in_api(semantic):
    client, _, _ = semantic
    name = "memory bypass " + uuid4().hex
    source, source_header = roster(client, name)
    check(
        client.put(
            source + "/mapping",
            json={
                "decisions": [request_for(source_header, "synthetic.member_id", status="approved")]
            },
        )
    )
    target, target_header = roster(client, name)

    calls = []

    def forbidden(*args):
        calls.append(args)
        raise AssertionError("Memory-resolved/conflict rows cannot call embeddings.")

    with TestClient(create_app(semantic_embed=forbidden)) as blocked:
        assert (
            check(blocked.post(target + "/semantic/retrieve"))["rows"][0]["retrieval_status"]
            == "memory_resolved"
        )
        check(
            blocked.put(
                target + "/mapping",
                json={
                    "decisions": [
                        request_for(target_header, "synthetic.member_first_name", status="approved")
                    ]
                },
            )
        )
        third, _ = roster(blocked, name)
        assert (
            check(blocked.post(third + "/semantic/retrieve"))["rows"][0]["retrieval_status"]
            == "memory_conflict"
        )
    assert calls == []


def test_catalogue_change_during_build_cannot_publish_old_index(semantic):
    client, settings, _ = semantic
    record = check(client.get("/api/canonical-columns/synthetic.member_id"))
    from app.api.catalogue import editable

    changed = False

    def change_during_embed(texts, configuration):
        nonlocal changed
        if not changed:
            changed = True
            payload = editable(record)
            payload["description"] += " Synthetic concurrent build edit."
            check(client.put("/api/canonical-columns/synthetic.member_id", json=payload))
        return synthetic_embed(texts, configuration)

    try:
        result = rebuild_index(
            connection_factory,
            {**settings, "revision": "build-race-" + uuid4().hex},
            change_during_embed,
        )
        assert result["status"] == "stale"
        with connection_factory() as connection:
            assert (
                connection.execute(
                    "SELECT COUNT(*) FROM agent_mapper.canonical_embeddings WHERE "
                    "semantic_index_version_id=?",
                    result["semantic_index_version_id"],
                ).fetchone()[0]
                == 0
            )
    finally:
        check(client.put("/api/canonical-columns/synthetic.member_id", json=editable(record)))


def test_evaluation_command_service_produces_metrics_without_embedding_labels(semantic):
    client, settings, index = semantic
    scope, header = roster(client)
    check(
        client.put(
            scope + "/mapping",
            json={"decisions": [request_for(header, "synthetic.member_id", status="approved")]},
        )
    )
    result = evaluate_retrieval(connection_factory, settings, synthetic_embed, limit=1)
    assert result["semantic_index_version_id"] == index["semantic_index_version_id"]
    assert result["label_count"] == 1 and result["requested_limit"] == 1
    for key in ("recall_at_1", "recall_at_3", "recall_at_5", "mrr"):
        assert 0 <= result[key] <= 1
    assert result["mean_latency_ms"] >= 0 and result["p95_latency_ms"] >= 0
    # MRR uses the full catalogue ranking even when the target is below Top-K.
    assert result["mrr"] > 0

"""No network or paid inference: exercise real batch contracts, routing and validation."""

import json

import httpx
import pytest

from app.reasoning.batch import (
    invoke_jev_batch,
    iter_batch_decisions,
    jev_batch_payload,
    normalize_jev_batch,
    qwen_batch_prompt,
    qwen_batch_schema,
    qwen_results,
)
from app.reasoning.config import load_reasoning_settings
from app.services.batch_workflow import batch_retrieval
from app.services.bulk_mapping import run_metrics


def test_batch_resumes_same_shortlist_but_refreshes_changed_evidence(monkeypatch):
    def retrieve(prepared, settings, embed):
        return {"rows": [
            {"source_header_id": key, "candidates": ["fresh"]}
            for key in prepared["eligible"]
        ]}

    monkeypatch.setattr("app.services.batch_workflow.retrieve_prepared", retrieve)
    rows = [
        {"source_header_id": "saved", "candidate_stamp": ["current", 5], "candidates": ["old"]},
        {"source_header_id": "removed", "candidate_stamp": ["current", 5], "candidates": ["old"]},
    ]
    prepared = {
        "index": {"semantic_index_version_id": "current"},
        "eligible": {"saved", "new"},
    }
    result, _ = batch_retrieval(prepared, rows, {"top_k": 5}, None)
    assert {key: row["candidates"] for key, row in result.items()} == {
        "saved": ["old"], "new": ["fresh"],
    }
    result, _ = batch_retrieval(prepared, rows, {"top_k": 3}, None)
    assert result["saved"]["candidates"] == ["fresh"]


def config(**extra):
    return {
        **load_reasoning_settings(),
        "local_only": False,
        "jev_enabled": True,
        "jev_key": "synthetic-only",
        "jev_batch_size": 4,
        "qwen_batch_size": 3,
        **extra,
    }


def items(count=6):
    return [
        {
            "source_header_id": f"source-{i}",
            "header": {
                "raw_header": f"Header {i}",
                "normalized_header": f"header {i}",
                "inferred_data_type": "string",
                "neighbor_headers": {},
                "sample_values": ["PRIVATE_SAMPLE"],
            },
            "candidates": [
                {
                    "canonical_id": f"canonical-{i}",
                    "canonical_name": f"COL_{i}",
                    "description": "Synthetic definition",
                    "business_definition": "Meaning",
                    "data_type": "string",
                    "rank": 1,
                    "aliases": [],
                }
            ],
        }
        for i in range(count)
    ]


def answer(item, uncertain=False):
    choice = "NEEDS_REVIEW" if uncertain else item["candidates"][0]["canonical_id"]
    options = [item["candidates"][0]["canonical_id"], "NO_VALID_MAPPING", "NEEDS_REVIEW"]
    return {
        "type": "choice",
        "choice": choice,
        "probabilities": {o: 0.96 if o == choice else 0.02 for o in options},
    }


def local_answer(item):
    return {
        "decision": "map",
        "canonical_id": item["candidates"][0]["canonical_id"],
        "confidence": 0.9,
        "reasoning_summary": "Synthetic batch evidence.",
    }


def test_batches_route_only_uncertain_headers_to_local_model():
    calls = {"jev": [], "qwen": []}

    def jev(payload, group, settings, request_id):
        calls["jev"].append((request_id, [r["source_header_id"] for r in group]))
        assert len(payload["questions"]) <= 4
        assert "PRIVATE_SAMPLE" in json.dumps(payload)
        return {
            "model": "synthetic-jev",
            "answers": {
                f"h{i}": answer(item, int(item["source_header_id"].split("-")[1]) >= 3)
                for i, item in enumerate(group)
            },
            "usage": {"input_tokens": 100},
        }

    def qwen(messages, group, settings):
        calls["qwen"].append([r["source_header_id"] for r in group])
        assert "PRIVATE_SAMPLE" in json.dumps(messages)
        return {f"h{i}": local_answer(item) for i, item in enumerate(group)}

    events = list(iter_batch_decisions(items(), {}, config(), "run-1", jev, qwen))
    results = [r for e in events for r in e.get("results", [])]
    assert len(results) == 6 and len(calls["jev"]) == 2
    assert calls["qwen"] == [["source-3", "source-4", "source-5"]]
    assert [r["result"]["recommendation_source"] for r in results] == ["jev"] * 3 + ["qwen"] * 3
    rows = [
        {
            "status": "draft",
            "processing_status": "done",
            "tier_used": "jev" if r["result"]["recommendation_source"] == "jev" else "slm",
            "standardized_col_id": r["result"]["canonical_id"],
            "provenance_json": {"batch_requests": r["result"]["batch_requests"]},
        }
        for r in results
    ]
    metrics = run_metrics({"rows": rows})
    assert metrics["attempts"]["jev_attempted"] == 2
    assert metrics["attempts"]["qwen_attempted"] == 1
    assert metrics["final_sources"] == {"jev": 3, "slm": 3}


def test_invalid_local_row_retries_only_that_row_and_keeps_other_results():
    calls = []

    def invoke(messages, group, settings):
        calls.append([i["source_header_id"] for i in group])
        if len(calls) == 1:
            return {
                "h0": {
                    **local_answer(group[0]),
                    "canonical_id": group[1]["candidates"][0]["canonical_id"],
                },
                "h1": local_answer(group[1]),
            }
        assert "previous output failed validation" in messages[-1][1]
        return {"h0": local_answer(group[0])}

    result, requests = qwen_results(items(2), {}, config(), invoke, "seed")
    assert calls == [["source-0", "source-1"], ["source-0"]]
    assert result["source-0"]["attempt_count"] == 2
    assert result["source-1"]["attempt_count"] == 1
    assert requests[1]["header_ids"] == ["source-0"]


def test_missing_jev_answer_does_not_poison_other_header():
    rows = items(2)
    result = normalize_jev_batch({"model": "jev-test", "answers": {"h0": answer(rows[0])}}, rows)
    assert result["source-0"]["status"] == "ok"
    assert result["source-1"]["status"] == "invalid"


def test_disabled_jev_uses_local_batches_and_empty_work_does_not_call_models():
    def forbidden(*_):
        pytest.fail("Hosted JEV must not be called")

    calls = []

    def local(messages, group, settings):
        calls.append(len(group))
        return {f"h{i}": local_answer(item) for i, item in enumerate(group)}

    events = list(
        iter_batch_decisions(items(7), {}, config(local_only=True), "run", forbidden, local)
    )
    assert calls == [3, 3, 1]
    assert len([r for e in events for r in e.get("results", [])]) == 7
    assert list(iter_batch_decisions([], {}, config(), "empty", forbidden, forbidden)) == []


def test_jev_transport_sends_one_request_with_stable_idempotency_and_independent_answers(
    monkeypatch,
):
    rows = items(2)
    payload = jev_batch_payload(rows, {}, config())
    real_client = httpx.Client
    seen = []

    def transport(request):
        seen.append(request)
        assert request.url == httpx.URL("https://api.typesafe.ai/v1/systemone")
        assert request.headers["Authorization"] == "Bearer synthetic-only"
        body = json.loads(request.content)
        assert len(body["questions"]) == 2
        return httpx.Response(
            200,
            json={
                "model": "jev-test",
                "answers": {
                    f"h{i}": {**answer(item), "confidence": 0.96} for i, item in enumerate(rows)
                },
                "usage": {"input_tokens": 100, "output_tokens": 12},
            },
        )

    monkeypatch.setattr(
        "app.reasoning.batch.httpx.Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(transport), **kwargs),
    )
    result = invoke_jev_batch(payload, rows, config(), "stable-id")
    assert len(seen) == 1 and seen[0].headers["Idempotency-Key"] == "stable-id"
    decision = normalize_jev_batch(result, rows)["source-1"]
    assert decision["canonical_id"] == "canonical-1"
    assert decision["confidence"] == 0.96 and decision["input_tokens"] == 100


def test_batch_schema_has_separate_candidate_enums_and_bounded_context():
    rows = items(3)
    rows[0]["header"]["raw_header"] = "X" * 100000
    schema = qwen_batch_schema(rows)
    assert schema["properties"]["h0"]["properties"]["canonical_id"]["enum"] == [None, "canonical-0"]
    assert schema["properties"]["h1"]["properties"]["canonical_id"]["enum"] == [None, "canonical-1"]
    assert len(json.dumps(qwen_batch_prompt(rows, {}))) < 12000
    with pytest.raises(ValueError):
        jev_batch_payload(items(9), {}, config())


def test_saved_jev_checkpoint_resumes_only_local_stage_without_paid_retry():
    row = items(1)[0]
    row["jev_checkpoint"] = {
        "value": {"status": "ok", "decision": "needs_review"},
        "reason": "ambiguous",
        "requests": [],
    }

    def forbidden(*_):
        pytest.fail("A saved JEV checkpoint must not be invoked again")

    def local(messages, group, settings):
        return {"h0": local_answer(group[0])}

    events = list(iter_batch_decisions([row], {}, config(), "resume", forbidden, local))
    assert [e["stage"] for e in events if e["event"] == "start"] == ["qwen"]
    assert events[-1]["results"][0]["result"]["recommendation_source"] == "qwen"


def test_local_budget_failure_does_not_claim_a_provider_request():
    def forbidden(*_):
        pytest.fail("Oversized contexts must not reach the model")

    outcomes, requests = qwen_results(items(3), {}, config(num_ctx=1), forbidden, "limit")
    assert requests == []
    assert all(
        o["status"] == "context_limit" and o["attempt_count"] == 0 for o in outcomes.values()
    )

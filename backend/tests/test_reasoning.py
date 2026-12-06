import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.db.lob_defaults import resolve_default, validate_lob_selection
from app.reasoning.config import load_reasoning_settings
from app.reasoning.decision import decide_header
from app.reasoning.jev import build_jev_payload, invoke_jev, normalize_jev_output
from app.reasoning.provenance import sign_evidence, verify_evidence
from app.reasoning.qwen_ollama import decide_qwen, invoke_local_qwen
from app.reasoning.qwen_prompt import build_qwen_prompt
from app.reasoning.qwen_schema import validate_qwen_output
from app.reasoning.routing import escalation_reason


def candidates():
    return [
        {
            "canonical_id": name,
            "canonical_name": name.upper(),
            "description": name,
            "business_definition": name,
            "domain": "Member",
            "data_type": "string",
            "rank": rank,
            "similarity_score": 0.5,
            "aliases": [],
            "abbreviations": [],
            "negative_keywords": ["Metadata only"],
            "valid_lob_target_ids": [],
        }
        for rank, name in enumerate(("a", "b"), 1)
    ]


def settings():
    return load_reasoning_settings(
        {"TYPESAFE_API_KEY": "test-secret", "JEV_ENABLED": "true", "LOCAL_ONLY": "false"}
    )


def jev_result(choice="a", probability=0.95, runner=0.03):
    return {
        "status": "ok",
        "decision": "map" if choice == "a" else choice,
        "canonical_id": "a" if choice == "a" else None,
        "probability": probability,
        "runner_up_probability": runner,
        "model": "jev-test",
        "raw_choice": choice,
    }


def qwen_result(**changes):
    return {
        "decision": "map",
        "canonical_id": "b",
        "confidence": 0.9,
        "reasoning_summary": "The header matches this candidate.",
        **changes,
    }


def test_hosted_payload_is_allowlisted_and_bounded():
    header = {
        "normalized_header": "member id",
        "raw_header": "PRIVATE_RAW",
        "inferred_data_type": "string",
        "sample_values": ["PRIVATE_SAMPLE"],
        "neighbor_headers": {"left": "date-of-birth", "right": "name"},
    }
    context = {
        "lob": "MEDICAID",
        "state": "TX",
        "provider_name": "PRIVATE_PROVIDER",
        "roster_id": "PRIVATE_ROSTER",
    }
    payload = build_jev_payload(header, context, candidates(), settings())
    assert "PRIVATE_RAW" not in json.dumps(payload)
    assert "PRIVATE_PROVIDER" not in json.dumps(payload)
    assert "PRIVATE_ROSTER" not in json.dumps(payload)
    assert payload["state"]["sample_values"] == ["PRIVATE_SAMPLE"]
    assert "Metadata only" not in json.dumps(payload)
    assert set(payload["questions"]["mapping"]["criteria"]) == {
        "a",
        "b",
        "NO_VALID_MAPPING",
        "NEEDS_REVIEW",
    }
    assert payload["state"]["left_neighbor"] == "date of birth"
    local = json.dumps(build_qwen_prompt(header, context, candidates(), {"status": "unavailable"}))
    assert "PRIVATE_SAMPLE" in local and "PRIVATE_PROVIDER" in local
    assert "Metadata only" in local
    assert "untrusted" in local and "evidence only" in local


@pytest.mark.parametrize("choice", ["a", "NO_VALID_MAPPING", "NEEDS_REVIEW"])
def test_jev_response_validation(choice):
    probabilities = {key: 0.01 for key in ("a", "b", "NO_VALID_MAPPING", "NEEDS_REVIEW")}
    probabilities[choice] = 0.97
    body = {
        "model": "jev-test",
        "answers": {
            "mapping": {"type": "choice", "choice": choice, "probabilities": probabilities}
        },
    }
    parsed = normalize_jev_output(body, candidates())
    assert parsed["probability"] == 0.97 and parsed["runner_up_probability"] == 0.01
    body["answers"]["mapping"]["choice"] = "invented"
    with pytest.raises(ValueError):
        normalize_jev_output(body, candidates())


@pytest.mark.parametrize(
    "result,expected",
    [
        (jev_result(), None),
        (jev_result(probability=0.79, runner=0.15), "low_probability"),
        (jev_result(probability=0.52, runner=0.45), "low_margin"),
        (jev_result("needs_review"), "needs_review"),
        (jev_result("no_valid_mapping"), None),
        ({"status": "timeout"}, "timeout"),
        ({"status": "invalid"}, "invalid"),
        ({"status": "disabled"}, "disabled"),
        ({"status": "unavailable"}, "unavailable"),
    ],
)
def test_routing_conditions(result, expected):
    configured = {**settings(), "threshold": 0.5} if expected == "low_margin" else settings()
    assert escalation_reason(result, configured) == expected


def test_clear_jev_avoids_qwen_and_empty_candidates_avoid_all_ai():
    calls = []

    def jev(*_):
        calls.append("jev")
        return jev_result()

    def qwen(*_):
        calls.append("qwen")
        return qwen_result()

    assert decide_header({}, {}, [], settings(), jev, qwen)["decision"] == "needs_review"
    assert calls == []
    result = decide_header({}, {}, candidates(), settings(), jev, qwen)
    assert result["recommendation_source"] == "jev" and calls == ["jev"]
    assert result["reasoning_summary"] == "JEV selected A from the supplied Top-K candidates."
    result = decide_header(
        {}, {}, candidates(), settings(), lambda *_: {"status": "unavailable"}, qwen
    )
    assert result["recommendation_source"] == "qwen" and calls[-1] == "qwen"


@pytest.mark.parametrize(
    "change",
    [
        {"canonical_id": "invented"},
        {"canonical_id": None},
        {"confidence": True},
        {"confidence": float("nan")},
        {"confidence": 1.1},
        {"decision": "unknown"},
        {"reasoning_summary": ""},
        {"reasoning_summary": "<think>hidden</think>"},
        {"lob_target_id": "forged"},
    ],
)
def test_qwen_rejects_invalid_results(change):
    with pytest.raises(ValueError):
        validate_qwen_output(qwen_result(**change), candidates())


@pytest.mark.parametrize("decision", ["map", "no_valid_mapping", "needs_review"])
def test_qwen_valid_decisions(decision):
    value = qwen_result(decision=decision, canonical_id="a" if decision == "map" else None)
    assert validate_qwen_output(json.dumps(value), candidates()) == value


def test_qwen_invalid_output_retries_once_and_failure_preserves_review():
    calls = []

    def invalid(*args):
        calls.append(args)
        return "not json"

    result = decide_qwen([], candidates(), settings(), invalid)
    assert result["decision"] == "needs_review" and len(calls) == 2

    def broken(*_):
        raise TimeoutError("PRIVATE_SAMPLE")

    result = decide_qwen([], candidates(), settings(), broken)
    assert result["status"] == "timeout" and "PRIVATE" not in str(result)


@pytest.mark.parametrize("failure", ["not_pulled", "ollama_down", "timeout", "invocation_failure"])
def test_qwen_operational_failures_return_safe_review_state(failure):
    import httpx
    from ollama import ResponseError

    error = {
        "not_pulled": ResponseError("PRIVATE model not found", 404),
        "ollama_down": httpx.ConnectError("PRIVATE connection error"),
        "timeout": httpx.ReadTimeout("PRIVATE timeout"),
        "invocation_failure": RuntimeError("PRIVATE invocation error"),
    }[failure]

    def invoke(*_):
        raise error

    result = decide_qwen([], candidates(), settings(), invoke)
    assert result["decision"] == "needs_review"
    assert result["status"] == (
        "timeout" if isinstance(error, (TimeoutError, httpx.TimeoutException)) else "unavailable"
    )
    assert "PRIVATE" not in str(result)


def test_langchain_qwen_boundary_discards_thinking_and_honors_config(monkeypatch):
    import langchain_ollama

    observed = {}

    def model(**kwargs):
        observed.update(kwargs)

        async def ainvoke(_, **options):
            assert options["stream"] is False
            return SimpleNamespace(
                content=json.dumps(qwen_result()), additional_kwargs={"reasoning_content": "HIDDEN"}
            )

        return SimpleNamespace(ainvoke=ainvoke)

    monkeypatch.setattr(langchain_ollama, "ChatOllama", model)
    configured = {**settings(), "base_url": "http://127.0.0.1:11434"}
    result = invoke_local_qwen([], candidates(), configured)
    assert "HIDDEN" not in result
    assert observed["model"] == "qwen3:8b" and observed["reasoning"] is True
    assert observed["base_url"] == configured["base_url"] and observed["temperature"] == 0
    assert observed["format"]["additionalProperties"] is False


def test_signature_scope_and_tamper_protection():
    token = sign_evidence({"source_header_id": "header"}, b"server secret")
    assert verify_evidence(token, b"server secret")["source_header_id"] == "header"
    for forged in (token + "x", token, "malformed"):
        with pytest.raises(HTTPException):
            verify_evidence(forged, b"different secret")


def test_evidence_expiry_and_retrieval_identity_ignore_only_score_roundoff(monkeypatch):
    import time

    from app.reasoning import provenance
    from app.reasoning.service import input_identity
    from app.reasoning.staging import discovery_input_hash

    token = sign_evidence({}, b"secret")
    now = time.time()
    monkeypatch.setattr(provenance.time, "time", lambda: now + 3601)
    with pytest.raises(HTTPException):
        verify_evidence(token, b"secret")
    assert verify_evidence(token, b"secret", allow_expired=True)
    row = {"semantic_index_version_id": "index", "candidates": candidates()}
    baseline = input_identity({}, {}, row)
    row["candidates"][0]["similarity_score"] += 1e-9
    assert input_identity({}, {}, row) == baseline
    row["candidates"][0]["rank"] = 2
    assert input_identity({}, {}, row) != baseline
    assert discovery_input_hash("input", {"jev_model": "one"}) != discovery_input_hash(
        "input", {"jev_model": "two"}
    )


def test_lob_default_allowed_override_and_configuration_warning():
    column = {"active": True, "default_lob_target_id": "demographics", "valid_lob_target_ids": []}
    targets = [
        {"lob_target_id": target, "active": True} for target in ("demographics", "alternative")
    ]
    info = resolve_default(column, targets)
    assert validate_lob_selection({"a": info}, "a", None)[0] == "demographics"
    assert validate_lob_selection({"a": info}, "a", "alternative", True)[1]["human_override"]
    with pytest.raises(ValueError, match="explicit human"):
        validate_lob_selection({"a": info}, "a", "alternative")
    with pytest.raises(ValueError, match="LOB target allowed for this standard column"):
        validate_lob_selection({"a": info}, "a", "forged", True)
    assert resolve_default({**column, "default_lob_target_id": None}, targets)[
        "lob_default_warning"
    ]


def test_disabled_jev_never_opens_network():
    assert invoke_jev({}, candidates(), {**settings(), "jev_enabled": False}) == {
        "status": "disabled"
    }


@pytest.mark.parametrize(
    "case,status,has_candidates",
    [
        ("tier_0", "memory_resolved", False),
        ("tier_1", "memory_resolved", False),
        ("tier_2", "memory_resolved", False),
        ("tier_3", "memory_resolved", False),
        ("conflict", "memory_conflict", False),
        ("unavailable", "semantic_unavailable", False),
        ("empty", "semantic_retrieved", False),
    ],
)
def test_service_gating_never_calls_ai_before_valid_top_k(
    monkeypatch, case, status, has_candidates
):
    from app.reasoning import service

    monkeypatch.setattr(
        service,
        "retrieve_sheet",
        lambda *_: {
            "rows": [{"source_header_id": "header", "retrieval_status": status, "candidates": []}]
        },
    )
    calls = []

    def forbidden(*_):
        calls.append(case)
        raise AssertionError("AI must not run")

    result = service.reason_header(
        forbidden, "file", "sheet", "header", {}, {}, b"secret", jev=forbidden, qwen=forbidden
    )
    assert result["decision"] == "needs_review" and calls == []


@pytest.mark.parametrize(
    "failure,expected",
    [("timeout", "timeout"), ("invalid", "invalid"), ("unauthorized", "unavailable")],
)
def test_jev_http_boundary_failures_are_sanitized(monkeypatch, failure, expected):
    from contextlib import nullcontext

    import httpx

    def post(url, **kwargs):
        assert url == "https://api.typesafe.ai/v1/systemone"
        assert kwargs["headers"]["Authorization"] == "Bearer test-secret"
        if failure == "timeout":
            raise httpx.ReadTimeout("PRIVATE_ERROR")
        return httpx.Response(
            401 if failure == "unauthorized" else 200,
            json={} if failure == "invalid" else {"error": "PRIVATE_ERROR"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "Client", lambda **_: nullcontext(SimpleNamespace(post=post)))
    result = invoke_jev({}, candidates(), settings())
    assert result["status"] == expected
    if failure == "unauthorized":
        assert result["http_status"] == 401
    assert "PRIVATE_ERROR" not in json.dumps(result)


def test_evaluation_metrics_and_threshold_replay_use_measured_provider_outcomes():
    from app.reasoning.evaluation import decision_metrics

    def record(truth, jev, qwen=None):
        return {
            "truth": truth,
            "candidate_ids": ["a", "b"],
            "retrieval_ms": 1,
            "result": {
                "jev": jev,
                "qwen": qwen,
                "jev_latency_ms": 2,
                "qwen_latency_ms": 10 if qwen else None,
            },
        }

    negative = {**jev_result(), "decision": "no_valid_mapping", "canonical_id": None}
    records = [
        record("a", jev_result()),
        record("b", jev_result(probability=0.7, runner=0.2), qwen_result()),
        record(None, negative),
        record(
            None,
            jev_result(probability=0.9, runner=0.05),
            qwen_result(decision="no_valid_mapping", canonical_id=None),
        ),
        record(
            "a", {"status": "unavailable"}, qwen_result(decision="needs_review", canonical_id=None)
        ),
    ]
    result = decision_metrics(records, settings())
    assert result["overall"]["accuracy"] == 0.6
    assert result["overall"]["false_mapping_rate"] == pytest.approx(1 / 3)
    assert result["overall"]["qwen_escalation_rate"] == 0.4
    assert result["overall"]["manual_review_rate"] == 0.2
    assert result["jev"]["high_certainty_false_choice_rate"] == pytest.approx(1 / 3)
    assert result["qwen"]["conditional_accuracy_truth_in_top_k"] == 0.5
    stricter = decision_metrics(records, {**settings(), "threshold": 0.95})
    assert stricter["overall"]["false_mapping_rate"] == 0
    assert stricter["overall"]["qwen_escalation_rate"] == 0.6
    assert stricter["overall"]["mean_latency_ms"] > result["overall"]["mean_latency_ms"]

import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.semantic.config import load_semantic_settings
from app.semantic.documents import build_canonical_document, content_hash
from app.semantic.embeddings import embed_texts, model_health
from app.semantic.evaluation import retrieval_metrics
from app.semantic.query_context import build_query_context
from app.semantic.retrieval import prepare_retrieval, retrieve_prepared
from app.semantic.similarity import (
    cosine_top_k,
    deserialize_vector,
    normalize_vector,
    serialize_vector,
)


def test_document_is_stable_and_allowlisted():
    record = {
        "canonical_name": "MEMBER_DOB",
        "domain": "Member",
        "description": "Birth date",
        "business_definition": "Member date of birth",
        "data_type": "date",
        "aliases": ["birth date", "date of birth"],
        "abbreviations": ["DOB"],
        "negative_keywords": ["EXCLUDED_SECRET"],
        "sample_values": ["EXCLUDED_SECRET"],
        "example_values": ["EXCLUDED_SECRET"],
        "source_label_pairs": "EXCLUDED_SECRET",
    }
    document = build_canonical_document(record)
    for text in (
        "MEMBER_DOB",
        "Member",
        "Birth date",
        "Member date of birth",
        "date",
        "birth date",
        "date of birth",
        "DOB",
    ):
        assert text in document
    assert "EXCLUDED_SECRET" not in document
    assert document == build_canonical_document(
        {**record, "aliases": list(reversed(record["aliases"]))}
    )
    assert content_hash(document) == content_hash(build_canonical_document(record))


def test_query_context_is_fixed_instruction_and_no_samples():
    header = {
        "raw_header": "prov_eff_dt",
        "normalized_header": "prov eff dt",
        "inferred_data_type": "date",
        "neighbor_headers": {"left": "npi", "right": "term dt"},
        "sample_values": ["NEVER_EMBED_THIS"],
        "source_rows": ["NEVER_EMBED_THIS"],
    }
    context = {
        "lob": "MEDICAID",
        "state": "TX",
        "provider_name": "Example",
        "roster_id": "R123",
        "other": "NEVER_EMBED_THIS",
    }
    query = build_query_context(header, context)
    assert query == build_query_context(header, context)
    assert query.endswith("Query: prov_eff_dt")
    for text in ("prov eff dt", "npi", "term dt", "MEDICAID", "TX", "Example", "R123"):
        assert text not in query
    assert "NEVER_EMBED_THIS" not in query
    assert query.startswith("Instruct: Retrieve the canonical healthcare roster column")


def test_normalization_serialization_and_exact_cosine_ties():
    vector = normalize_vector([3, 4], 2)
    assert vector.dtype == np.float32 and np.linalg.norm(vector) == pytest.approx(1)
    binary = serialize_vector(vector, 2)
    assert len(binary) == 8
    np.testing.assert_allclose(deserialize_vector(binary, 2), vector)
    entries = [
        {"canonical_id": key, "vector": normalize_vector(value, 2)}
        for key, value in (("b", [1, 0]), ("a", [1, 0]), ("c", [0, 1]))
    ]
    ranked = cosine_top_k(normalize_vector([1, 0], 2), entries, 2)
    assert [item["canonical_id"] for item in ranked] == ["a", "b"]
    assert ranked[0]["similarity_score"] == 1
    assert ranked == cosine_top_k(normalize_vector([1, 0], 2), entries, 2)
    assert cosine_top_k(vector, [], 5) == []


@pytest.mark.parametrize(
    "value", [[0, 0], [float("nan"), 1], [float("inf"), 1], [1, 2, 3], [[1, 2]]]
)
def test_invalid_vectors(value):
    with pytest.raises(ValueError):
        normalize_vector(value, 2)
    with pytest.raises(ValueError):
        deserialize_vector(b"bad", 2)


def test_langchain_ollama_boundary_and_config(monkeypatch):
    import langchain_ollama

    calls = []

    def factory(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(embed_documents=lambda texts: [[3, 4] for text in texts])

    monkeypatch.setattr(langchain_ollama, "OllamaEmbeddings", factory)
    settings = {
        **load_semantic_settings({}),
        "model": "local-test-tag",
        "dimension": 2,
        "base_url": "http://127.0.0.1:11435",
    }
    values = embed_texts(["synthetic"], settings)
    assert values[0].dtype == np.float32
    assert calls[0]["model"] == "local-test-tag" and calls[0]["base_url"] == settings["base_url"]
    assert (
        calls[0]["dimensions"] == 2 and calls[0]["client_kwargs"]["timeout"] == settings["timeout"]
    )
    assert model_health(settings)
    assert calls[-1]["client_kwargs"]["timeout"] == settings["timeout"]
    for path in (Path(__file__).parents[1] / "app").rglob("*.py"):
        imports = [
            node.module or ""
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, ast.ImportFrom)
        ]
        assert not any(
            module.startswith(("transformers", "sentence_transformers", "vllm", "llama_cpp"))
            for module in imports
        )


@pytest.mark.parametrize("failure", [ConnectionError, TimeoutError, RuntimeError])
def test_model_failure_health_is_graceful(failure):
    def broken(*_):
        raise failure("provider failure")

    assert model_health(load_semantic_settings({}), broken) is False


def test_provider_invalid_dimension_is_rejected(monkeypatch):
    import langchain_ollama

    monkeypatch.setattr(
        langchain_ollama,
        "OllamaEmbeddings",
        lambda **_: SimpleNamespace(embed_documents=lambda _: [[1, 2]]),
    )
    with pytest.raises(ValueError):
        embed_texts(["synthetic"], load_semantic_settings({}))


def test_model_not_pulled_is_graceful_through_langchain(monkeypatch):
    import langchain_ollama
    from ollama import ResponseError

    def missing(_):
        raise ResponseError("model not found; pull the local model", 404)

    monkeypatch.setattr(
        langchain_ollama,
        "OllamaEmbeddings",
        lambda **_: SimpleNamespace(embed_documents=missing),
    )
    assert not model_health(load_semantic_settings({}))


@pytest.mark.parametrize(
    "environment",
    [
        {"SEMANTIC_TOP_K": "0"},
        {"SEMANTIC_TOP_K": "11"},
        {"EMBEDDING_DIMENSION": "0"},
        {"OLLAMA_BASE_URL": "https://external.example"},
        {"EMBEDDING_TIMEOUT_SECONDS": "nan"},
    ],
)
def test_invalid_configuration(environment):
    with pytest.raises(ValueError):
        load_semantic_settings(environment)


def test_defaults_and_configurable_topk():
    settings = load_semantic_settings({})
    assert settings["model"] == "qwen3-embedding:0.6b"
    assert settings["dimension"] == 1024 and settings["top_k"] == 5
    assert load_semantic_settings({"SEMANTIC_TOP_K": "3"})["top_k"] == 3


def test_memory_matches_conflicts_and_skips_never_invoke_model(monkeypatch):
    from app.semantic import retrieval

    suggestions = [
        {
            "source_header_id": f"tier{i}",
            "resolution": "matched",
            "trace": [{"tier": f"tier_{i}", "resolution": "matched"}],
        }
        for i in range(4)
    ]
    suggestions += [
        {
            "source_header_id": "conflict",
            "resolution": "conflict",
            "trace": [{"tier": "tier_1", "resolution": "conflict"}],
        },
        {
            "source_header_id": "duplicate",
            "resolution": "skipped",
            "trace": [{"tier": "tier_3", "resolution": "skipped"}],
        },
        {
            "source_header_id": "unresolved",
            "resolution": "no_match",
            "trace": [{"tier": "tier_3", "resolution": "no_match"}],
        },
    ]
    source = [
        {
            "source_header_id": row["source_header_id"],
            "raw_header": "dob",
            "sample_values": ["PRIVATE"],
        }
        for row in suggestions
    ]
    columns = [
        {
            "canonical_id": "a",
            "canonical_name": "DOB",
            "description": "Birth date",
            "business_definition": "",
            "domain": "Member",
            "data_type": "date",
            "aliases": [],
            "abbreviations": [],
            "negative_keywords": ["Metadata only"],
            "valid_lob_target_ids": [],
        }
    ]
    monkeypatch.setattr(
        retrieval, "resolve_sheet", lambda *_: {"suggestions": suggestions, "context": {}}
    )
    monkeypatch.setattr(retrieval, "get_source_headers", lambda *_: source)
    monkeypatch.setattr(
        retrieval,
        "load_index",
        lambda *_: (
            {"semantic_index_version_id": "index"},
            [{"canonical_id": "a", "vector": normalize_vector([1, 0], 2)}],
            columns,
        ),
    )
    prepared = prepare_retrieval(None, "file", "sheet", {})
    assert prepared["eligible"] == {"unresolved"}
    calls = []

    def embed(texts, settings):
        calls.extend(texts)
        return [normalize_vector([1, 0], 2) for _ in texts]

    result = retrieve_prepared(prepared, {"top_k": 5}, embed)
    assert len(calls) == 1 and "PRIVATE" not in calls[0]
    assert all(not row["candidates"] for row in result["rows"][:-1])
    assert result["rows"][-1]["candidates"][0]["negative_keywords"] == ["Metadata only"]

    def broken(*_):
        raise TimeoutError("Not exposed")

    assert (
        retrieve_prepared(prepared, {"top_k": 5}, broken)["rows"][-1]["retrieval_status"]
        == "semantic_unavailable"
    )


def test_evaluation_metrics_known_ranks_and_empty_dataset():
    metrics = retrieval_metrics(
        [("a", ["a"]), ("b", ["x", "y", "z", "b"]), ("missing", ["x"])], [1, 2, 3]
    )
    assert metrics["recall_at_1"] == metrics["recall_at_3"] == pytest.approx(1 / 3)
    assert metrics["recall_at_5"] == pytest.approx(2 / 3)
    assert metrics["mrr"] == pytest.approx(1.25 / 3)
    assert metrics["mean_latency_ms"] == 2 and metrics["p95_latency_ms"] == pytest.approx(2.9)
    assert retrieval_metrics([], [])["recall_at_5"] is None


def test_evaluation_mrr_includes_targets_below_top_five(monkeypatch):
    from app.db import catalogue
    from app.semantic import evaluation

    vectors = [
        {"canonical_id": str(index), "vector": vector}
        for index, vector in enumerate(np.eye(6, dtype=np.float32))
    ]
    index = {"semantic_index_version_id": "index", "catalogue_version_id": "catalogue"}
    monkeypatch.setattr(evaluation, "load_index", lambda *_: (index, vectors, vectors))
    monkeypatch.setattr(catalogue, "lock_catalogue", lambda *_: None)
    label = {
        "standardized_col_id": "5",
        "raw_header": "Synthetic header",
        "neighbor_headers_json": "{}",
    }
    monkeypatch.setattr(
        catalogue,
        "rows",
        lambda _, query, *args: (
            [{"mapping_decision_id": "label"}] if "SELECT TOP" in query else [label]
        ),
    )
    result = evaluation.evaluate_retrieval(
        lambda: nullcontext(None),
        {"top_k": 5},
        lambda *_: [vectors[0]["vector"]],
        limit=1,
    )
    assert result["label_count"] == 1
    assert result["recall_at_5"] == 0
    assert result["mrr"] == pytest.approx(1 / 6)


def test_cosine_scores_are_identical_when_sql_returns_vectors_in_another_order():
    rng = np.random.default_rng(20261018)
    entries = [
        {"canonical_id": f"column-{i:02d}", "vector": normalize_vector(rng.normal(size=1024), 1024)}
        for i in range(38)
    ]
    query = normalize_vector(rng.normal(size=1024), 1024)
    expected = cosine_top_k(query, entries, len(entries))
    for _ in range(20):
        shuffled = [entries[i] for i in rng.permutation(len(entries))]
        assert cosine_top_k(query, shuffled, len(entries)) == expected

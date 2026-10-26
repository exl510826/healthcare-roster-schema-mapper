"""Fresh fixed-parameter evaluation of header-only cosine + BM25 + RRF."""

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from app.normalization.headers import normalize_header
from app.semantic.documents import build_canonical_document
from app.semantic.similarity import cosine_top_k
from experiments.hybrid_retrieval.ranking import (
    bm25_index,
    bm25_rank,
    metrics,
    reciprocal_rank_fusion,
)
from experiments.hybrid_retrieval.run import HERE, fill_cache, query_text, sha, shadow_columns


def evaluate(snapshot_path, output):
    snapshot = json.loads(snapshot_path.read_text())
    fixture_path = HERE / "cases-round2.json"
    fixture = json.loads(fixture_path.read_text())
    definitions_path = HERE / "meaning_definitions.json"
    definitions = json.loads(definitions_path.read_text())["fields"]
    previous = json.loads((HERE / "cases.json").read_text())["cases"]
    previous_hashes = {normalize_header(c["header"]) for c in previous}
    cases = fixture["cases"]
    assert len({c["id"] for c in cases}) == len(cases)
    repeated = [c["id"] for c in cases if normalize_header(c["header"]) in previous_hashes]
    assert not repeated, repeated
    eligible = set(snapshot["scopes"][fixture["scope"]])
    original = [c for c in snapshot["columns"] if c["canonical_id"] in eligible]
    columns = shadow_columns(original, definitions)
    ids = {c["canonical_name"]: c["canonical_id"] for c in columns}
    for case in cases:
        assert not case["expected"] or case["expected"] in ids
    original_result = output.parent / "results.json"
    if original_result.exists():
        previous_provenance = json.loads(original_result.read_text())["input_hashes"]
        assert previous_provenance["shadow_definitions"] == sha(definitions_path)
        assert previous_provenance["snapshot"] == sha(snapshot_path)
    texts = [query_text(c, "header") for c in cases]
    texts += [build_canonical_document(c) for c in columns]
    cache, embedding_stats = fill_cache(
        texts, snapshot["settings"], snapshot_path.parent / "embedding-cache.json"
    )
    vectors = [
        {"canonical_id": c["canonical_id"], "vector": cache[build_canonical_document(c)]}
        for c in columns
    ]
    lexical = bm25_index(columns)
    results = []
    durations = []
    for case in cases:
        start = time.perf_counter()
        dense = cosine_top_k(cache[query_text(case, "header")], vectors, len(vectors))
        words = bm25_rank(case["header"], lexical)
        dense_ids = [r["canonical_id"] for r in dense]
        word_ids = [r["canonical_id"] for r in words]
        rankings = {"cosine_header": dense_ids, "bm25": word_ids}
        fusion = {}
        for window in (10, 15):
            name = f"rrf_header_{window}"
            fusion[name] = reciprocal_rank_fusion([dense_ids, word_ids], window=window)
            rankings[name] = [r["canonical_id"] for r in fusion[name]]
        durations.append((time.perf_counter() - start) * 1000)
        expected = [ids[case["expected"]]] if case["expected"] else []
        for method, ranking in rankings.items():
            rank = next((i + 1 for i, cid in enumerate(ranking) if cid in expected), None)
            results.append(
                {
                    "id": case["id"],
                    "header": case["header"],
                    "split": case.get("split", "fresh_positive"),
                    "expected": expected,
                    "expected_name": case["expected"],
                    "method": method,
                    "ranking": ranking,
                    "expected_rank": rank,
                    "union_size": len(ranking) if method.startswith("rrf") else None,
                    "cosine_scores": {r["canonical_id"]: r["similarity_score"] for r in dense},
                    "bm25_scores": {r["canonical_id"]: r["bm25_score"] for r in words},
                    "rrf_scores": {
                        r["canonical_id"]: r["rrf_score"] for r in fusion.get(method, [])
                    },
                }
            )
    summary = [
        {"method": method, **metrics([r for r in results if r["method"] == method])}
        for method in ("cosine_header", "bm25", "rrf_header_10", "rrf_header_15")
    ]
    payload = {
        "experiment_version": fixture["version"],
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "scope": fixture["scope"],
        "eligible_fields": len(columns),
        "input_hashes": {
            "snapshot": sha(snapshot_path),
            "cases": sha(fixture_path),
            "shadow_definitions": sha(definitions_path),
        },
        "configuration": {
            "query_view": "header_only",
            "catalogue": "meaning_enriched",
            "bm25_k1": 1.2,
            "bm25_b": 0.75,
            "rrf_constant": 60,
            "branch_windows": [10, 15],
            "final_candidates": 5,
            "same_parameters_and_definitions_as_round1": True,
        },
        "overlap_with_round1": repeated,
        "embedding_stats": embedding_stats,
        "summary": summary,
        "results": results,
        "columns": [
            {"canonical_id": c["canonical_id"], "canonical_name": c["canonical_name"]}
            for c in columns
        ],
        "timing": {"ranking_all_variants_ms": durations},
        "safety": {
            "sql_calls": 0,
            "jev_calls": 0,
            "qwen_decision_calls": 0,
            "production_modified": False,
        },
        "limitations": [
            "Fresh synthetic headers authored by the same evaluator.",
            "Not independently labelled production data.",
            "No samples, neighbours, metadata or inference of output occurrences.",
            "Unknown/ambiguous probes are excluded from positive retrieval recall.",
            "No model decision or rejection accuracy evaluated.",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2))
    print(json.dumps({"output": str(output), "summary": summary}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    evaluate(a.snapshot, a.output)

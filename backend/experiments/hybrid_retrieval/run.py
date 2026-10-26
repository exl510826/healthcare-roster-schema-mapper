"""Reproducible offline retrieval benchmark. Reads a frozen snapshot and calls local embeddings."""

import argparse
import copy
import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np

from app.normalization.headers import normalize_header
from app.semantic.documents import build_canonical_document
from app.semantic.embeddings import embed_texts
from experiments.hybrid_retrieval.context_baseline import build_query_context
from app.semantic.similarity import cosine_top_k
from experiments.hybrid_retrieval.ranking import (
    bm25_index,
    bm25_rank,
    metrics,
    reciprocal_rank_fusion,
)

HERE = Path(__file__).resolve().parent
DEFAULT_CONTEXT = {
    "lob": "MEDICAID",
    "state": "TX",
    "provider_name": "ExampleClinic",
    "roster_id": "RTEST01",
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def shadow_columns(columns, definitions):
    result = copy.deepcopy(columns)
    for column in result:
        item = definitions[column["canonical_name"]]
        column["description"] = item["definition"]
        column["business_definition"] = item["definition"]
        column["aliases"] = sorted(set(column["aliases"] + item["aliases"]))
    return result


def query_text(case, view):
    header = {
        "raw_header": case["header"],
        "normalized_header": normalize_header(case["header"]),
        "inferred_data_type": case.get("type", "string"),
        "neighbor_headers": {"left": case.get("left"), "right": case.get("right")},
    }
    if view == "context":
        return build_query_context(header, case.get("context", DEFAULT_CONTEXT))
    return (
        "Instruct: Retrieve the canonical healthcare roster column that best represents "
        "the source column and its context.\nQuery: " + case["header"]
    )


def fill_cache(texts, settings, cache_path):
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    fingerprint = json.dumps(
        {key: settings[key] for key in ("model", "revision", "dimension")}, sort_keys=True
    )

    def key_for(text):
        return hashlib.sha256((fingerprint + "\n" + text).encode()).hexdigest()

    unique = dict.fromkeys(texts)
    missing = [text for text in unique if key_for(text) not in cache]
    durations = []
    for offset in range(0, len(missing), 8):
        batch = missing[offset : offset + 8]
        start = time.perf_counter()
        values = embed_texts(batch, settings)
        durations.append(time.perf_counter() - start)
        for text, value in zip(batch, values, strict=True):
            cache[key_for(text)] = value.tolist()
        cache_path.write_text(json.dumps(cache))
        print(
            f"Local embedding progress: {min(offset + 8, len(missing))}/{len(missing)} new texts",
            flush=True,
        )
    return {text: np.asarray(cache[key_for(text)], dtype="<f4") for text in unique}, {
        "new_text_count": len(missing),
        "cached_text_count": len(unique) - len(missing),
        "new_local_requests": len(durations),
        "request_seconds": durations,
    }


def evaluate(snapshot_path, output):
    snap = json.loads(snapshot_path.read_text())
    fixture = json.loads((HERE / "cases.json").read_text())
    meaning = json.loads((HERE / "meaning_definitions.json").read_text())["fields"]
    schema = fixture["scope"]
    ids = set(snap["scopes"][schema])
    columns = [item for item in snap["columns"] if item["canonical_id"] in ids]
    assert len(columns) == 34
    name_to_id = {item["canonical_name"]: item["canonical_id"] for item in columns}
    cases = fixture["cases"]
    assert len({item["id"] for item in cases}) == len(cases)
    for case in cases:
        if case["expected"] and case["expected"] not in name_to_id:
            raise ValueError("Expected field is not eligible: " + case["expected"])
    enriched = shadow_columns(columns, meaning)
    texts = [query_text(case, view) for case in cases for view in ("context", "header")]
    texts += [build_canonical_document(item) for item in enriched]
    cache_path = snapshot_path.parent / "embedding-cache.json"
    queries, embedding_stats = fill_cache(texts, snap["settings"], cache_path)
    original_vectors = [
        {"canonical_id": item["canonical_id"], "vector": np.asarray(item["vector"], dtype="<f4")}
        for item in snap["vectors"]
        if item["canonical_id"] in ids
    ]
    shadow_vectors = [
        {"canonical_id": item["canonical_id"], "vector": queries[build_canonical_document(item)]}
        for item in enriched
    ]
    all_results = []
    cost = []
    for variant, catalogue, vectors in (
        ("current", columns, original_vectors),
        ("meaning_enriched", enriched, shadow_vectors),
    ):
        lexical = bm25_index(catalogue)
        for case in cases:
            start = time.perf_counter()
            lexical_ranking = bm25_rank(case["header"], lexical)
            bm_ids = [item["canonical_id"] for item in lexical_ranking]
            dense = {
                view: cosine_top_k(queries[query_text(case, view)], vectors, len(vectors))
                for view in ("context", "header")
            }
            dense_ids = {
                view: [item["canonical_id"] for item in ranking] for view, ranking in dense.items()
            }
            methods = {
                "cosine_context": dense_ids["context"],
                "cosine_header": dense_ids["header"],
                "bm25": bm_ids,
            }
            unions = {}
            for view in ("context", "header"):
                for window in (10, 15):
                    name = f"rrf_{view}_{window}"
                    methods[name] = [
                        item["canonical_id"]
                        for item in reciprocal_rank_fusion(
                            [dense_ids[view], bm_ids], rank_constant=60, window=window
                        )
                    ]
                    unions[name] = len(set(dense_ids[view][:window]) | set(bm_ids[:window]))
            cost.append((time.perf_counter() - start) * 1000)
            expected = [name_to_id[case["expected"]]] if case["expected"] else []
            for method, ranking in methods.items():
                rank = next((i + 1 for i, cid in enumerate(ranking) if cid in expected), None)
                all_results.append(
                    {
                        "variant": variant,
                        "method": method,
                        "id": case["id"],
                        "split": case["split"],
                        "header": case["header"],
                        "expected": expected,
                        "expected_name": case["expected"],
                        "expected_rank": rank,
                        "ranking": ranking,
                        "union_size": unions.get(method),
                        "top5": ranking[:5],
                        "cosine_scores": {
                            item["canonical_id"]: item["similarity_score"]
                            for item in dense["context"]
                        },
                        "bm25_scores": {
                            item["canonical_id"]: item["bm25_score"] for item in lexical_ranking
                        },
                    }
                )
    summary = []
    for variant in ("current", "meaning_enriched"):
        for method in sorted({row["method"] for row in all_results}):
            for split in ("development", "holdout", "diagnostic", "all_positive"):
                relevant = [
                    row
                    for row in all_results
                    if row["variant"] == variant
                    and row["method"] == method
                    and (split == "all_positive" or row["split"] == split)
                ]
                summary.append(
                    {"variant": variant, "method": method, "split": split, **metrics(relevant)}
                )
    result = {
        "experiment_version": "v1",
        "scope": schema,
        "eligible_fields": len(columns),
        "input_hashes": {
            "snapshot": sha(snapshot_path),
            "cases": sha(HERE / "cases.json"),
            "shadow_definitions": sha(HERE / "meaning_definitions.json"),
        },
        "catalogue_version": snap["catalogue_version"],
        "index": snap["index"],
        "configuration": {
            "bm25_k1": 1.2,
            "bm25_b": 0.75,
            "rrf_constant": 60,
            "branch_windows": [10, 15],
            "final_candidates": 5,
            "note": "Window is per retriever: union can contain up to 20/30 fields. "
            "RRF ranks the union; final payload stays at five. "
            "No reranker, protected exact-match rule or extra model tested.",
        },
        "embedding_stats": embedding_stats,
        "ranker_overhead_ms": {
            "median": statistics.median(cost),
            "p95": float(np.percentile(cost, 95)),
            "note": "Includes BM25, two dense ranks and four fusion variants, "
            "excludes embedding, SQL and decision-model latency.",
        },
        "summary": summary,
        "results": all_results,
        "safety": {
            "database_writes": 0,
            "jev_calls": 0,
            "qwen_decision_calls": 0,
            "production_routes_modified": False,
        },
        "limitations": [
            "Synthetic manually labelled holdout, not independently labelled production data.",
            "The screenshot diagnostic recreates supplied wording and plausible context, "
            "not the exact archived model call.",
            "No decision-model accuracy, rejection accuracy or 1% false-mapping certification.",
            "RRF/BM25/cosine scores are ranking signals, not probabilities.",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, default=str, indent=2))
    print(
        json.dumps(
            {
                "output": str(output),
                "positive_cases": sum(bool(c["expected"]) for c in cases),
                "other_probes": sum(not c["expected"] for c in cases),
                "summary": [r for r in summary if r["split"] == "holdout"],
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    evaluate(args.snapshot, args.output)

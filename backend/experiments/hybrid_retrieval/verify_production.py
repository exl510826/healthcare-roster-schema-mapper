"""Replay production ranking against frozen experiments. No SQL or model calls."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from app.semantic.documents import build_canonical_document
from app.semantic.hybrid import hybrid_top_k
from app.semantic.meanings import load_meanings
from app.semantic.query_context import build_query_context
from experiments.hybrid_retrieval.run import shadow_columns


def verify(snapshot_path, results_dir, output):
    snapshot = json.loads(snapshot_path.read_text())
    cache = json.loads((snapshot_path.parent / "embedding-cache.json").read_text())
    fingerprint = json.dumps(
        {key: snapshot["settings"][key] for key in ("model", "revision", "dimension")},
        sort_keys=True,
    )

    def cached(text):
        key = hashlib.sha256((fingerprint + "\n" + text).encode()).hexdigest()
        return np.asarray(cache[key], dtype="<f4")  # A miss fails; never calls a provider.

    eligible = set(snapshot["scopes"]["MEDICAID_PROVIDER_DEMOGRAPHICS_V2"])
    columns = shadow_columns(
        [c for c in snapshot["columns"] if c["canonical_id"] in eligible], load_meanings()
    )
    vectors = [{"canonical_id": c["canonical_id"],
                "vector": cached(build_canonical_document(c))} for c in columns]
    checked, positives, found, first = 0, 0, 0, 0
    for filename in ("results.json", "results-round2.json"):
        data = json.loads((results_dir / filename).read_text())
        for row in data["results"]:
            if row["method"] != "rrf_header_10" or row.get("variant", "meaning_enriched") != "meaning_enriched":
                continue
            header = {"raw_header": row["header"]}
            result = hybrid_top_k(cached(build_query_context(header)), header, columns, vectors, 20)
            assert [r["canonical_id"] for r in result] == row["ranking"], row["id"]
            for candidate in result:
                cid = candidate["canonical_id"]
                # Round 1 stored context-query scores even on header-query rows.
                # Its rank lists are valid; only Round 2 has comparable header scores.
                if filename == "results-round2.json":
                    assert abs(candidate["similarity_score"] - row["cosine_scores"][cid]) < 1e-12
                assert abs(candidate["bm25_score"] - row["bm25_scores"].get(cid, 0)) < 1e-12
            checked += 1
            if row["expected"]:
                positives += 1
                ranked = [r["canonical_id"] for r in result]
                found += bool(set(row["expected"]) & set(ranked[:5]))
                first += bool(set(row["expected"]) & set(ranked[:1]))
    evidence = {"rankings_identical": checked, "positive_cases": positives,
                "top5_found": found, "top1_found": first, "sql_calls": 0, "model_calls": 0}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(evidence, indent=2))
    print(json.dumps(evidence))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    verify(args.snapshot, args.results, args.output)

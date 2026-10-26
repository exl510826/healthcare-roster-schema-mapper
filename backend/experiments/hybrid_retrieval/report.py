"""Build a self-contained evidence report from measured benchmark outputs."""

import argparse
import html
import json
from pathlib import Path

METHODS = {
    "cosine_context": "Current contextual cosine",
    "cosine_header": "Header-only cosine",
    "bm25": "BM25 alone",
    "rrf_context_10": "Contextual cosine + BM25, window 10",
    "rrf_context_15": "Contextual cosine + BM25, window 15",
    "rrf_header_10": "Header-only cosine + BM25, window 10",
    "rrf_header_15": "Header-only cosine + BM25, window 15",
}


def esc(value):
    return html.escape(str(value))


def metric_row(item, label):
    count = item["positive_cases"]
    cells = [label] + [
        f"{round(item[key] * count)}/{count} ({item[key]:.1%})"
        for key in ("recall_at_1", "recall_at_5", "recall_at_10", "recall_at_15")
    ]
    return "<tr>" + "".join(f"<td>{esc(cell)}</td>" for cell in cells) + "</tr>"


def summary_table(result, variant, split):
    records = [r for r in result["summary"] if r["variant"] == variant and r["split"] == split]
    return (
        '<div class="scroll"><table><thead><tr><th>Method</th><th>Top 1</th><th>Top 5</th>'
        "<th>Top 10</th><th>Top 15</th></tr></thead><tbody>"
        + "".join(
            metric_row(next(r for r in records if r["method"] == method), label)
            for method, label in METHODS.items()
        )
        + "</tbody></table></div>"
    )


def build(results_path, snapshot_path, evidence_dir, destination):
    result = json.loads(results_path.read_text())
    snapshot = json.loads(snapshot_path.read_text())
    before = json.loads((evidence_dir / "working-db-before.json").read_text())
    after = json.loads((evidence_dir / "working-db-after.json").read_text())
    changed = {
        k: [before["table_counts"].get(k), after["table_counts"].get(k)]
        for k in sorted(before["table_counts"] | after["table_counts"])
        if before["table_counts"].get(k) != after["table_counts"].get(k)
    }
    assert not changed, changed
    current = [
        r for r in result["summary"] if r["variant"] == "current" and r["split"] == "all_positive"
    ]
    metrics = {r["method"]: r for r in current}
    findings = []
    for variant in ("current", "meaning_enriched"):
        for method in ("rrf_context_10", "rrf_context_15", "rrf_header_10", "rrf_header_15"):
            rows = [
                r
                for r in result["results"]
                if r["variant"] == variant and r["method"] == method and r["expected"]
            ]
            counts = len(rows)
            union = sum(r["expected_rank"] is not None for r in rows)
            top5 = sum(r["expected_rank"] is not None and r["expected_rank"] <= 5 for r in rows)
            unions = [r["union_size"] for r in rows]
            findings.append(
                "<tr>"
                + "".join(
                    f"<td>{esc(c)}</td>"
                    for c in (
                        "Existing" if variant == "current" else "Offline clearer meanings",
                        METHODS[method],
                        f"{min(unions)}–{max(unions)}",
                        f"{union}/{counts}",
                        f"{top5}/{counts}",
                        str(union - top5),
                    )
                )
                + "</tr>"
            )
    contrasts = []
    for variant in ("current", "meaning_enriched"):
        baseline = {
            r["id"]: r
            for r in result["results"]
            if r["variant"] == variant and r["method"] == "cosine_context" and r["expected"]
        }
        for method in ("rrf_context_15", "cosine_header", "rrf_header_15"):
            for row in result["results"]:
                if row["variant"] != variant or row["method"] != method or not row["expected"]:
                    continue
                base = baseline[row["id"]]
                base_hit = base["expected_rank"] is not None and base["expected_rank"] <= 5
                hit = row["expected_rank"] is not None and row["expected_rank"] <= 5
                if base_hit == hit:
                    continue
                contrasts.append(
                    "<tr>"
                    + "".join(
                        f"<td>{esc(c)}</td>"
                        for c in (
                            "Existing" if variant == "current" else "Offline clearer meanings",
                            row["split"],
                            row["header"],
                            row["expected_name"],
                            METHODS[method],
                            base["expected_rank"] or "Absent",
                            row["expected_rank"] or "Absent",
                            "Recovered" if hit else "Lost",
                        )
                    )
                    + "</tr>"
                )
    compact = {
        "rows": [
            {
                k: r[k]
                for k in (
                    "variant",
                    "method",
                    "id",
                    "split",
                    "header",
                    "expected_name",
                    "expected_rank",
                    "ranking",
                    "union_size",
                )
            }
            for r in result["results"]
        ],
        "names": {c["canonical_id"]: c["canonical_name"] for c in snapshot["columns"]},
    }
    template = (Path(__file__).resolve().parent / "report-template.html").read_text(
        encoding="utf-8"
    )
    replacements = {
        "@@CURRENT_ALL@@": summary_table(result, "current", "all_positive"),
        "@@CURRENT_HOLDOUT@@": summary_table(result, "current", "holdout"),
        "@@SHADOW_ALL@@": summary_table(result, "meaning_enriched", "all_positive"),
        "@@SHADOW_HOLDOUT@@": summary_table(result, "meaning_enriched", "holdout"),
        "@@WINDOW_ROWS@@": "".join(findings),
        "@@CONTRAST_ROWS@@": "".join(contrasts),
        "@@DATA@@": json.dumps(compact).replace("<", "\\u003c"),
        "@@LATENCY@@": f"{result['ranker_overhead_ms']['median']:.2f}",
        "@@P95@@": f"{result['ranker_overhead_ms']['p95']:.2f}",
        "@@INPUT_HASHES@@": esc(json.dumps(result["input_hashes"], indent=2)),
        "@@INDEX@@": esc(result["index"]["semantic_index_version_id"]),
    }
    for key, value in replacements.items():
        template = template.replace(key, value)
    assert "@@" not in template
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(template, encoding="utf-8")
    print(
        json.dumps(
            {
                "report": str(destination),
                "tables_unchanged": len(before["table_counts"]),
                "current_top5": {
                    m: round(r["recall_at_5"] * r["positive_cases"]) for m, r in metrics.items()
                },
            }
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--snapshot", type=Path, required=True)
    p.add_argument("--evidence-dir", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    build(a.results, a.snapshot, a.evidence_dir, a.output)

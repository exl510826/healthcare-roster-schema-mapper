"""Readable, measured follow-up report; no access to SQL or model providers."""

import argparse
import html
import json
import re
from pathlib import Path

NAMES = {
    "cosine_header": "Header-only cosine",
    "bm25": "BM25 alone",
    "rrf_header_10": "BM25 + cosine + RRF · 10",
    "rrf_header_15": "BM25 + cosine + RRF · 15",
}


def report(result_path, old_path, evidence_dir, destination):
    current = json.loads(result_path.read_text())
    previous = json.loads(old_path.read_text())
    before = json.loads((evidence_dir / "round2-db-before.json").read_text())
    after = json.loads((evidence_dir / "round2-db-after.json").read_text())
    assert before["table_counts"] == after["table_counts"]
    assert (
        current["input_hashes"]["shadow_definitions"]
        == previous["input_hashes"]["shadow_definitions"]
    )
    esc = html.escape
    table_rows = []
    combined_rows = []
    for method, label in NAMES.items():
        s = next(x for x in current["summary"] if x["method"] == method)
        n = s["positive_cases"]
        table_rows.append(
            "<tr>"
            + "".join(
                f"<td>{esc(str(v))}</td>"
                for v in [
                    label,
                    f"{round(s['recall_at_1'] * n)}/{n}",
                    f"{round(s['recall_at_3'] * n)}/{n}",
                    f"{round(s['recall_at_5'] * n)}/{n}",
                    f"{s['recall_at_5']:.1%}",
                ]
            )
            + "</tr>"
        )
        old = next(
            x
            for x in previous["summary"]
            if x["method"] == method
            and x["variant"] == "meaning_enriched"
            and x["split"] == "all_positive"
        )
        total = old["positive_cases"] + n
        old_hits = round(old["recall_at_5"] * old["positive_cases"])
        hits = round(s["recall_at_5"] * n)
        first = round(old["recall_at_1"] * old["positive_cases"]) + round(s["recall_at_1"] * n)
        combined_rows.append(
            "<tr>"
            + "".join(
                f"<td>{esc(str(v))}</td>"
                for v in [
                    label,
                    f"{old_hits}/{old['positive_cases']}",
                    f"{hits}/{n}",
                    f"{old_hits + hits}/{total}",
                    f"{first}/{total}",
                ]
            )
            + "</tr>"
        )
    changes = []
    baseline = {r["id"]: r for r in current["results"] if r["method"] == "cosine_header"}
    for row in current["results"]:
        if row["method"] != "rrf_header_10" or not row["expected"]:
            continue
        base = baseline[row["id"]]
        if row["expected_rank"] != base["expected_rank"]:
            changes.append(
                "<tr>"
                + "".join(
                    f"<td>{esc(str(v))}</td>"
                    for v in [
                        row["header"],
                        row["expected_name"],
                        base["expected_rank"],
                        row["expected_rank"],
                    ]
                )
                + "</tr>"
            )
    template = (Path(__file__).parent / "report-round2-template.html").read_text(encoding="utf-8")
    styles = re.search(
        r"<style>(.*?)</style>",
        (Path(__file__).parent / "report-template.html").read_text(encoding="utf-8"),
        re.S,
    ).group(1)
    data = {
        "rows": [
            {
                k: r[k]
                for k in (
                    "id",
                    "header",
                    "expected_name",
                    "method",
                    "ranking",
                    "expected_rank",
                    "union_size",
                    "split",
                )
            }
            for r in current["results"]
        ],
        "names": {c["canonical_id"]: c["canonical_name"] for c in current["columns"]},
    }
    replacements = {
        "@@STYLE@@": styles,
        "@@TABLE@@": "".join(table_rows),
        "@@COMBINED@@": "".join(combined_rows),
        "@@CHANGES@@": "".join(changes),
        "@@DATA@@": json.dumps(data).replace("<", "\\u003c"),
        "@@HASHES@@": esc(json.dumps(current["input_hashes"], indent=2)),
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
                "fresh_positives": 50,
                "other_probes": 8,
                "working_tables_unchanged": len(before["table_counts"]),
            }
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--previous", type=Path, required=True)
    p.add_argument("--evidence-dir", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    report(a.results, a.previous, a.evidence_dir, a.output)

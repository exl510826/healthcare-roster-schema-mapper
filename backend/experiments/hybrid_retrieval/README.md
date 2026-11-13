# Hybrid retrieval evaluation

This is an isolated experiment. Production modules do not import it. It does not alter
the application's five-candidate setting, catalogue, SQL index, model prompts or mapping jobs.

## What it compares

- The current exact cosine search with the production contextual query.
- A header-only embedding query, reported as a separate change.
- BM25 lexical search using existing canonical names, aliases, abbreviations and definitions.
- Equal-weight Reciprocal Rank Fusion (RRF) over BM25 and either cosine ranking.
- Per-retriever windows of 10 and 15, followed by a final five-candidate list.

A window of 15 means up to 15 candidates **from each retriever**. Their union can have
up to 30 fields before fusion. It does not mean sending 30 fields to JEV or Qwen.
The report separately shows union coverage and final-five retention.

BM25 uses k1=1.2, b=0.75, positive log IDF and unique query terms. Tokenisation
normalises Unicode, splits underscores and camelCase, and matches whole word tokens.
There is no stemming, stopword list, fuzzy matching or label-specific score override.
Zero-evidence documents are absent from the BM25 ranking.

RRF uses `sum(1 / (60 + rank))`, with ranks starting at 1. An absent document adds
no contribution. Canonical ID breaks exact ties deterministically. Raw cosine and
BM25 values are never added together.

## Fair comparison and limits

The baseline uses a SELECT-only snapshot of the actual ready SQL embedding index.
Stored document hashes must match current catalogue documents. The snapshot contains
field definitions and vectors, not uploaded records, samples, keys or model captures.
V2 output-schema eligibility is preserved.

`cases.json` contains synthetic, manually labelled development, holdout and diagnostic
sets. The screenshot wording is a diagnostic recreation with declared context, not a
replay of a verified historical request. Eight ambiguous/unmappable probes are excluded
from positive recall metrics; inspecting their candidates cannot measure rejection accuracy.

`meaning_definitions.json` is an **offline content ablation** with clearer business
definitions and two expanded aliases. It never updates SQL. Keeping it separate shows
whether an improvement came from the ranking method or better catalogue content.
The report does not certify production accuracy, calibrated confidence or the 1% target.
No extra reranker, protected exact-match rule or new model is part of this experiment.

## Run from backend/

```powershell
# Read the working catalogue/index. These commands use SELECT statements only.
.venv/Scripts/python.exe -m experiments.hybrid_retrieval.snapshot --output ../.local/hybrid-retrieval-20261025/catalogue-snapshot.json
.venv/Scripts/python.exe -m experiments.hybrid_retrieval.verify_database --output ../.local/hybrid-retrieval-20261025/working-db-before.json

# Uses the configured local embedding model. Never calls JEV or Qwen decisions.
# Missing query/document vectors are cached locally; retries reuse completed batches.
.venv/Scripts/python.exe -m experiments.hybrid_retrieval.run --snapshot ../.local/hybrid-retrieval-20261025/catalogue-snapshot.json --output ../outputs/hybrid-retrieval-20261025/results.json

.venv/Scripts/python.exe -m pytest experiments/hybrid_retrieval/test_ranking.py -q
.venv/Scripts/python.exe -m experiments.hybrid_retrieval.verify_database --output ../.local/hybrid-retrieval-20261025/working-db-after.json

# Generate the review report after confirming the table-count evidence.
.venv/Scripts/python.exe -m experiments.hybrid_retrieval.report --results ../outputs/hybrid-retrieval-20261025/results.json --snapshot ../.local/hybrid-retrieval-20261025/catalogue-snapshot.json --evidence-dir ../.local/hybrid-retrieval-20261025 --output ../docs/analysis/hybrid-retrieval-evaluation-2026-10-25.html
```

The local Ollama service and its configured embedding model must be available. The
benchmark runs sequential batches of eight and uses the production embedding settings.
It can use local CPU and memory while running. No downloads or dependency changes are needed.

The inputs and results record SHA-256 fingerprints for reproducibility. Do not tune the
candidate algorithm against the holdout cases and then present the same cases as a fresh holdout.

Algorithm references:

- [BM25 defaults](https://www.elastic.co/docs/reference/elasticsearch/index-settings/similarity)
- [RRF formula and rank windows](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)

Review the results with the product owner before implementing any of these changes in
`app/semantic/retrieval.py` or the live pipeline.

## Fresh follow-up: header-only cosine + clearer definitions + BM25 + RRF

`cases-round2.json` contains 50 new positives spanning all 34 V2 fields and 8 separate
ambiguous/unmappable probes. `round2.py` rejects exact normalised-header overlap with
round 1 and checks that the catalogue/definition fingerprints are unchanged. It uses
only the frozen snapshot and local embeddings; it has no SQL connection or writes.

```powershell
.venv/Scripts/python.exe -m experiments.hybrid_retrieval.round2 --snapshot ../.local/hybrid-retrieval-20261025/catalogue-snapshot.json --output ../outputs/hybrid-retrieval-20261025/results-round2.json
.venv/Scripts/python.exe -m experiments.hybrid_retrieval.report_round2 --results ../outputs/hybrid-retrieval-20261025/results-round2.json --previous ../outputs/hybrid-retrieval-20261025/results.json --evidence-dir ../.local/hybrid-retrieval-20261025 --output ../docs/analysis/hybrid-retrieval-round2-2026-10-25.html
```

Use `verify_database` to capture `round2-db-before.json` and `round2-db-after.json` in
the private evidence directory. The report builder checks that their table counts match.
The report shows fresh and combined results, including the earlier NPI typo failure.

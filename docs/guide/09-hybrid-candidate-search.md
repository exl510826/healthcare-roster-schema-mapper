# How the app finds candidates: BM25 + cosine + RRF

[Guide index](README.md) · [Main guide](../AGENT-MAPPER-EXPLAINED.md)

Updated 25 October 2026. This describes the production retrieval code.

## The whole flow

```mermaid
flowchart TD
  Header["Confirm the correct header row"] --> Memory["Try reviewed memory: tiers 0–3"]
  Memory -->|Reviewed match| Draft["Saved draft for human review"]
  Memory -->|True miss| Scope["Only fields allowed in this file's output version"]
  Scope --> Words["BM25: search header words<br/>keep best 10"]
  Scope --> Meaning["Cosine: embed only the source header<br/>keep best 10"]
  Words --> Fuse["Remove duplicate IDs<br/>RRF combines positions"]
  Meaning --> Fuse
  Fuse --> Five["Final Top-5 + business definitions"]
  Five --> JEV["JEV chooses from these five or abstains"]
  JEV -->|Needs help| Qwen["Qwen chooses from the same five or abstains"]
  JEV --> Draft
  Qwen --> Draft
  Draft --> Human["Correct choices → Save Draft → Approve"]
```

Header detection still chooses **which row contains labels**. Hybrid retrieval chooses **which business fields might match one label**. It runs only after the memory tiers have no usable answer. Blank/unsafe duplicates and memory conflicts still need human review.

## Does window 10 mean Top-K?

Yes: **Top-10 inside each search**, before the final shortlist.

| Setting | What it limits | What reaches the model? |
|---|---|---|
| Window 10 | Up to 10 cosine results + 10 BM25 results. | RRF sorts the combined pool; default final Top-5. |
| Window 15 | Up to 15 from each search. | Would still be final Top-5; this is an experiment setting. |
| Final K = 5 | The shortlist after combining. | At most five fields for each header. |

Duplicates are counted once. If the two Top-10 lists share seven fields, the pool has `10 + 10 − 7 = 13` fields. If they share none, it has 20. A small catalogue or no matching BM25 words can produce fewer. The pool is temporary; we do not send all 20 to the models.

## What each method tells us

**BM25: “Which definitions contain useful matching words?”**

```text
Header: National Provider Identifier for the clinician

NPI definition: National Provider Identifier (NPI), the nationwide identifier ...
Medicaid ID definition: State Medicaid provider enrollment identifier ...

The complete phrase gives NPI useful word evidence.
```

BM25 searches the canonical name, domain, description, business definition, datatype, aliases and abbreviations. It splits underscores and camelCase and ignores letter case. `NPI` matches the token `npi`; it does not automatically match `NPI2`. Rare matching words usually help more than words found in most definitions. Long definitions are length-adjusted. We do not use fuzzy spelling or stemming in this version.

**Cosine: “Which definition is closest in meaning?”**

```text
Header: Family name used by this practitioner
Possible meaning: PROVIDER_LAST_NAME
```

The local Qwen3 embedding model turns the header into numbers and compares them with stored canonical vectors. This can find related wording even when it is not an exact word match. It can still confuse nearby meanings.

**RRF: “Which fields rank well in these two searches?”**

RRF uses positions, rather than adding BM25 and cosine scores with unrelated scales.

## An example you can calculate

Illustrative positions, not a measured production trace:

| Field | Cosine position | BM25 position | RRF contribution |
|---|---:|---:|---:|
| NPI | 3 | 1 | `1/63 + 1/61 = 0.03227` |
| Medicaid ID | 1 | 6 | `1/61 + 1/66 = 0.03155` |
| First Name | 2 | No word match | `1/62 = 0.01613` |

NPI finishes above Medicaid ID, although Medicaid ID had the highest cosine score.

```text
RRF score = 1 / (60 + cosine rank) + 1 / (60 + BM25 rank)

Only a rank within 1–10 contributes.
Absent from a branch's Top-10 → that branch contributes zero.
Equal final scores → canonical ID breaks the tie consistently.
```

A field at cosine rank 11 can still enter through BM25. Its cosine score/rank remain visible, but it gets **no cosine contribution**. BM25 inclusion does not guarantee it survives the final Top-5.

## Exactly what gets embedded

Source query:

```text
Instruct: Retrieve the canonical healthcare roster column that best represents the source column and its context.
Query: National Provider Identifier for the clinician
```

The fixed instruction remains the tested instruction. After `Query:` there is **only the header**: no filename, neighbors, metadata, samples, inferred type or repeated header lines. This prevents unrelated Medicaid context from dominating an NPI label.

The canonical document still includes name, domain, description, business definition, datatype, aliases and abbreviations. Examples:

```text
PROVIDER_NPI
National Provider Identifier (NPI), the nationwide identifier for an individual
or organization healthcare provider. Distinct from a state Medicaid enrollment
identifier or taxpayer ID.

PROVIDER_MEDICAID_ID
State Medicaid provider enrollment identifier, such as the MMIS provider number
issued by a state Medicaid program. Distinct from the nationwide NPI and taxpayer ID.
```

The original 34 field meanings received clearer definitions in migration 016. V1 keeps its 33 fields. V2 now has 43 fields following the [billing, directory and age amendments](../V2-CATALOGUE-AMENDMENTS.md). Migration 017 adds the new V2 meanings, targets, aliases and value rules and renames the V2 business labels. Existing IDs and approved mapping history stay in place. Neither migration creates approved mapping knowledge.

JEV and Qwen still receive their separate source context and masked samples. **Header-only applies to candidate search**, not to the whole decision prompt. Their bounded business-definition text limit is now 320 characters so the shipped meanings fit without cutting off the key distinction.

## What the UI scores mean

```text
★ JEV · PROVIDER_NPI
Hybrid rank 1 · Cosine 0.620
BM25 #1 · Cosine #3 · RRF 0.0323
```

| Item | Meaning |
|---|---|
| Hybrid rank | Position after RRF. This determines shortlist order. |
| Cosine | Similarity of two numerical directions. Not approval probability. |
| BM25 rank/score | Word-search position and its separate raw score. |
| RRF | Combined rank score. Never label it “cosine similarity.” |
| JEV/Qwen star | Model advice among shortlisted choices. It can differ from rank 1. |

Hover over a candidate for the branch ranks, raw scores, window and RRF constant. Old saved runs keep their original scores and labels. They are not silently recalculated. Settings shows window 10 and the configured final K; its default is 5.

## Where tables fit

```mermaid
flowchart LR
  C["canonical_columns<br/>names + clearer meanings"] --> Search["Two searches + RRF<br/>temporary Python data"]
  A["canonical_aliases"] --> Search
  L["canonical_lob_applicability<br/>+ lob_targets/output_schemas"] -->|Allowed fields only| Search
  V["catalogue_versions"] --> I["semantic_index_versions"]
  C -->|Explicit Rebuild Index| E["canonical_embeddings"]
  I --> E
  E -->|Read vectors| Search
  H["source_headers<br/>raw label"] --> Search
  Search --> R["sheet_mapping_runs.rows_json<br/>candidates + branch scores + model evidence"]
  R -->|Human approves| D["mapping_decisions.provenance_json"]
  D --> M["approved_mapping_memory"]
```

There is **no BM25 table and no RRF table**. BM25 builds a small in-memory word index from the scoped catalogue for a retrieval batch. RRF combines temporary lists. Source query vectors are also temporary; the app does not insert a new canonical embedding for each upload.

Saved candidates include `rank`, `similarity_score`, `bm25_score`, `cosine_rank`, `bm25_rank`, `rrf_score`, contribution flags, method, window and constant. Model/manual selection provenance keeps the evidence. Read-only candidate retrieval does not approve a mapping or create memory.

## Deployment and older work

Migration `016_hybrid_retrieval.sql` applies the business meanings transactionally and records a catalogue version/audit event. Index query identity is `v3-header-rrf10`. The old index is not compatible with this version; explicitly rebuild it. App startup never seeds or rebuilds automatically.

```powershell
cd D:\Mapper\backend
uv run python -m app.db.migrate migrate
uv run python -m app.semantic.commands rebuild-semantic-index
```

Older approved snapshots remain historical records. An unfinished run whose catalogue/index changed can require a deliberate Re-run Mapping. This avoids silently mixing old and new candidate evidence.

## What testing tells us

Production ranking replay matched all **134 saved hybrid rankings**, including ambiguous/unmappable probes. Among 118 positive synthetic examples, the expected field was in the Top-5 for **117** and first for **105**. One miss is the deliberately misspelled `Nationl Provider Identifer`. Fuzzy spelling is not part of the approved design.

These counts measure shortlist retrieval on authored examples. They do not measure live JEV/Qwen decision accuracy. Ambiguous/unmappable probes are not counted as positive retrieval successes. First-round report rank lists are valid; its stored `cosine_scores` are context-query scores even for header-query variants. The replay compares all rankings and checks raw header-only cosine scores against the fresh second round.

See the dated [first experiment](../analysis/hybrid-retrieval-evaluation-2026-10-25.html) and [fresh second experiment](../analysis/hybrid-retrieval-round2-2026-10-25.html). The [testing guide](04-testing-framework.md) explains isolated SQL/browser tests and the working-data checks.

### Implementation checks completed on 25 October 2026

- Backend: **531 tests passed** across the full run (495) and the separately enabled CR-001/CR-002/scalar-vector/approval/model-call SQL checks (36). All database tests used the isolated database. Six offline ranking tests also passed. The focused migration/index/model-provenance run passed all 19 tests.
- UI: **122 component tests passed**, TypeScript check passed, production build passed.
- Browser: all seven existing workflow/layout/approval checks passed, plus the new hybrid evidence check. It verifies V2 scoping, the exact RRF formula, saved/reloaded scores, model prompt meanings and Settings on desktop/mobile. Providers are synthetic in these browser checks.
- Deployed index: **67 real local canonical embeddings**, ready. Temporary in-memory probes returned NPI at rank 1, Medicaid ID at rank 1 and provider-name suffix at rank 3. No uploaded test record was created.

All 24 working-table counts were unchanged throughout isolated testing. After deployment, record hashes matched for all **17 tables outside the intended catalogue/index updates**, including source files, headers, runs, decisions, memory, targets, rules and model-call captures. Canonical IDs/types/templates/defaults and existing aliases were preserved. The intended writes were clearer canonical meanings, four alias records across V1/V2, a catalogue version/audit event, the migration record and a new 67-vector index. **No test fixtures were written to the working database, and no paid JEV calls were made for testing.**

Code: [hybrid ranking](../../backend/app/semantic/hybrid.py), [header query](../../backend/app/semantic/query_context.py), [runtime retrieval](../../backend/app/semantic/retrieval.py), [business meanings](../../backend/app/data/canonical_meanings_v1.json).

# Phase 7 Specification
## Semantic Retrieval, Canonical Embeddings, Top-K Candidate Generation, and Mapping Workspace Candidate Selection

### Status
Implemented and verified on 2026-10-17. See `docs/phase-7-completion.md` for
test results, real-model browser evidence, evaluation metrics and all 78 acceptance
criteria. Phase 8 has not been started.

Codex must read `AGENTS.md`, then this specification, inspect the repository, preserve Phase 1-6 behavior, implement only Phase 7, run all required tests, report against every acceptance criterion, and stop before Phase 8.

---

## 1. Objective

Introduce deterministic semantic retrieval only for source headers that remain unresolved after the complete memory chain.

Runtime order:

```text
Tier 0
  ↓ no match
Tier 1
  ↓ no match
Tier 2
  ↓ no match
Tier 3
  ↓ no match
Semantic Retrieval
  ↓
Top-K Canonical Candidates
  ↓
Phase 8 Local SLM
```

A memory conflict must stop resolution and must not fall through to semantic retrieval.

Phase 7 answers:

> What could this source header map to?

It does not decide which candidate is correct.

---

## 2. Phase Scope

Included:
- local embedding model integration
- canonical retrieval-document construction
- semantic index versioning
- canonical embedding persistence
- deterministic query-context construction
- exact cosine-similarity search
- ranked Top-K candidate generation
- Mapping Workspace `Top-K Candidates` column
- directly selectable candidate chips/labels
- semantic retrieval provenance
- index health/staleness state
- semantic-index rebuild command
- retrieval evaluation with Recall@K/MRR/latency

Excluded:
- local SLM decision
- model reasoning
- model confidence
- automatic `NO_VALID_MAPPING`
- automatic Tier 3 staging from retrieval
- reranker unless separately approved
- vector database
- full Phase 9 guardrails
- roster transformation

---

## 3. Functional Programming Requirement

Follow `AGENTS.md`.

Prefer module-level pure/small functions such as:

```python
def build_canonical_document(...): ...
def build_query_context(...): ...
def embed_texts(...): ...
def normalize_vector(...): ...
def cosine_top_k(...): ...
def retrieve_candidates(...): ...
```

Do not introduce custom application classes such as `SemanticRetriever`, `EmbeddingService`, repository/service/manager hierarchies, or class-based React components.

Recommended backend modules:

```text
backend/app/semantic/
    documents.py
    query_context.py
    embeddings.py
    index.py
    similarity.py
    retrieval.py
    evaluation.py
    validation.py
```

---

## 4. Embedding Model

Initial model:

```text
Qwen3-Embedding-0.6B
```

Required local model stack:

```text
FastAPI
   ↓
LangChain
   ↓
Ollama
   ↓
Qwen3-Embedding-0.6B
```

Requirements:
- local inference through Ollama
- LangChain is the required application integration layer for model invocation
- no external embedding API
- model name/revision configurable
- Ollama base URL configurable
- embedding failure must not break manual mapping or Tier 0-3
- default embedding dimension: `1024`
- dimension configurable later for evaluation

Do not directly load or invoke the embedding model through:
- Hugging Face `transformers`
- `sentence-transformers`
- vLLM
- llama.cpp Python bindings
- direct model-runtime SDKs

unless a later project decision explicitly changes this requirement.

---

## 5. Local Model Configuration

Phase 7 local-model configuration must come from environment/settings.

Minimum configuration:

```text
OLLAMA_BASE_URL=http://localhost:11434
EMBEDDING_MODEL=<approved Ollama embedding model name>
EMBEDDING_DIMENSION=1024
```

The exact Ollama model tag used in the implementation must be documented in the Phase 7 completion report.

Application code must access Ollama through the LangChain Ollama integration rather than making ad-hoc direct model calls.

The Ollama/LangChain invocation boundary should remain isolated from retrieval/business logic so it can be mocked during tests.

---

## 7. No Vector Database in Phase 7

Use:

```text
SQL Server
   ↓
canonical embeddings
   ↓
Python / NumPy
   ↓
exact cosine similarity
```

Do not add Qdrant, Pinecone, Weaviate, Milvus, or another vector database in Phase 7.

Search code must still be abstract enough to replace later if scale requires it.

---

## 7. Database Scope

Add exactly:

```text
semantic_index_versions
canonical_embeddings
```

Do not add persisted semantic-candidate/history/model-decision tables unless separately approved.

---

## 8. `semantic_index_versions`

Recommended fields:

```text
semantic_index_version_id
catalogue_version_id
embedding_model_name
embedding_model_revision
embedding_dimension
document_template_version
query_instruction_version
status
canonical_count
index_hash
created_at
completed_at
```

Status values:

```text
building
ready
stale
failed
```

Each index belongs to exactly one catalogue version.

When catalogue configuration changes, the prior index becomes `stale`.

If there is no ready semantic index for the current catalogue version, semantic retrieval is unavailable. Never silently use an older index as though it were current.

---

## 9. `canonical_embeddings`

Recommended fields:

```text
canonical_embedding_id
semantic_index_version_id
canonical_id
content_hash
embedding_vector
embedding_dimension
embedding_dtype
created_at
```

Unique:

```text
UNIQUE(semantic_index_version_id, canonical_id)
```

Store vectors as normalized `float32` bytes in SQL Server `VARBINARY(MAX)`.

---

## 10. Canonical Retrieval Document

Create a deterministic document from:

```text
canonical_name
domain
description
business_definition
data_type
aliases
abbreviations
```

Example:

```text
Canonical column: MEMBER_DATE_OF_BIRTH
Domain: Member
Description: Date of birth of the member.
Business definition: The member's birth date.
Data type: date
Aliases: date of birth, birth date, member birth date
Abbreviations: DOB, mbr dob, member dob
```

Do not embed:
- negative keywords
- raw source sample values
- sensitive roster values
- full roster rows

Negative keywords remain candidate metadata for later Phase 8 reasoning.

---

## 11. Query Context

For each post-Tier-3 unresolved header build deterministic context using:

```text
raw_header
normalized_header
inferred_data_type
left_neighbor
right_neighbor
lob
state
provider_name
roster_id
```

Example:

```text
Source header: prov_eff_dt
Normalized header: prov eff dt
Inferred datatype: date
Left neighbor: provider_npi
Right neighbor: provider_term_dt
LOB: MEDICAID
State: TX
Provider: Aetna
Roster ID: R123
```

Do not include raw sample values.

---

## 12. Retrieval Instruction

Use a fixed versioned instruction:

```text
Retrieve the canonical healthcare roster column that best represents the source column and its context.
```

Initial version:

```text
query_instruction_version = v1
```

Do not dynamically generate this instruction.

---

## 13. Retrieval Algorithm

```text
Build query context
    ↓
Generate local embedding
    ↓
L2 normalize
    ↓
Load vectors for current ready semantic index
    ↓
Exact cosine similarity
    ↓
Sort descending
    ↓
Return Top-K
```

Repeated retrieval against unchanged state must return identical ranking.

Default:

```text
SEMANTIC_TOP_K=5
```

Make configurable, recommended range 1-10.

Do not use a hard similarity cutoff to determine `NO_VALID_MAPPING`.

Similarity is evidence, not confidence.

---

## 14. Candidate Contract

Example:

```json
{
  "source_header_id": "SH100",
  "retrieval_status": "retrieved",
  "semantic_index_version_id": "IDX007",
  "candidates": [
    {
      "rank": 1,
      "canonical_id": "CANON_018",
      "canonical_name": "PROVIDER_EFFECTIVE_DATE",
      "similarity_score": 0.873
    }
  ]
}
```

Each candidate must make available:

```text
canonical_id
canonical_name
description
business_definition
domain
data_type
aliases
abbreviations
negative_keywords
LOB applicability
semantic rank
similarity score
```

`similarity_score` must never be displayed or persisted as model confidence.

Phase 7 keeps mapping `confidence = NULL`.

---

## 15. Mapping Workspace — Required `Top-K Candidates` Column

Add a new visible column:

```text
Top-K Candidates
```

Required table order:

```text
Select
Raw Col
Standardized Col
Top-K Candidates
LOB Target
Tier Used
Reasoning
Status
```

The new column appears immediately after `Standardized Col`.

For each semantically retrieved row, render Top-K candidates as directly selectable chips/labels:

```text
[ PROVIDER_EFFECTIVE_DATE ]
[ PROVIDER_TERMINATION_DATE ]
[ MEMBER_EFFECTIVE_DATE ]
[ COVERAGE_EFFECTIVE_DATE ]
[ PROVIDER_START_DATE ]
```

The canonical name is the primary visible label.

Rank/similarity may appear as secondary text or tooltip, e.g.:

```text
PROVIDER_EFFECTIVE_DATE · 0.873
```

Do not render `87.3% confidence`.

---

## 16. Direct Candidate Selection

When a user clicks a Top-K candidate chip:

1. populate `Standardized Col`
2. visually mark that chip selected
3. mark the mapping row dirty/unsaved
4. do not persist automatically
5. do not approve automatically
6. do not automatically choose a LOB target

The selected chip must have a non-color-only state, e.g.:

```text
[ ✓ PROVIDER_EFFECTIVE_DATE ]
```

Use accessible selection attributes.

---

## 17. `NO_VALID_MAPPING`

`NO_VALID_MAPPING` must remain directly selectable near the candidate set, but it is not a semantic candidate returned by embedding search.

Example:

```text
Top-K Candidates:
[ PROVIDER_EFFECTIVE_DATE ]
[ PROVIDER_START_DATE ]
[ MEMBER_EFFECTIVE_DATE ]
[ COVERAGE_EFFECTIVE_DATE ]
[ PROVIDER_TERMINATION_DATE ]

[ NO_VALID_MAPPING ]
```

Existing Phase 3/5 governance rules still apply.

---

## 18. Rows Resolved by Memory

If Tier 0-3 returns `matched`:

```text
Top-K Candidates = —
```

Semantic retrieval must not run.

If a memory tier returns `conflict`:

```text
Top-K Candidates = —
```

Semantic retrieval must not run.

Only true unresolved/no-match rows after Tier 3 receive Top-K candidates.

---

## 19. Human Selection Provenance

If the human clicks a Top-K candidate and saves it:

```text
tier_used = manual
```

Recommended reasoning:

```text
Manually selected from semantic Top-K candidates.
```

Do not use `tier_used = semantic`, because retrieval did not make the final decision.

Preserve system-generated provenance, for example:

```json
{
  "source": "semantic_retrieval",
  "selected_by": "user",
  "semantic_index_version_id": "IDX007",
  "candidate_rank": 2,
  "similarity_score": 0.792
}
```

The browser must not be trusted to forge semantic index version, rank, or similarity score.

Backend must revalidate the selected candidate against the current deterministic retrieval state.

---

## 20. Phase 7 Does Not Automatically Write Mapping Decisions

Semantic retrieval itself must never:
- create a mapping decision
- update a mapping decision
- approve a candidate
- write `NO_VALID_MAPPING`
- create Tier 3 staging entries

Only explicit user Save persists a human-selected candidate.

---

## 21. Semantic Retrieval API

Conceptually:

```http
POST /api/files/{source_file_id}/sheets/{source_sheet_id}/semantic/retrieve
```

Backend flow:

```text
load active source headers
    ↓
run Tier 0-3 resolver
    ↓
exclude memory matched/conflict
    ↓
retrieve only unresolved headers
```

Useful per-row status values:

```text
memory_resolved
memory_conflict
semantic_retrieved
semantic_unavailable
```

---

## 22. Save Revalidation

When saving a Top-K selection the backend must verify:

1. source header belongs to the current active extraction
2. canonical candidate exists and is active
3. selected canonical is present in the reproducible current retrieval result
4. semantic index version is valid/current
5. recorded rank and similarity are truthful
6. `tier_used = manual`
7. reasoning/provenance are system-generated

---

## 23. Semantic Index Rebuild

Provide an idempotent command such as:

```text
uv run ... rebuild-semantic-index
```

Workflow:

```text
read current catalogue
    ↓
build canonical documents
    ↓
generate embeddings
    ↓
normalize vectors
    ↓
create semantic index version
    ↓
write canonical embeddings
    ↓
calculate deterministic index hash
    ↓
mark ready
```

Index hash should incorporate at least:

```text
catalogue version
embedding model identity
embedding dimension
document template version
canonical document content hashes
```

---

## 24. Settings UI

Expose semantic retrieval status under Settings:

```text
Embedding Model: Qwen3-Embedding-0.6B
Embedding Dimension: 1024
Catalogue Version: 19
Indexed Catalogue Version: 19
Semantic Index Version: 8
Status: Ready

[ Rebuild Index ]
```

Support clear states:

```text
Ready
Stale
Building
Failed
Model Unavailable
```

---

## 25. Graceful Failure

If the local semantic stack is unavailable:

```text
Semantic retrieval unavailable.
```

Handle at minimum:

- Ollama service unavailable
- configured embedding model not pulled/installed in Ollama
- LangChain/Ollama invocation failure
- embedding timeout
- embedding response with invalid dimension
- semantic index unavailable/stale/failed

These must continue to work:

- app startup
- upload/extraction
- manual mapping
- catalogue
- audit/history
- Tier 0
- Tier 1
- Tier 2
- Tier 3

Return a clear operational error without crashing the application.

---

## 26. Privacy

Do not send raw sample values or full source rows to the embedding model.

Allowed retrieval context:

```text
source header names
normalized header
inferred datatype
neighbor header names
LOB
state
provider
roster ID
```

After initial local model setup/download, runtime should not require an external AI API.

---

## 27. Retrieval Evaluation

Provide a command such as:

```text
uv run ... evaluate-semantic-retrieval
```

Use human-approved mappings as labels without leaking those label pairs into canonical retrieval documents.

Calculate:

```text
Recall@1
Recall@3
Recall@5
MRR
Mean latency/header
P95 latency/header
```

Primary Phase 7 metric:

```text
Recall@5
```

The retrieval objective is high candidate recall, not final mapping accuracy.

---

## 28. Reranker

Do not add a reranker in the initial Phase 7 baseline.

First evaluate dense retrieval.

A reranker may be added only if retrieval evaluation demonstrates a need and the design is separately approved.

---

## 29. SQL Server Migration

Use the existing migration mechanism.

Migration must:
- add `semantic_index_versions`
- add `canonical_embeddings`
- add foreign keys
- add uniqueness constraints
- add deliberate indexes
- preserve all Phase 1-6 data
- never recreate the database

Recommended indexes:

```text
semantic_index_versions(catalogue_version_id, status)
canonical_embeddings(semantic_index_version_id, canonical_id)
```

---

## 30. Backend Tests — pytest

Must cover:

### Canonical document
- deterministic document construction
- aliases/abbreviations included
- negative keywords excluded from embedding text
- content hash stable

### Query context
- raw/normalized header included
- datatype included
- neighbors included
- LOB/state/provider/roster ID included
- raw sample values excluded

### Embeddings / Local Model Integration
- LangChain Ollama integration is used
- configured `OLLAMA_BASE_URL` is respected
- configured embedding model name is respected
- direct Transformers/sentence-transformers model loading is not used in application code
- dimension
- float32
- L2 normalization
- serialization/deserialization
- Ollama unavailable
- model-not-pulled behavior
- LangChain/Ollama invocation failure
- invalid embedding dimension response
- model boundary can be mocked for deterministic tests

### Index
- catalogue-version binding
- ready/stale/failed status
- stale after catalogue change
- stale index not treated as current
- model unavailable

### Retrieval
- cosine similarity
- deterministic ordering
- Top-K truncation
- deterministic tie handling

### Tier integration
- Tier 0 match prevents retrieval
- Tier 1 match prevents retrieval
- Tier 2 match prevents retrieval
- Tier 3 match prevents retrieval
- memory conflict prevents retrieval
- only Tier 3 no-match retrieves

### Provenance
- clicked candidate saves as manual
- semantic provenance preserved
- client cannot forge index version/rank/score
- backend revalidation works

### Evaluation
- Recall@1
- Recall@3
- Recall@5
- MRR
- latency metrics

---

## 31. Frontend Tests — Vitest + React Testing Library

Must cover:

- `Top-K Candidates` column placement
- candidate chips render
- ranking order preserved
- click populates `Standardized Col`
- selected chip visually indicated
- click marks row dirty
- click does not auto-save
- click does not auto-approve
- separate `NO_VALID_MAPPING`
- memory-resolved row shows `—`
- memory-conflict row shows `—`
- semantic loading/error states
- Settings index state/rebuild UI

---

## 32. Playwright Phase 7 E2E

Required flow:

```text
Start app
    ↓
ensure semantic index is Ready
    ↓
open/upload roster with header unresolved by Tier 0-3
    ↓
run semantic retrieval
    ↓
verify Top-K Candidates column
    ↓
verify candidate chips
    ↓
click candidate #2
    ↓
verify Standardized Col updates
    ↓
verify dirty/unsaved state
    ↓
Save
    ↓
verify persisted tier_used = manual
    ↓
verify semantic provenance retained
```

Also test:

```text
memory-resolved row -> Top-K = —
memory-conflict row -> no retrieval
stale index -> retrieval unavailable but manual mapping still works
```

---

## 33. Acceptance Criteria

### Index
- [ ] `semantic_index_versions` exists.
- [ ] `canonical_embeddings` exists.
- [ ] index is bound to catalogue version.
- [ ] model/revision/dimension are tracked.
- [ ] stale state works.
- [ ] stale index is not silently used as current.
- [ ] rebuild command works.

### Embeddings / Local Model Stack
- [ ] Qwen3-Embedding-0.6B runs locally through Ollama.
- [ ] LangChain is used as the application integration layer.
- [ ] `OLLAMA_BASE_URL` is configuration-driven.
- [ ] embedding model name/tag is configuration-driven.
- [ ] application code does not directly load the model with Transformers, sentence-transformers, vLLM, or llama.cpp bindings.
- [ ] default dimension is 1024.
- [ ] vectors are L2-normalized.
- [ ] vectors are stored in SQL Server.
- [ ] no external embedding API is required.
- [ ] Ollama unavailable/model-not-pulled failures degrade gracefully.

### Retrieval Documents
- [ ] canonical name included.
- [ ] domain included.
- [ ] description included.
- [ ] business definition included.
- [ ] data type included.
- [ ] aliases included.
- [ ] abbreviations included.
- [ ] negative keywords excluded from embedding text.

### Query Context
- [ ] raw/normalized header included.
- [ ] datatype included.
- [ ] neighbors included.
- [ ] filename-derived context included.
- [ ] raw sample values excluded.

### Runtime Order
- [ ] retrieval runs only after Tier 3 no-match.
- [ ] Tier 0 match prevents retrieval.
- [ ] Tier 1 match prevents retrieval.
- [ ] Tier 2 match prevents retrieval.
- [ ] Tier 3 match prevents retrieval.
- [ ] any memory conflict prevents retrieval.

### Top-K
- [ ] default Top-K = 5.
- [ ] Top-K configurable.
- [ ] ranking deterministic.
- [ ] no hard threshold creates `NO_VALID_MAPPING`.
- [ ] similarity is not treated as confidence.

### Mapping Workspace
- [ ] `Top-K Candidates` column exists.
- [ ] it appears immediately after `Standardized Col`.
- [ ] candidates render as directly selectable chips/labels.
- [ ] clicking a candidate populates `Standardized Col`.
- [ ] selected chip is visibly indicated.
- [ ] candidate selection remains unsaved until Save.
- [ ] candidate selection does not auto-approve.
- [ ] `NO_VALID_MAPPING` is separately selectable.
- [ ] resolved/conflict memory rows do not show semantic candidates.

### Provenance
- [ ] human-selected Top-K mapping uses `tier_used = manual`.
- [ ] reasoning identifies Top-K manual selection.
- [ ] semantic index version preserved.
- [ ] candidate rank preserved.
- [ ] similarity score preserved as evidence.
- [ ] client cannot forge semantic provenance.

### Evaluation
- [ ] evaluation command exists.
- [ ] Recall@1 produced.
- [ ] Recall@3 produced.
- [ ] Recall@5 produced.
- [ ] MRR produced.
- [ ] mean latency produced.
- [ ] P95 latency produced.

### Resilience
- [ ] semantic model failure does not break startup.
- [ ] manual mapping works without semantic retrieval.
- [ ] Tier 0-3 work without semantic retrieval.

### Tests
- [ ] backend pytest passes.
- [ ] frontend Vitest passes.
- [ ] Playwright semantic-candidate flow passes.
- [ ] stale-index behavior passes.
- [ ] tier-bypass retrieval tests pass.

### Regression
- [ ] applicable Phase 1-6 tests pass.
- [ ] upload/extraction works.
- [ ] manual mapping works.
- [ ] catalogue works.
- [ ] audit/history works.
- [ ] memory tiers work.
- [ ] startup workflow works.

---

## 34. Required Completion Report

Codex must report:

1. files/components changed
2. SQL migration added/applied
3. Ollama + LangChain embedding-model integration
4. Ollama/model configuration used
5. semantic-index configuration
6. canonical document template
7. query-context template
8. Top-K retrieval behavior
9. Mapping Workspace Top-K UI behavior
10. semantic provenance behavior
11. evaluation metrics
12. commands run
13. pytest results
14. Vitest results
15. Playwright results
16. browser evidence
17. known limitations
18. PASS/FAIL for every acceptance criterion

Do not begin Phase 8.

---

## 35. Frozen Phase 7 Decisions

1. Semantic retrieval runs only after Tier 3 no-match.
2. Memory conflict never falls through to semantic retrieval.
3. Initial embedding model is `Qwen3-Embedding-0.6B`.
4. All local model invocation in Phase 7 uses Ollama as the runtime.
5. LangChain is the required application integration layer for Ollama.
6. Direct application-level model loading through Transformers, sentence-transformers, vLLM, or llama.cpp bindings is prohibited unless explicitly approved later.
7. `OLLAMA_BASE_URL` and embedding model tag are configuration-driven.
8. No external embedding API.
9. Default embedding dimension is 1024.
10. Add `semantic_index_versions`.
11. Add `canonical_embeddings`.
12. Store normalized float32 embeddings in SQL Server.
13. No separate vector database.
14. Use exact cosine similarity in Python/NumPy.
15. Semantic index is tied to catalogue version.
16. Catalogue changes mark prior index stale.
17. Stale index is not silently used as current.
18. Canonical embedding document contains name, domain, description, definition, datatype, aliases and abbreviations.
19. Negative keywords are not embedded.
20. Negative keywords remain candidate metadata.
21. Query context includes header, neighbors, datatype, LOB, state, provider and roster ID.
22. Raw sample values are excluded.
23. Retrieval instruction is fixed/versioned.
24. Default Top-K is 5.
25. No hard similarity threshold determines `NO_VALID_MAPPING`.
26. Similarity is evidence, not confidence.
27. Phase 7 does not automatically create/update mappings.
28. Phase 7 does not auto-select candidates.
29. Add `Top-K Candidates` immediately after `Standardized Col`.
30. Top-K candidates render as selectable chips/labels.
31. Clicking a chip populates `Standardized Col`.
32. Selection remains unsaved until explicit Save.
33. Selection does not auto-approve.
34. Selected candidate chip is visually indicated.
35. `NO_VALID_MAPPING` is separate from semantic candidates.
36. Memory-resolved/conflict rows do not show semantic candidates.
37. Human-selected Top-K decision persists with `tier_used = manual`.
38. Semantic rank/index/score are preserved in provenance.
39. Backend revalidates semantic provenance on save.
40. Semantic failure must not break manual or memory workflows.
41. Provide semantic-index rebuild command.
42. Evaluate Recall@1/3/5, MRR, mean latency and P95 latency.
43. Recall@5 is the primary retrieval-quality metric.
44. No reranker in initial baseline.
45. No SLM mapping decision in Phase 7.
46. Semantic retrieval alone does not create Tier 3 staging entries.

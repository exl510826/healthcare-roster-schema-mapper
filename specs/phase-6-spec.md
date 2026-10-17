# Phase 6 Specification
## Multi-Tier Mapping Memory Engine, Filename-Derived Roster Context, and Governed Tier 3 Registry

### Status

Implemented and verified on 2026-10-16. See `docs/phase-6-completion.md` for results
and the explicit acceptance checklist.

This document is the implementation contract for Phase 6.

Codex must:

1. read `AGENTS.md` completely
2. read `specs/phase-6-spec.md` completely
3. inspect the current repository state
4. preserve all completed Phase 1-5 behavior
5. refer to earlier phase specs only where needed to understand existing contracts
6. implement only Phase 6 scope
7. stop after Phase 6

Do not begin Phase 7 work while implementing this specification.

---

## 1. Objective

Introduce deterministic reuse of previously trusted mapping knowledge.

At the end of Phase 6, Agent-Mapper must:

1. parse roster context from the source filename
2. create deterministic structure fingerprints
3. maintain reusable approved mapping memory
4. resolve mappings through Tier 0, Tier 1, Tier 2, then Tier 3
5. stop on conflicts rather than allowing broader tiers to override narrower evidence
6. treat approved `NO_VALID_MAPPING` decisions as governed negative memory
7. separate Tier 3 staging knowledge from Tier 3 runtime production knowledge
8. allow reviewed/promoted Tier 3 entries to be used on future runs
9. expose memory suggestions in the Mapping Workspace without silently approving them
10. preserve provenance for every memory-derived suggestion

Phase 6 remains fully deterministic.

No embeddings, semantic retrieval, or SLM inference are implemented here.

---

## 2. Runtime Resolution Order

The runtime resolution order is frozen:

```text
New Source Header
      ↓
Tier 0 — Exact Structure
      ↓ no match
Tier 1 — Same Roster Context
      ↓ no match
Tier 2 — Similar Structure
      ↓ no match
Tier 3 — Curated Registry
      ↓ no match
Unresolved
```

In later phases:

```text
Tier 3 unresolved
      ↓
Phase 7 Semantic Retrieval
      ↓
Phase 8 Local SLM
```

Tier 3 is **not** moved after semantic retrieval.

Tier 3 always runs directly after Tier 2.

---

## 3. Phase Boundary

### Included in Phase 6

- deterministic filename parsing
- exact structure fingerprinting
- similarity fingerprint metadata
- approved mapping memory projection
- Tier 0 exact structure reuse
- Tier 1 same roster-context reuse
- Tier 2 similar-structure reuse
- Tier 3 curated registry lookup
- Tier 3 staging table
- human review/promotion foundation for Tier 3 staging
- memory provenance
- conflict detection
- memory rebuild/backfill commands
- Mapping Workspace memory suggestions
- negative memory for approved `NO_VALID_MAPPING`

### Explicitly not included

Do not implement:

- embeddings
- vector database
- semantic retrieval
- Top-K semantic candidates
- local SLM inference
- Jev/TRM
- model confidence
- model-generated staging entries
- full Phase 9 deterministic guardrail framework
- source-roster transformation

The Tier 3 staging schema is prepared in Phase 6, but SLM-generated staging entries become active only in the later model phase.

---

## 4. Mandatory Programming Paradigm

All application code must follow the functional-programming rules in `AGENTS.md`.

### Backend

Prefer:

- pure fingerprint functions
- pure similarity functions
- pure tier-resolution functions
- module-level functions
- explicit inputs/outputs
- immutable data transformations
- functional persistence helpers
- deterministic resolver composition

Do not introduce:

- `MemoryEngine` classes
- `TierResolver` classes
- repository classes
- provider classes
- manager/service classes
- inheritance hierarchies

Recommended conceptual structure:

```text
backend/app/memory/
    filename_context.py
    fingerprints.py
    projection.py
    tier0.py
    tier1.py
    tier2.py
    tier3.py
    resolver.py
    validation.py
```

Example style:

```python
def parse_source_filename(filename: str) -> dict:
    ...

def build_structure_fingerprint(headers: list[dict]) -> dict:
    ...

def calculate_multiset_overlap(current: dict, historical: dict) -> float:
    ...

def resolve_tier_0(...):
    ...

def resolve_tier_1(...):
    ...

def resolve_tier_2(...):
    ...

def resolve_tier_3(...):
    ...

def resolve_memory_mapping(...):
    ...
```

---

## 5. Filename Convention

Source roster filename convention is frozen as:

```text
LOB_state_rosterID_ProviderName_datetime.xlsx
```

CSV files use the same stem convention:

```text
LOB_state_rosterID_ProviderName_datetime.csv
```

Example:

```text
MEDICAID_TX_R123_Aetna_20261016T183000.xlsx
```

Parsed fields:

```text
LOB             = MEDICAID
state           = TX
roster_id       = R123
provider_name   = Aetna
source_datetime = 20261016T183000
```

---

## 6. Filename Parsing Rules

Add parsed metadata to `source_files`:

```text
lob
state
roster_id
provider_name
source_datetime
filename_parse_status
```

Suggested `filename_parse_status` values:

```text
parsed
invalid_format
partial
```

### Required behavior

- parsing must be deterministic
- parsing must not depend on file contents
- raw original filename remains preserved
- invalid filename format must not crash ingestion
- Tier 1 must be skipped if required roster-context fields cannot be parsed safely

### Important naming constraint

The convention is delimiter-based.

Individual filename components must not contain unescaped `_` characters unless a future explicit escaping/encoding convention is introduced.

Do not guess ambiguous filename segmentation.

---

## 7. Tier 1 Roster Context Key

Tier 1 context is frozen as:

```text
LOB
+
state
+
roster_id
+
provider_name
```

Do not use filename alone.

Do not use only `roster_id`.

Example:

```text
MEDICAID + TX + R123 + Aetna
```

is one roster context.

If one of the required fields is unavailable/invalid:

```text
Tier 1 = skipped
```

and resolution proceeds to Tier 2.

No separate `roster_profiles` table is required in Phase 6.

---

## 8. Phase 6 Database Scope

Add:

```text
structure_fingerprints
approved_mapping_memory
tier3_mapping_staging
tier3_mapping_registry
```

Modify:

```text
source_files
mapping_decisions
```

Do not add:

- embeddings tables
- semantic candidate tables
- vector-store tables
- model-response tables

---

## 9. `structure_fingerprints`

Purpose:

Represent one extraction revision's deterministic structure signature.

Recommended schema:

```text
structure_fingerprint_id
source_sheet_id
extraction_revision
exact_structure_hash
ordered_headers_json
header_multiset_json
header_count
created_at
```

Unique constraint:

```text
UNIQUE(source_sheet_id, extraction_revision)
```

---

## 10. Exact Structure Fingerprint

The exact fingerprint must preserve:

- header order
- duplicate headers
- blank headers
- column position
- total column count

Example normalized representation:

```json
[
  [0, "member id"],
  [1, "dob"],
  [2, "address"],
  [3, "address"],
  [4, ""],
  [5, "npi"]
]
```

Serialize deterministically and calculate:

```text
SHA-256(stable JSON serialization)
```

Store as:

```text
exact_structure_hash
```

A different order, duplicate count, blank position, or column count must produce a different exact fingerprint.

---

## 11. `header_multiset_json`

Used for Tier 2 structure-overlap scoring.

Example:

```json
{
  "member id": 1,
  "dob": 1,
  "address": 2,
  "npi": 1
}
```

Rules:

- use normalized headers
- count duplicates
- exclude blank normalized headers from overlap scoring
- remain deterministic

---

## 12. `approved_mapping_memory`

Purpose:

Derived reusable historical evidence for Tier 0, Tier 1, and Tier 2.

This table is **not** the source of truth.

`mapping_decisions` remains authoritative.

Recommended schema:

```text
memory_entry_id
mapping_decision_id
mapping_revision_number
source_header_id
structure_fingerprint_id
normalized_header
canonical_id
lob_target_id
decision_kind
lob
state
roster_id
provider_name
catalogue_version_id
active
created_at
invalidated_at
```

---

## 13. Memory Projection Rules

Only human-reviewed final decisions may enter memory.

Eligible:

```text
status = approved
status = no_mapping
```

Ineligible:

```text
unmapped
draft
rejected
memory suggestion not yet approved
future AI suggestion not yet approved
```

---

## 14. `decision_kind`

Allowed values:

```text
mapping
no_mapping
```

### Positive memory

```text
decision_kind = mapping
canonical_id != NULL
lob_target_id != NULL
```

### Negative memory

```text
decision_kind = no_mapping
canonical_id = NULL
lob_target_id = NULL
```

---

## 15. Memory Lifecycle

When a mapping becomes approved/no_mapping:

- create an active memory entry

When that mapping revision is later changed, reopened, or invalidated:

```text
active = false
invalidated_at = timestamp
```

Do not delete historical memory entries.

When a newer revision is approved:

- create a new memory entry tied to the new revision

---

## 16. Transactional Memory Synchronization

From Phase 6 onward:

```text
BEGIN TRANSACTION

update mapping_decision
insert audit_event
invalidate/create approved_mapping_memory

COMMIT
```

If memory synchronization fails:

```text
ROLLBACK
```

Do not allow approved mapping state and reusable memory projection to diverge.

---

## 17. Backfill Existing Final Decisions

During Phase 6 migration/setup:

- identify current Phase 5 `approved` mappings
- identify current Phase 5 `no_mapping` decisions
- create corresponding active memory entries
- do not fabricate new approval events
- preserve Phase 5 audit history

Provide deterministic backfill behavior.

---

## 18. Tier Resolution Contract

Each tier returns one of:

```text
matched
conflict
no_match
skipped
```

### `matched`

A deterministic reusable outcome is available.

### `conflict`

Relevant trusted evidence disagrees.

### `no_match`

No eligible memory evidence exists.

### `skipped`

Tier is not applicable, for example Tier 1 when filename context is invalid.

---

## 19. Conflict Stop Rule

This rule is frozen:

> A conflict in a more specific tier stops memory resolution.

Do not fall through to a broader tier after conflict.

Example:

```text
Tier 1 = conflict
```

must result in:

```text
manual review required
```

Do not continue to Tier 2 or Tier 3.

---

## 20. Tier 0 — Exact Structure

Tier 0 asks:

> Has this exact ordered roster structure been seen before?

Lookup by:

```text
exact_structure_hash
```

Then match source headers using:

```text
column_index
+
normalized_header
```

Tier 0 can safely resolve duplicate headers because exact position is preserved.

---

## 21. Tier 0 Agreement

If multiple exact-structure historical memories exist:

- all eligible outcomes must agree
- disagreement returns `conflict`
- do not use majority voting

Outcome agreement includes:

```text
decision_kind
canonical_id
lob_target_id
```

For `no_mapping`, both canonical and LOB are null.

---

## 22. Tier 1 — Same Roster Context

Tier 1 asks:

> Has this normalized header been approved before within the same roster context?

Scope:

```text
lob
state
roster_id
provider_name
normalized_header
active memory only
```

If all eligible outcomes agree:

```text
matched
```

If eligible outcomes disagree:

```text
conflict
```

If none:

```text
no_match
```

If filename context is incomplete/invalid:

```text
skipped
```

---

## 23. Duplicate Header Rule Outside Tier 0

Tier 1, Tier 2, and Tier 3 must not automatically resolve a current source header when the same normalized header occurs more than once in the current active structure.

Example:

```text
Address
Address
```

Tier 0 may resolve by exact position.

If Tier 0 does not resolve:

```text
Tier 1-3 -> manual review / unresolved
```

Do not guess duplicate-header semantics.

---

## 24. Tier 2 — Similar Structure

Tier 2 asks:

> Has a sufficiently similar historical roster structure been seen before?

Use deterministic multiset Jaccard similarity.

Formula:

```text
intersection =
sum(min(current_count[h], historical_count[h]))

union =
sum(max(current_count[h], historical_count[h]))

overlap_score =
intersection / union
```

---

## 25. Tier 2 Threshold

Initial configuration:

```text
TIER2_MIN_STRUCTURE_OVERLAP=0.85
```

This must be environment/config driven.

Do not hardcode the value deep inside resolver logic.

---

## 26. Tier 2 Resolution

For historical structures meeting the overlap threshold:

1. current normalized header must exist in the historical structure
2. historical source must have active eligible memory
3. all selected eligible outcomes must agree
4. disagreement returns `conflict`

Do not use majority voting in Phase 6.

Record overlap score as evidence.

Do not treat overlap score as model confidence.

---

## 27. Tier 3 Architecture

Tier 3 is split into two tables:

```text
tier3_mapping_staging
tier3_mapping_registry
```

Runtime Tier 3 lookup reads **only**:

```text
tier3_mapping_registry
```

Runtime Tier 3 must never read pending/rejected staging entries.

---

## 28. `tier3_mapping_staging`

Purpose:

Hold newly discovered candidate mappings awaiting human review before they become reusable Tier 3 knowledge.

Recommended schema:

```text
tier3_staging_id
normalized_header
canonical_id
lob_target_id

lob
state
provider_name

source_mapping_decision_id
source_header_id

discovered_by
model_name
model_version

reasoning_summary
model_confidence

review_status
reviewed_at
reviewed_by

created_at
updated_at
```

---

## 29. Tier 3 Staging Status

Allowed values:

```text
pending
approved
rejected
```

A rejected staging entry is retained.

Do not delete it.

This preserves negative review feedback for later model phases.

---

## 30. Staging Source in Phase 6

Phase 6 prepares the table and review/promotion logic.

Because Phase 6 has no model:

- no SLM-generated staging entries are required yet
- staging may be populated manually or by deterministic development/test fixtures
- model-generated staging population is activated in Phase 8

Do not simulate AI-generated discoveries in production Phase 6 logic.

---

## 31. `tier3_mapping_registry`

Purpose:

Curated production Tier 3 knowledge used during real-time memory resolution.

Recommended schema:

```text
tier3_mapping_id
normalized_header
canonical_id
lob_target_id

lob
state
provider_name

decision_kind

support_count
source_count

approved_from_staging_id
active

created_at
updated_at
```

Runtime Tier 3 reads from this table only.

---

## 32. Tier 3 Scope

Tier 3 supports context-aware scope.

Fields may be nullable:

```text
lob
state
provider_name
```

Examples:

### Global

```text
normalized_header = npi
lob = NULL
state = NULL
provider_name = NULL
```

### LOB scoped

```text
normalized_header = plan code
lob = MEDICAID
state = NULL
provider_name = NULL
```

### LOB + state scoped

```text
normalized_header = plan code
lob = MEDICAID
state = TX
provider_name = NULL
```

### LOB + state + provider scoped

```text
normalized_header = provider id
lob = MEDICAID
state = TX
provider_name = Aetna
```

---

## 33. Tier 3 Specificity Precedence

When multiple active registry entries match:

```text
LOB + State + Provider
        ↓
LOB + State
        ↓
LOB
        ↓
Global
```

Most specific matching scope wins.

If multiple entries at the same specificity disagree:

```text
conflict
```

Do not fall back to a broader Tier 3 scope after a same-specificity conflict.

---

## 34. Tier 3 Promotion

When a human approves a staging entry:

```text
BEGIN TRANSACTION

validate staging row
validate canonical
validate LOB target
validate applicability
insert/update tier3_mapping_registry
update staging.review_status = approved
set reviewed_at/reviewed_by
insert audit event

COMMIT
```

If any step fails:

```text
ROLLBACK
```

Promotion must be atomic.

---

## 35. Tier 3 Rejection

When reviewer rejects:

```text
tier3_mapping_staging.review_status = rejected
```

Persist:

```text
reviewed_at
reviewed_by
```

Insert an audit event.

Do not create/update the registry.

Do not delete the staging row.

---

## 36. Tier 3 Runtime Lookup

Tier 3 executes only after:

```text
Tier 0 -> no_match/skipped
Tier 1 -> no_match/skipped
Tier 2 -> no_match/skipped
```

Then lookup:

```text
tier3_mapping_registry
WHERE active = true
AND normalized_header = current normalized header
```

Apply context specificity rules.

Possible output:

```text
matched
conflict
no_match
```

---

## 37. Tier 3 Negative Mapping

Tier 3 registry may contain:

```text
decision_kind = no_mapping
```

with:

```text
canonical_id = NULL
lob_target_id = NULL
```

Negative mapping entries follow the same review and scope rules as positive mappings.

---

## 38. Basic Reuse Safety Validation

Before returning any memory-derived mapping, validate at minimum:

- canonical exists
- canonical is active
- LOB target exists when required
- LOB target is active
- canonical/LOB applicability is not explicitly contradictory
- memory entry is active
- referenced catalogue state is still usable

Optional conservative primitive datatype compatibility may be used.

These are basic reuse-safety checks only.

The full deterministic guardrail framework remains Phase 9.

---

## 39. Confidence

Phase 6 has no model-based confidence.

Therefore:

```text
mapping_decisions.confidence = NULL
```

Memory metrics such as:

```text
support_count
source_count
structure_overlap_score
agreement_ratio
```

are evidence, not confidence.

Do not map them into the `confidence` field.

---

## 40. Mapping Provenance

Extend `mapping_decisions` with:

```text
provenance_json
```

System-owned.

Example Tier 0:

```json
{
  "source": "memory",
  "tier": "tier_0",
  "structure_fingerprint_id": "FP001",
  "memory_entry_ids": ["MEM001"]
}
```

Tier 1:

```json
{
  "source": "memory",
  "tier": "tier_1",
  "support_count": 4,
  "memory_entry_ids": ["MEM001", "MEM002", "MEM003", "MEM004"]
}
```

Tier 2:

```json
{
  "source": "memory",
  "tier": "tier_2",
  "structure_overlap_score": 0.91,
  "memory_entry_ids": ["MEM021"]
}
```

Tier 3:

```json
{
  "source": "memory",
  "tier": "tier_3",
  "tier3_mapping_id": "T3M001",
  "scope": {
    "lob": "MEDICAID",
    "state": "TX",
    "provider_name": null
  }
}
```

Client cannot set this field directly.

---

## 41. `tier_used`

Valid Phase 6 values:

```text
manual
tier_0
tier_1
tier_2
tier_3
```

`manual` remains valid for human-selected/overridden decisions.

---

## 42. Memory Suggestion UI Behavior

Memory resolution must not immediately persist mappings.

Workflow:

```text
Open Mapping Workspace
      ↓
Resolve memory
      ↓
Show suggestions
      ↓
User may apply suggestions
      ↓
Unsaved UI state
      ↓
Save
      ↓
Persist mapping decisions
```

Do not auto-save memory suggestions.

Do not auto-approve memory suggestions.

---

## 43. Apply Memory Suggestions

Provide a UI action such as:

```text
Apply Memory Suggestions
```

Only `matched` rows are applied.

`conflict` and `no_match` rows remain unresolved/manual.

Applied suggestions remain unsaved until explicit Save.

---

## 44. Manual Override

If memory suggests:

```text
dob -> MEMBER_DATE_OF_BIRTH
tier_1
```

and user changes it to another mapping before save:

persist:

```text
tier_used = manual
```

Recommended reasoning summary:

```text
User manually changed the memory suggestion.
```

Do not retain false memory provenance as the final source.

---

## 45. Accepting Unchanged Suggestion

If a user accepts the memory suggestion unchanged:

persist the corresponding:

```text
tier_used = tier_0 / tier_1 / tier_2 / tier_3
```

and system-generated provenance.

If later human-approved, that mapping may enter `approved_mapping_memory` as a new trusted observation.

---

## 46. Backend Provenance Revalidation

Never trust client-provided tier/provenance.

On save of a memory-derived suggestion, backend must:

1. recompute or revalidate the relevant memory resolution
2. verify canonical ID
3. verify LOB target ID
4. verify tier
5. verify referenced memory/registry evidence
6. generate `tier_used`
7. generate `reasoning_summary`
8. generate `provenance_json`

Client attempts to forge Tier 0-3 provenance must be rejected/ignored.

---

## 47. Memory Conflict UI

For conflict:

```text
Memory conflict — manual review required
```

Do not preselect one of the conflicting outcomes.

Show useful evidence such as:

- conflicting canonical names
- tier where conflict occurred
- support counts where applicable

Do not expose hidden reasoning.

---

## 48. Memory Summary UI

Recommended workspace summary:

```text
Tier 0      18
Tier 1       6
Tier 2       3
Tier 3       2
Conflicts    1
Unresolved   5
```

This is informational only.

---

## 49. Memory Resolution API

Conceptually:

```http
POST /api/files/{source_file_id}/sheets/{source_sheet_id}/memory/resolve
```

Response per source header:

```json
{
  "source_header_id": "SH001",
  "resolution": "matched",
  "tier": "tier_1",
  "standardized_col_id": "CANON_004",
  "lob_target_id": "LOB_001",
  "reasoning_summary": "Previously approved within the same roster context.",
  "evidence": {
    "support_count": 4
  }
}
```

Possible resolution values:

```text
matched
conflict
no_match
skipped
```

Repeated calls with unchanged database state must return identical results.

---

## 50. Tier 3 Review API

Conceptually:

```http
GET /api/tier3/staging
```

Filters:

- review status
- normalized header
- LOB
- state
- provider
- canonical
- date range

Approve:

```http
POST /api/tier3/staging/{tier3_staging_id}/approve
```

Reject:

```http
POST /api/tier3/staging/{tier3_staging_id}/reject
```

Registry:

```http
GET /api/tier3/registry
```

Optional activate/deactivate endpoints may be provided if needed.

---

## 51. Tier 3 Review UI

Phase 6 should provide a lightweight review surface, potentially under Settings or a dedicated memory/admin section.

Staging table should show:

```text
Normalized Header
Proposed Canonical
LOB Target
LOB
State
Provider
Discovered By
Reasoning Summary
Review Status
Created At
```

Actions:

```text
Approve
Reject
```

Pending rows only should be promotable.

---

## 52. Memory Rebuild Command

Provide an idempotent command to rebuild:

```text
approved_mapping_memory
```

from authoritative current mapping decisions.

Conceptually:

```text
uv run ... rebuild-mapping-memory
```

Requirements:

- deterministic
- safe to rerun
- does not change mapping decisions
- does not fabricate mapping audit events
- invalid/rejected/draft decisions do not become memory
- final active memory matches current eligible mapping truth

---

## 53. Fingerprint Backfill

Phase 6 migration/setup must generate fingerprints for all existing:

```text
source_sheet
+
extraction_revision
```

combinations.

Include superseded historical revisions from Phase 5.

Do not create multiple fingerprints for the same extraction revision.

---

## 54. Audit Integration

Phase 6 governed changes must emit Phase 5 audit events.

At minimum audit:

- Tier 3 staging approval
- Tier 3 staging rejection
- Tier 3 registry activation/deactivation
- filename-context correction if editable
- memory rebuild summary if desired as system metadata

Do not flood audit history with every read-only resolver call.

---

## 55. SQL Server Migration

Use the existing migration mechanism.

Phase 6 migration must:

- extend `source_files` with parsed filename metadata
- extend `mapping_decisions` with `provenance_json`
- create `structure_fingerprints`
- create `approved_mapping_memory`
- create `tier3_mapping_staging`
- create `tier3_mapping_registry`
- add required foreign keys
- add deliberate indexes/uniqueness constraints
- backfill structure fingerprints
- backfill eligible approved/no_mapping memory
- preserve all Phase 1-5 data

Do not recreate the database.

---

## 56. Recommended Indexing

At minimum consider:

```text
structure_fingerprints(exact_structure_hash)

approved_mapping_memory(
    active,
    normalized_header,
    lob,
    state,
    roster_id,
    provider_name
)

tier3_mapping_registry(
    active,
    normalized_header,
    lob,
    state,
    provider_name
)

tier3_mapping_staging(
    review_status,
    normalized_header,
    created_at
)
```

Index design should remain SQL Server appropriate.

---

## 57. Backend Testing — pytest

### Filename Parsing

Test:

- valid `.xlsx`
- valid `.csv`
- expected five components
- invalid format
- ambiguous underscore format
- invalid datetime
- Tier 1 skipped when required context invalid

### Structure Fingerprints

Test:

- identical structure -> identical hash
- different order -> different hash
- duplicate count change -> different hash
- blank position change -> different hash
- column-count change -> different hash
- stable deterministic JSON

### Tier 0

Test:

- exact structure match
- duplicate headers resolved by position
- positive memory
- no_mapping memory
- conflicting exact histories -> conflict
- inactive memory ignored

### Tier 1

Test:

- same LOB/state/roster/provider match
- different roster ID ignored
- different state ignored
- different provider ignored
- malformed filename context -> skipped
- conflict stops resolver

### Tier 2

Test:

- multiset Jaccard calculation
- threshold respected
- duplicate counts matter
- below threshold ignored
- matching normalized header required
- conflicting eligible similar structures -> conflict

### Tier 3

Test:

- registry only is used at runtime
- pending staging ignored
- rejected staging ignored
- global scope
- LOB scope
- LOB+state scope
- LOB+state+provider scope
- most-specific scope precedence
- same-specificity disagreement -> conflict
- positive mapping
- no_mapping
- inactive registry ignored

### Memory Lifecycle

Test:

- approved -> memory created
- no_mapping -> negative memory created
- reopened -> memory invalidated
- rejected -> memory invalidated
- reapproved -> new active memory entry
- rebuild command deterministic

### Provenance

Test:

- client cannot forge tier
- client cannot forge memory IDs
- client cannot forge overlap score
- backend revalidation works

### Safety

Test:

- inactive canonical blocks reuse
- inactive LOB blocks reuse
- contradictory applicability blocks reuse
- duplicate current normalized header skipped outside Tier 0

---

## 58. Frontend Testing — Vitest + React Testing Library

Minimum coverage:

- memory suggestions displayed
- tier labels displayed
- Apply Memory Suggestions
- conflict state
- unresolved state
- duplicate-header conservative behavior
- manual override converts to manual provenance
- memory summary counts
- Tier 3 staging list
- Tier 3 approve
- Tier 3 reject
- Tier 3 registry list
- error/loading states

---

## 59. Playwright — Phase 6 E2E

Required flows:

### Tier 1

```text
Upload roster A
    ->
manually map
    ->
approve
    ->
upload roster B with same filename context key
    ->
memory resolve
    ->
Tier 1 suggestion appears
    ->
apply
    ->
save
```

### Tier 0

```text
Upload another roster with exact same ordered structure
    ->
Tier 0 suggestions appear
```

### Tier 2

```text
Upload sufficiently similar structure
    ->
Tier 2 suggestions appear
```

### Tier 3

```text
Create/promote a staging entry
    ->
verify registry contains it
    ->
upload unresolved roster/header
    ->
Tier 0 no match
    ->
Tier 1 no match
    ->
Tier 2 no match
    ->
Tier 3 registry resolves
```

### Conflict

```text
Create conflicting trusted memory
    ->
verify resolver stops at conflict
    ->
verify broader tier is not used
```

---

## 60. Phase 6 Acceptance Criteria

### Filename Context

- [ ] filename convention is parsed deterministically.
- [ ] `lob`, `state`, `roster_id`, `provider_name`, and `source_datetime` are persisted.
- [ ] malformed filenames do not crash ingestion.
- [ ] ambiguous filenames are not guessed.
- [ ] Tier 1 is skipped when context is invalid.

### Fingerprints

- [ ] `structure_fingerprints` exists.
- [ ] exact hash preserves order.
- [ ] exact hash preserves duplicates.
- [ ] exact hash preserves blanks/positions.
- [ ] multiset metadata is deterministic.
- [ ] existing extraction revisions are backfilled.

### Approved Memory

- [ ] `approved_mapping_memory` exists.
- [ ] mapping decisions remain source of truth.
- [ ] only approved/no_mapping decisions enter memory.
- [ ] reopened/rejected/changed decisions invalidate memory.
- [ ] historical memory is retained.
- [ ] rebuild command works and is idempotent.

### Tier 0

- [ ] exact structure lookup works.
- [ ] duplicate headers can be resolved by position.
- [ ] disagreement produces conflict.
- [ ] no majority voting occurs.

### Tier 1

- [ ] lookup uses LOB+state+roster_id+provider_name.
- [ ] exact normalized header is required.
- [ ] malformed context skips Tier 1.
- [ ] disagreement produces conflict.

### Tier 2

- [ ] multiset Jaccard is implemented.
- [ ] default threshold is configurable at 0.85.
- [ ] similar structures resolve deterministically.
- [ ] disagreement produces conflict.
- [ ] overlap score is evidence, not confidence.

### Tier 3

- [ ] `tier3_mapping_staging` exists.
- [ ] `tier3_mapping_registry` exists.
- [ ] runtime Tier 3 reads registry only.
- [ ] Tier 3 runs directly after Tier 2.
- [ ] staging pending/rejected rows never resolve runtime mappings.
- [ ] staging approval promotes atomically to registry.
- [ ] staging rejection is retained.
- [ ] context specificity precedence works.
- [ ] same-specificity conflict stops resolution.
- [ ] Tier 3 can represent `NO_VALID_MAPPING`.

### Resolution Order

- [ ] Tier 0 executes first.
- [ ] Tier 1 executes after Tier 0 no-match/skipped.
- [ ] Tier 2 executes after Tier 1 no-match/skipped.
- [ ] Tier 3 executes after Tier 2 no-match/skipped.
- [ ] higher-tier conflict stops resolution.
- [ ] unresolved after Tier 3 remains unresolved.
- [ ] no semantic/model fallback exists yet.

### Workspace

- [ ] memory suggestions are visible.
- [ ] suggestions are not auto-saved.
- [ ] suggestions are not auto-approved.
- [ ] Apply Memory Suggestions works.
- [ ] conflicts remain unresolved.
- [ ] manual override changes final provenance to manual.
- [ ] unchanged accepted suggestion preserves tier provenance.
- [ ] memory summary is available.

### Provenance

- [ ] `provenance_json` exists.
- [ ] client cannot forge provenance.
- [ ] backend revalidates memory-derived saves.
- [ ] `tier_used` supports manual/tier_0/tier_1/tier_2/tier_3.
- [ ] confidence remains NULL.

### Governance

- [ ] Tier 3 approval/rejection emits audit events.
- [ ] memory synchronization is transactional with governed mapping updates.
- [ ] no runtime resolver read generates noisy audit rows.

### Tests

- [ ] backend pytest suite passes.
- [ ] frontend Vitest suite passes.
- [ ] Tier 0 Playwright flow passes.
- [ ] Tier 1 Playwright flow passes.
- [ ] Tier 2 Playwright flow passes.
- [ ] Tier 3 promotion/runtime flow passes.
- [ ] conflict-stop browser test passes.

### Regression

- [ ] applicable Phase 1 tests pass.
- [ ] applicable Phase 2 tests pass.
- [ ] applicable Phase 3 tests pass.
- [ ] applicable Phase 4 tests pass.
- [ ] applicable Phase 5 tests pass.
- [ ] upload/extraction still works.
- [ ] manual mapping still works.
- [ ] catalogue management still works.
- [ ] history/audit still works.
- [ ] startup workflow still works.

---

## 61. Required Phase Completion Report

At completion, Codex must report:

1. files/components changed
2. SQL migration added/applied
3. new/modified tables and fields
4. filename parsing behavior
5. fingerprint algorithm implemented
6. Tier 0 behavior
7. Tier 1 behavior
8. Tier 2 behavior
9. Tier 3 staging/registry behavior
10. memory lifecycle/rebuild behavior
11. API endpoints added/changed
12. commands run
13. pytest results
14. Vitest results
15. Playwright results
16. browser walkthrough evidence
17. known limitations
18. explicit PASS/FAIL against every Phase 6 acceptance criterion

Do not begin Phase 7.

---

## 62. Frozen Phase 6 Decisions

1. Runtime resolution order is Tier 0 -> Tier 1 -> Tier 2 -> Tier 3.
2. Tier 3 remains directly after Tier 2.
3. Filename format is `LOB_state_rosterID_ProviderName_datetime`.
4. Parsed filename context is persisted on `source_files`.
5. Tier 1 context key is `LOB + state + roster_id + provider_name`.
6. No separate `roster_profiles` table is introduced.
7. Add `structure_fingerprints`.
8. Add `approved_mapping_memory`.
9. Add `tier3_mapping_staging`.
10. Add `tier3_mapping_registry`.
11. Add `provenance_json` to `mapping_decisions`.
12. Mapping decisions remain source of truth.
13. Approved memory is a derived projection.
14. Only approved and human-confirmed `no_mapping` enter approved memory.
15. Memory entries are invalidated, not deleted.
16. Reapproval creates a new memory entry tied to the new revision.
17. Exact structure fingerprint is order-sensitive.
18. Exact structure fingerprint is duplicate-sensitive.
19. Exact structure fingerprint preserves blank position.
20. Tier 0 may resolve duplicate headers by position.
21. Tier 1-3 do not auto-resolve duplicate normalized headers in the current structure.
22. Tier 2 uses multiset Jaccard overlap.
23. Initial Tier 2 threshold is 0.85 and configurable.
24. A conflict in a more specific tier stops resolution.
25. No majority voting is used in Phase 6.
26. Runtime Tier 3 reads only from `tier3_mapping_registry`.
27. `tier3_mapping_staging` is never used directly for runtime mapping.
28. Tier 3 staging entries require human review before promotion.
29. Rejected staging entries are retained.
30. Tier 3 supports global and context-scoped entries.
31. Tier 3 specificity order is LOB+State+Provider -> LOB+State -> LOB -> Global.
32. Same-specificity Tier 3 disagreement is a conflict.
33. Tier 3 may store positive mappings and `NO_VALID_MAPPING`.
34. Phase 6 prepares staging for later SLM discoveries but does not perform SLM inference.
35. Memory suggestions do not auto-save.
36. Memory suggestions do not auto-approve.
37. Backend revalidates memory provenance on save.
38. Manual override changes final provenance to `manual`.
39. Unchanged accepted suggestions preserve their Tier 0-3 provenance.
40. Phase 6 confidence remains NULL.
41. Support, overlap, and agreement metrics are evidence, not confidence.
42. Basic canonical/LOB/applicability reuse validation is required.
43. Full business guardrails remain Phase 9.
44. Provide an idempotent memory rebuild command.
45. No embeddings, vector search, semantic retrieval, or local SLM inference are implemented in Phase 6.

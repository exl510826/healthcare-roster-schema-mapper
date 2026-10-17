# Phase 3 Specification
## Manual Mapping UI, Decision Persistence, Approval States, and Export

### Status

Implemented under the user's instruction to start this specification. All frozen
Phase 3 decisions are preserved. See `docs/phase-3-completion.md` for verification.

This document is the implementation contract for Phase 3.

Codex must:

1. read `AGENTS.md` completely
2. read `specs/phase-3-spec.md` completely
3. inspect the current repository state
4. preserve all completed Phase 1 and Phase 2 behavior
5. refer to earlier phase specs only where needed to understand an existing contract
6. implement only Phase 3 scope
7. stop after Phase 3

Do not begin Phase 4 work while implementing this specification.

---

## 1. Objective

Turn the extracted headers from Phase 2 into a complete manual mapping workflow.

At the end of Phase 3, a user must be able to:

1. open a previously uploaded/extracted roster
2. review one row per extracted source header
3. manually select a standardized canonical column
4. manually select a LOB target
5. explicitly select `NO_VALID_MAPPING`
6. save mapping decisions
7. approve or reject mapping decisions
8. filter/search/sort mapping rows
9. inspect source-header context
10. export current saved mappings as CSV or JSON

Phase 3 is the first phase where the product becomes fully useful for manual roster mapping.

Phase 3 does **not** implement AI suggestions, mapping-memory tiers, semantic retrieval, model inference, or reusable approved-memory behavior.

---

## 2. Phase Boundary

### Included in Phase 3

```text
Phase 2 extracted headers
        ->
Manual Mapping Workspace
        ->
User selects Standardized Column
        ->
User selects LOB Target
        ->
User saves
        ->
User approves/rejects/no-mapping
        ->
Persist mapping decision
        ->
Export CSV / JSON
```

### Explicitly not included

Do not implement:

- Tier 0 exact-structure reuse
- Tier 1 roster-specific mapping reuse
- Tier 2 similar-roster/header-overlap reuse
- Tier 3 global mapping knowledge base
- embeddings
- semantic retrieval
- candidate generation
- SLM/Jev/TRM/model inference
- AI-generated mapping suggestions
- model confidence
- calibrated thresholds
- automated LOB inference
- reusable approved mapping memory
- audit-event history
- semantic candidate persistence
- source-roster transformation
- downstream production writes

---

## 3. Mandatory Programming Paradigm

All application code must follow the functional-programming rules in `AGENTS.md`.

### Backend

Prefer:

- pure validation functions
- module-level functions
- explicit arguments/returns
- functions for DB operations
- functions for state transitions
- functions for export generation
- immutable data flow
- callable-based dependencies

Do not introduce:

- mapping-service classes
- repository classes
- approval-manager classes
- export-manager classes
- provider classes
- controller classes
- inheritance hierarchies

Example style:

```python
def validate_mapping_decision(...):
    ...

def build_mapping_record(...):
    ...

def save_mapping_decisions(...):
    ...

def apply_status_transition(...):
    ...

def export_mapping_rows(...):
    ...
```

### Frontend

Use:

- functional React components
- hooks
- reducers when useful
- pure helper functions
- immutable updates

Do not use class-based React components.

---

## 4. Existing Phase 1 and Phase 2 Constraints

Preserve:

- separate top-level `ui/` and `backend/`
- React + TypeScript + Vite
- FastAPI
- `uv`
- SQL Server
- `pyodbc`
- Windows Authentication
- existing migration system
- existing startup workflow
- existing canonical columns
- existing LOB targets
- existing file upload
- existing sheet handling
- existing header extraction
- existing normalization
- existing sample-value capture
- existing primitive data-type inference
- existing neighbor-header context
- existing Phase 1 and Phase 2 tests

Do not redesign earlier-phase components without a direct Phase 3 requirement.

---

## 5. Phase 3 Database Scope

Add exactly one new primary application table:

```text
mapping_decisions
```

Do not add:

```text
approved_mapping_memory
audit_events
semantic_candidates
structure_cache
roster_mapping_memory
global_mapping_knowledge
```

Those belong to later phases.

---

## 6. `mapping_decisions`

Purpose:

Represent the current saved mapping decision for one extracted source header.

### Proposed schema

```text
mapping_decision_id
source_header_id
standardized_col_id
lob_target_id
tier_used
reasoning_summary
status
confidence
created_at
updated_at
reviewed_at
```

### Relationships

```text
source_headers
    1
    |
    +---- 0..1 mapping_decisions
```

Phase 3 should enforce:

```text
UNIQUE(source_header_id)
```

There is one current mapping decision per extracted source header.

Historical edits are not stored as multiple decision rows in Phase 3.

Audit/history behavior belongs to Phase 5.

---

## 7. `mapping_decision_id`

Requirements:

- stable internal primary key
- generated by the application/database according to the existing project convention
- independent of the source header text

Do not key mapping decisions by `raw_header`.

---

## 8. `source_header_id`

Foreign key to:

```text
source_headers.source_header_id
```

This is the authoritative identity of the source column.

Duplicate raw headers must remain independently mappable.

Example:

```text
Address
Address
Address
```

must still correspond to three distinct `source_header_id` values.

---

## 9. `standardized_col_id`

Foreign key to:

```text
canonical_columns.canonical_id
```

Store the stable canonical ID.

Do not persist only the display name.

Only active canonical columns should be selectable for new mappings by default.

---

## 10. `NO_VALID_MAPPING`

`NO_VALID_MAPPING` is a valid user-facing choice, but it is **not** a canonical column record.

Do not create a fake `canonical_columns` row for it.

Persist:

```text
standardized_col_id = NULL
lob_target_id = NULL
status = no_mapping
```

The UI should display:

```text
NO_VALID_MAPPING
```

as an explicit option in the standardized-column selector.

When selected:

- LOB Target must be disabled/cleared
- status becomes `no_mapping`
- `reasoning_summary` becomes a truthful system-generated explanation

Recommended reasoning text:

```text
User selected NO_VALID_MAPPING.
```

---

## 11. `lob_target_id`

Foreign key to:

```text
lob_targets.lob_target_id
```

For Phase 3:

- show active configured LOB targets
- allow the human user to choose manually
- do not infer LOB target
- do not use AI to rank LOB targets
- do not filter by file-level context unless such filtering already exists from an earlier frozen requirement

For a normal mapping, approval requires:

```text
standardized_col_id != NULL
lob_target_id != NULL
```

For `NO_VALID_MAPPING`:

```text
lob_target_id = NULL
```

---

## 12. `tier_used`

For all Phase 3 manual mappings:

```text
manual
```

This value is system-generated and read-only.

Do not allow the user to edit `tier_used`.

---

## 13. `reasoning_summary`

Purpose:

Store concise provenance/evidence, not hidden reasoning.

Phase 3 must use deterministic system-generated text.

Examples:

### Normal manual mapping

```text
Manually selected by user.
```

### No valid mapping

```text
User selected NO_VALID_MAPPING.
```

### Rejected mapping

```text
Mapping rejected by user.
```

Do not create free-form chain-of-thought or fabricate AI reasoning.

The field is read-only in the UI.

---

## 14. `confidence`

Phase 3 performs no model inference.

Therefore:

```text
confidence = NULL
```

for all Phase 3 decisions.

Do not assign artificial confidence to human selections.

---

## 15. Status Model

Phase 3 uses:

```text
unmapped
draft
approved
rejected
no_mapping
```

Future phases may later introduce:

```text
suggested
needs_review
```

but Phase 3 does not produce those values.

---

## 16. Status Semantics

### `unmapped`

No saved mapping exists yet.

This state may be derived for source headers with no `mapping_decisions` row rather than physically stored.

### `draft`

A user has selected a normal mapping and saved it, but has not approved it.

Required:

```text
standardized_col_id != NULL
lob_target_id != NULL
```

### `approved`

The user explicitly confirms the current mapping.

Required:

```text
standardized_col_id != NULL
lob_target_id != NULL
reviewed_at != NULL
```

Approval in Phase 3 does **not** populate reusable approved memory.

### `rejected`

The user explicitly rejects the current selected mapping.

Keep the current selected values for Phase 3 unless changed manually.

### `no_mapping`

Explicit user decision representing:

```text
NO_VALID_MAPPING
```

Persist:

```text
standardized_col_id = NULL
lob_target_id = NULL
status = no_mapping
```

---

## 17. Approval Eligibility

### Normal mapping

A row may be approved only when:

```text
standardized_col_id != NULL
AND
lob_target_id != NULL
```

### No Mapping

A `no_mapping` decision does not require a LOB target.

### Incomplete rows

Rows with incomplete mapping information must not be approved.

The UI must clearly indicate why approval is disabled.

---

## 18. Save Behavior

Use explicit Save behavior.

Do not persist every dropdown keystroke immediately.

Workflow:

```text
User edits rows
    ->
UI marks unsaved changes
    ->
User clicks Save
    ->
Backend validates batch
    ->
Begin DB transaction
    ->
Upsert mapping decisions
    ->
Commit
    ->
UI clears dirty state
```

If the save fails:

```text
rollback
    ->
retain unsaved UI state
    ->
display actionable error
```

Batch persistence is preferred over one API request per dropdown interaction.

---

## 19. Upsert Behavior

For each source header:

- create a decision if none exists
- update the existing current decision if one exists

Do not create a new historical row for every edit.

Historical audit tracking belongs to Phase 5.

---

## 20. Unsaved-Change Protection

If unsaved mapping edits exist, warn before:

- changing file
- changing sheet
- navigating away
- closing/reloading where browser behavior allows

Do not silently discard mapping edits.

Changing filters or sorting must not discard unsaved edits.

---

## 21. Main Mapping Table

Default visible columns:

```text
Raw Col
Standardized Col
LOB Target
Tier Used
Reasoning
Status
```

Optional column:

```text
Confidence
```

Confidence may be hidden by default in Phase 3 because all values are null.

The five original required product columns remain visible by default.

---

## 22. `Raw Col`

Read-only.

Source:

```text
source_headers.raw_header
```

For blank headers, the UI may display:

```text
[Blank column D]
```

but must not overwrite the underlying raw value.

---

## 23. Standardized-Column Selector

Requirements:

- searchable
- autocomplete/filter behavior
- backed by active `canonical_columns`
- includes explicit `NO_VALID_MAPPING`
- stores stable canonical ID
- supports keyboard interaction
- remains usable with the expected catalogue size

Search should cover at minimum:

- canonical name
- canonical ID

Do not use semantic search or embeddings.

---

## 24. Canonical Option Display

Where space allows, show useful metadata such as:

```text
MEMBER_DATE_OF_BIRTH
Domain: Member
Type: date
Description: Date of birth of the member
```

Do not fabricate metadata not stored in the canonical catalogue.

---

## 25. LOB Target Selector

Requirements:

- selectable/searchable
- backed by active `lob_targets`
- stores stable `lob_target_id`
- user-controlled
- cleared/disabled when `NO_VALID_MAPPING` is selected

Do not infer or recommend a LOB target in Phase 3.

---

## 26. `Tier Used`

Display:

```text
Manual
```

Read-only.

Persist:

```text
manual
```

---

## 27. `Reasoning`

Read-only.

Show concise system-generated provenance.

Do not allow arbitrary user-authored reasoning in Phase 3.

---

## 28. Status UI

The UI should clearly distinguish:

```text
Unmapped
Draft
Approved
Rejected
No Mapping
```

Do not rely only on color.

---

## 29. Per-Row Actions

Support:

```text
Approve
Reject
```

Approval must enforce eligibility rules.

Reject should update the status without destroying the selected mapping values.

For `NO_VALID_MAPPING`, the row should be represented as `No Mapping`.

---

## 30. Bulk Actions

Support at least:

```text
Approve selected
```

Bulk approval must:

- validate every selected row
- approve only eligible rows
- report ineligible rows clearly
- avoid silently approving incomplete mappings

---

## 31. Filtering

Support filtering by:

- raw header search
- mapped/unmapped
- status
- standardized column
- LOB target

Tier filtering is optional in Phase 3 because all Phase 3 decisions use `manual`.

Filters must not discard unsaved edits.

---

## 32. Sorting

Support sorting by at least:

- source column position
- raw header
- standardized column
- LOB target
- status

Default ordering:

```text
column_index ascending
```

---

## 33. Duplicate Headers

Duplicate visible source headers must remain separate mapping rows.

The UI must use:

```text
source_header_id
```

as the row identity.

Never key row state by `raw_header`.

---

## 34. Blank Headers

Blank source headers from Phase 2 must still appear.

The user may choose:

- a canonical mapping
- `NO_VALID_MAPPING`

Do not silently remove blank-header rows.

---

## 35. Mapping Details Panel

Selecting a mapping row should open a lightweight details view/panel.

Phase 3 details should include:

```text
Raw Header
Normalized Header
Source Column Position
Sample Values
Inferred Data Type
Left Neighbor
Right Neighbor
Current Standardized Column
Current LOB Target
Current Status
Tier Used
Reasoning
```

Do not show semantic candidates/model output because those do not exist yet.

---

## 36. Backend API Surface

Exact route naming may follow existing project conventions.

### Get Mapping Workspace Data

Conceptually:

```http
GET /api/files/{source_file_id}/sheets/{source_sheet_id}/mapping
```

Return:

- source headers
- Phase 2 context
- current saved decision if one exists
- canonical lookup data or references
- LOB target lookup data or references

### Save Mapping Decisions

Conceptually:

```http
PUT /api/files/{source_file_id}/sheets/{source_sheet_id}/mapping
```

Example request:

```json
{
  "decisions": [
    {
      "source_header_id": "SH001",
      "standardized_col_id": "CANON_001",
      "lob_target_id": "LOB_001",
      "status": "draft"
    },
    {
      "source_header_id": "SH002",
      "standardized_col_id": null,
      "lob_target_id": null,
      "status": "no_mapping"
    }
  ]
}
```

The backend must derive/validate system-owned fields.

---

## 37. Approval / Rejection Behavior

Approval and rejection may use the same batch update contract.

Required transitions include:

```text
draft -> approved
draft -> rejected
approved -> draft      if mapping is edited
approved -> rejected   if explicitly rejected
```

If an approved mapping is modified:

- it must not remain silently approved
- move it back to `draft`
- clear/update `reviewed_at`

---

## 38. Validation Rules

Backend validation is authoritative.

### Normal mapping

For `draft` or `approved`:

```text
standardized_col_id required
lob_target_id required
```

### No Mapping

For `no_mapping`:

```text
standardized_col_id must be NULL
lob_target_id must be NULL
```

### Canonical validity

Selected canonical column must:

- exist
- be active at selection time

### LOB validity

Selected LOB target must:

- exist
- be active at selection time

### Source header validity

`source_header_id` must:

- exist
- belong to the specified source sheet/file context

Do not trust cross-file header IDs.

---

## 39. Export

Phase 3 must support:

```text
CSV
JSON
```

Recommended exported fields:

```text
source_header_id
column_index
raw_col
normalized_header
standardized_col_id
standardized_col_name
lob_target_id
lob_target_name
tier_used
reasoning_summary
status
confidence
```

In Phase 3:

```text
confidence = null
```

For `NO_VALID_MAPPING` export:

```text
standardized_col_id = null
standardized_col_name = NO_VALID_MAPPING
lob_target_id = null
lob_target_name = null
status = no_mapping
```

---

## 40. Export API

Conceptually:

```http
GET /api/files/{source_file_id}/sheets/{source_sheet_id}/mapping/export?format=csv
```

and:

```http
GET /api/files/{source_file_id}/sheets/{source_sheet_id}/mapping/export?format=json
```

Export only persisted mapping state.

Do not export unsaved browser-only edits.

---

## 41. Mapping Workspace UI Flow

Expected Phase 3 workflow:

```text
Open Mapping Workspace
    ->
Select/reopen uploaded file
    ->
Select extracted sheet
    ->
Load source headers
    ->
Review context
    ->
Select canonical column
    ->
Select LOB target
    ->
Save
    ->
Approve / Reject / No Mapping
    ->
Export
```

---

## 42. Frontend State

Maintain clear UI states:

```text
loading
loaded
dirty
saving
save_error
saved
```

Per-row states:

```text
unmapped
draft
approved
rejected
no_mapping
```

Unsaved UI edits must remain separate from persisted state until Save succeeds.

---

## 43. SQL Server Migration

Use the existing migration mechanism from Phase 1.

Phase 3 migration must:

- add `mapping_decisions`
- add foreign key to `source_headers`
- add foreign key to `canonical_columns`
- add foreign key to `lob_targets`
- enforce one current decision per `source_header_id`
- add indexes needed for common lookups
- preserve existing Phase 1/2 data

Do not modify unrelated existing database objects.

---

## 44. Testing

### Backend — pytest

Minimum coverage:

#### Mapping validation

- valid draft
- valid approved mapping
- missing canonical column
- missing LOB target
- inactive canonical column
- inactive LOB target
- invalid source header
- cross-file/source-sheet mismatch
- valid `NO_VALID_MAPPING`
- invalid `no_mapping` with non-null canonical
- invalid `no_mapping` with non-null LOB

#### Persistence

- create decision
- update decision
- one decision per source header
- batch save
- transaction rollback on batch failure
- duplicate headers mapped independently

#### Status transitions

- draft -> approved
- draft -> rejected
- approved mapping edited -> draft
- rejected mapping edited -> draft
- no_mapping behavior
- `reviewed_at` handling

#### System-owned fields

Verify client cannot arbitrarily set:

- `tier_used`
- fake confidence
- fake reasoning summary
- fake reviewed timestamp

#### Export

- CSV output
- JSON output
- canonical display names included
- LOB display names included
- `NO_VALID_MAPPING` exported correctly
- confidence remains null

### Frontend — Vitest + React Testing Library

Minimum coverage:

- mapping table renders
- raw column read-only
- canonical selector
- canonical search
- LOB selector
- `NO_VALID_MAPPING`
- LOB disabled/cleared on no-mapping
- dirty state
- Save behavior
- save failure behavior
- unsaved-change warning
- approve eligibility
- reject
- bulk approve
- status filters
- raw-header search
- duplicate headers independent
- blank header display
- details panel
- export controls

### Playwright — Phase 3 E2E

Required real-browser workflow:

```text
Start app
    ->
Open existing synthetic Phase 2 roster
    ->
View extracted headers
    ->
Map first header
    ->
Map second header
    ->
Select NO_VALID_MAPPING for another header
    ->
Save
    ->
Approve eligible mappings
    ->
Reject one mapping
    ->
Refresh/reopen
    ->
Verify saved state persists
    ->
Export CSV
    ->
Export JSON
```

Also verify duplicate raw headers can be mapped independently.

---

## 45. Synthetic Test Data

Reuse Phase 2 synthetic roster fixtures.

Ensure at least one fixture contains:

- duplicate headers
- blank header
- several ordinary headers
- enough canonical/LOB options to exercise dropdowns

Do not use real healthcare data in automated tests.

---

## 46. Logging and Privacy

Do not log:

- full roster rows
- complete sample-value collections
- exported mapping files
- sensitive data values

Allowed logs may include:

- source file ID
- source sheet ID
- source header ID
- mapping decision ID
- status transition
- save/export outcome
- row counts
- error category

Do not log hidden reasoning or fabricate model provenance.

---

## 47. Phase 3 Acceptance Criteria

Phase 3 passes only when all criteria below are demonstrated.

### Database

- [ ] `mapping_decisions` exists.
- [ ] one current decision per `source_header_id` is enforced.
- [ ] foreign keys to source header, canonical column, and LOB target work.
- [ ] existing Phase 1 and Phase 2 data remain intact.
- [ ] no tier/memory/audit tables were added.

### Mapping Table

- [ ] `Raw Col` is visible by default.
- [ ] `Standardized Col` is visible by default.
- [ ] `LOB Target` is visible by default.
- [ ] `Tier Used` is visible by default.
- [ ] `Reasoning` is visible by default.
- [ ] status is visible.
- [ ] raw source value is read-only.
- [ ] default sort follows source column order.

### Standardized Column

- [ ] active canonical columns are searchable/selectable.
- [ ] stable canonical IDs are persisted.
- [ ] `NO_VALID_MAPPING` is selectable.
- [ ] `NO_VALID_MAPPING` is not stored as a fake canonical row.

### LOB Target

- [ ] active LOB targets are selectable.
- [ ] stable LOB target ID is persisted.
- [ ] no LOB inference occurs.
- [ ] LOB Target clears/disables for `NO_VALID_MAPPING`.

### Manual Provenance

- [ ] all manual decisions use `tier_used = manual`.
- [ ] reasoning summary is deterministic and truthful.
- [ ] confidence remains NULL.
- [ ] client cannot forge system-owned provenance fields.

### Statuses

- [ ] unmapped state works.
- [ ] draft state works.
- [ ] approved state works.
- [ ] rejected state works.
- [ ] no_mapping state works.
- [ ] edited approved mapping no longer remains silently approved.

### Save

- [ ] Save is explicit.
- [ ] mapping decisions persist after refresh/reopen.
- [ ] batch save works.
- [ ] batch failure rolls back.
- [ ] failed save preserves unsaved UI edits.
- [ ] unsaved-change warning works.

### Approval

- [ ] valid normal mapping can be approved.
- [ ] incomplete mapping cannot be approved.
- [ ] no-mapping does not require LOB target.
- [ ] rejection works.
- [ ] bulk approval validates row eligibility.

### Source Header Integrity

- [ ] duplicate raw headers remain independently mappable.
- [ ] blank headers remain visible.
- [ ] row identity uses `source_header_id`.

### Details Panel

- [ ] normalized header is visible.
- [ ] sample values are visible.
- [ ] inferred data type is visible.
- [ ] neighbor headers are visible.
- [ ] current mapping/status are visible.

### Filtering and Sorting

- [ ] raw-header search works.
- [ ] mapped/unmapped filter works.
- [ ] status filter works.
- [ ] standardized-column filter works.
- [ ] LOB-target filter works.
- [ ] sorting works.
- [ ] filters/sorting do not discard unsaved edits.

### Export

- [ ] CSV export works.
- [ ] JSON export works.
- [ ] exported values match persisted state.
- [ ] `NO_VALID_MAPPING` export contract is correct.
- [ ] unsaved browser edits are not exported.

### Tests

- [ ] backend pytest suite passes.
- [ ] frontend Vitest suite passes.
- [ ] Phase 3 Playwright workflow passes.
- [ ] duplicate-header browser test passes.

### Regression

- [ ] applicable Phase 1 tests still pass.
- [ ] applicable Phase 2 tests still pass.
- [ ] file upload still works.
- [ ] sheet selection/header extraction still works.
- [ ] Canonical Columns still works.
- [ ] startup workflow still works.

---

## 48. Required Phase Completion Report

At completion, Codex must report:

1. files/components changed
2. SQL migration added/applied
3. API endpoints added/changed
4. commands run
5. pytest results
6. Vitest results
7. Playwright results
8. browser walkthrough evidence
9. known limitations
10. explicit PASS/FAIL against every Phase 3 acceptance criterion

Do not begin Phase 4.

---

## 49. Frozen Phase 3 Decisions

The following are frozen:

1. one new main table: `mapping_decisions`
2. one current mapping decision per `source_header_id`
3. `NO_VALID_MAPPING` uses NULL canonical/LOB IDs rather than a fake canonical row
4. `NO_VALID_MAPPING` disables/clears LOB target
5. all Phase 3 decisions use `tier_used = manual`
6. Phase 3 confidence is always NULL
7. explicit Save is used instead of auto-save
8. mapping decisions are saved in batches
9. active statuses:
   - `unmapped`
   - `draft`
   - `approved`
   - `rejected`
   - `no_mapping`
10. AI-specific statuses are not used yet
11. approval does not populate reusable memory
12. audit-history events are not implemented yet
13. active canonical columns back the standardized-column selector
14. active LOB targets back the LOB selector
15. no automatic LOB inference/filtering is introduced
16. CSV and JSON export are required
17. lightweight Mapping Details panel is required
18. duplicate raw headers remain independent using `source_header_id`
19. editing an approved mapping returns it to draft/unapproved state
20. client cannot set system-owned provenance fields

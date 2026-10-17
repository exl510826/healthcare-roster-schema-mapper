# Phase 4 Specification
## Canonical Catalogue, LOB Target Management, Applicability, Import/Export, and Versioning

### Status

Implemented and verified on 2026-10-16. See `docs/phase-4-completion.md` for acceptance results and evidence.

This document is the implementation contract for Phase 4.

Codex must:

1. read `AGENTS.md` completely
2. read `specs/phase-4-spec.md` completely
3. inspect the current repository state
4. preserve all completed Phase 1, Phase 2, and Phase 3 behavior
5. refer to earlier phase specs only where needed to understand an existing contract
6. implement only Phase 4 scope
7. stop after Phase 4

Do not begin Phase 5 work while implementing this specification.

---

## 1. Objective

Turn the canonical-column catalogue and LOB-target configuration from static/seeded reference data into a managed, versioned configuration layer.

At the end of Phase 4, a user must be able to:

1. search and inspect canonical columns
2. add canonical columns
3. edit canonical-column metadata
4. deactivate canonical columns
5. manage aliases and abbreviations
6. manage LOB targets
7. configure canonical-column applicability to LOB targets
8. import catalogue/configuration data
9. export catalogue/configuration data
10. create a new immutable catalogue version whenever configuration changes
11. preserve which catalogue version was used by existing mapping decisions

Phase 4 does **not** implement:

- audit-event history
- mapping-memory tiers
- semantic retrieval
- AI/model inference
- confidence thresholds
- automated guardrail enforcement against mappings
- source-roster transformation

---

## 2. Phase Boundary

### Included in Phase 4

```text
Canonical Columns
    ->
Search / Inspect
    ->
Add / Edit / Deactivate
    ->
Manage Aliases / Abbreviations
    ->
Configure LOB Applicability
    ->
Create Catalogue Version
```

and:

```text
LOB Targets
    ->
Add / Edit / Deactivate
    ->
Create Catalogue Version
```

and:

```text
Import / Export
    ->
Validate
    ->
Apply Atomically
    ->
Create Catalogue Version
```

### Explicitly not included

Do not implement:

- Tier 0
- Tier 1
- Tier 2
- Tier 3
- approved mapping memory
- structure cache
- semantic embeddings
- semantic candidate retrieval
- SLM/Jev/TRM
- model confidence
- human-review queue automation
- audit event table
- before/after audit history
- automated canonical/LOB guardrail enforcement
- transformation engine

---

## 3. Mandatory Programming Paradigm

All Phase 4 application code must follow the functional-programming rules in `AGENTS.md`.

### Backend

Prefer:

- pure validation functions
- module-level functions
- explicit inputs/outputs
- immutable data flow
- SQL/query functions
- transformation functions
- snapshot/hash functions
- import parser functions
- callable composition

Do not introduce:

- catalogue-service classes
- repository classes
- LOB-manager classes
- version-manager classes
- import-manager classes
- factory classes
- OOP inheritance hierarchies

Example style:

```python
def normalize_alias(alias_text: str) -> str:
    ...

def validate_canonical_payload(payload: dict) -> dict:
    ...

def create_catalogue_snapshot(connection) -> dict:
    ...

def calculate_snapshot_hash(snapshot: dict) -> str:
    ...

def apply_catalogue_changes(connection, changes: dict) -> None:
    ...
```

### Frontend

Use:

- functional React components
- hooks
- reducers where useful
- pure helper functions
- immutable updates

Do not use class-based React components.

---

## 4. Existing Phase 1-3 Constraints

Preserve:

- separate `ui/` and `backend/`
- React + TypeScript + Vite
- FastAPI
- `uv`
- SQL Server
- `pyodbc`
- Windows Authentication
- existing migration approach
- existing startup workflow
- existing `canonical_columns`
- existing `lob_targets`
- existing `source_files`
- existing `source_sheets`
- existing `source_headers`
- existing `mapping_decisions`
- Phase 3 manual mapping behavior
- `NO_VALID_MAPPING`
- Phase 3 export behavior
- all prior tests that remain applicable

Do not redesign earlier-phase behavior unless Phase 4 explicitly requires it.

---

## 5. Phase 4 Database Scope

Add:

```text
canonical_aliases
canonical_lob_applicability
catalogue_versions
```

Modify:

```text
canonical_columns
mapping_decisions
```

Potentially extend `lob_targets` only where required by the fields already planned.

Do not add:

```text
audit_events
approved_mapping_memory
semantic_candidates
structure_cache
```

---

## 6. Extend `canonical_columns`

Phase 1 used a minimal catalogue schema.

Phase 4 expands it into a richer managed ontology.

Target Phase 4 fields:

```text
canonical_id
canonical_name
description
business_definition
domain
data_type
negative_keywords_json
example_values_json
active
created_at
updated_at
```

### `canonical_id`

Requirements:

- primary/stable identifier
- immutable after creation
- used by mapping decisions
- never changed through edit UI

### `canonical_name`

Human-readable canonical field name.

Example:

```text
MEMBER_DATE_OF_BIRTH
```

### `description`

Short practical description.

### `business_definition`

More complete business/domain definition.

### `domain`

Examples:

```text
Member
Provider
Address
Coverage
Identifier
```

The project should not hardcode a closed domain list unless explicitly configured.

### `data_type`

Continue using the canonical data-type vocabulary established by the project.

### `negative_keywords_json`

Optional JSON array.

Example:

```json
[
  "termination",
  "effective"
]
```

Used later by retrieval/decision logic.

Phase 4 only manages the metadata.

### `example_values_json`

Optional JSON array of synthetic/non-sensitive representative examples.

Do not use real sensitive roster values as catalogue examples.

### `active`

Use soft deactivation.

Do not hard-delete canonical columns from the UI.

---

## 7. `canonical_aliases`

Purpose:

Persist searchable aliases and abbreviations independently from the main canonical row.

Schema:

```text
alias_id
canonical_id
alias_text
normalized_alias
alias_type
active
created_at
updated_at
```

### Relationships

```text
canonical_columns
    1
    |
    +---- N canonical_aliases
```

### `alias_type`

Allowed values:

```text
alias
abbreviation
```

### Example

For:

```text
MEMBER_DATE_OF_BIRTH
```

possible rows:

```text
date of birth      alias
birth date         alias
DOB                abbreviation
mbr_dob            abbreviation
```

### `normalized_alias`

Use the deterministic non-semantic header normalization logic already established.

Example:

```text
mbr_dob
    ->
mbr dob
```

Do not expand abbreviations semantically during normalization.

### Uniqueness

Prevent accidental duplicate active alias rows for the same canonical column and normalized value.

A reasonable rule is:

```text
UNIQUE(canonical_id, normalized_alias, alias_type)
```

or an equivalent constraint compatible with the existing migration/database approach.

---

## 8. `lob_targets`

Phase 4 turns LOB targets into managed configuration.

Target fields:

```text
lob_target_id
lob_target_name
lob
entity
state
active
created_at
updated_at
```

### `lob_target_id`

Requirements:

- stable
- immutable after creation
- used as foreign key by mapping decisions/applicability

### Deletion behavior

Do not hard-delete LOB targets through the UI.

Use:

```text
active = false
```

because historical mapping decisions may reference them.

---

## 9. `canonical_lob_applicability`

Purpose:

Represent which LOB targets a canonical column is explicitly configured to apply to.

Schema:

```text
canonical_id
lob_target_id
active
created_at
updated_at
```

### Relationships

```text
canonical_columns
      N
      |
      +---- N canonical_lob_applicability N ---- N
                                              |
                                              v
                                         lob_targets
```

Use foreign keys to both parent tables.

### Uniqueness

Enforce:

```text
UNIQUE(canonical_id, lob_target_id)
```

or equivalent.

---

## 10. Applicability Semantics

This is frozen:

### No applicability rows

```text
no restriction configured
```

This does **not** mean:

```text
valid for no LOB targets
```

Interpretation:

```text
0 applicability rows
    ->
unrestricted / unspecified
```

### One or more applicability rows

```text
canonical column is restricted to the listed active LOB targets
```

Phase 4 stores this configuration.

Phase 4 does **not** yet automatically block Phase 3 mappings based on these rules unless a later phase explicitly introduces guardrail enforcement.

---

## 11. Catalogue Versioning

Add:

```text
catalogue_versions
```

Purpose:

Create an immutable snapshot of the complete catalogue/configuration state each time managed configuration changes.

Schema:

```text
catalogue_version_id
version_number
snapshot_json
snapshot_hash
change_summary
created_at
```

### `version_number`

Monotonically increasing integer.

Example:

```text
1
2
3
4
```

### `snapshot_json`

Immutable serialized representation of the configuration state for that version.

The snapshot should include at minimum:

- canonical columns
- aliases
- abbreviations
- LOB targets
- canonical-to-LOB applicability
- active/inactive state
- relevant catalogue metadata

### `snapshot_hash`

SHA-256 of a canonical/deterministically serialized snapshot.

Purpose:

- integrity
- deterministic comparison
- detect accidental duplicate/no-op snapshots if needed

The hash is not a security authentication mechanism.

### `change_summary`

Short system/user-provided description of the change where available.

Examples:

```text
Added MEMBER_EFFECTIVE_DATE
Updated aliases for MEMBER_DATE_OF_BIRTH
Deactivated legacy canonical CANON_042
Catalogue import
```

Do not treat this field as the Phase 5 audit system.

---

## 12. What Creates a New Catalogue Version

A new catalogue version must be created after any successful committed change to:

- canonical column creation
- canonical column edit
- canonical column activation/deactivation
- alias addition/edit/deactivation
- abbreviation addition/edit/deactivation
- LOB target creation
- LOB target edit
- LOB target activation/deactivation
- canonical-to-LOB applicability changes
- successful catalogue import

Read/search/view operations create no version.

No-op edits should not create a new version if no persisted configuration value actually changes.

---

## 13. Version Creation Must Be Atomic

Example:

```text
update canonical
    ->
update aliases
    ->
update applicability
    ->
build snapshot
    ->
calculate SHA-256
    ->
insert catalogue version
    ->
commit
```

All operations must occur in one transaction.

If snapshot/version creation fails:

```text
rollback entire configuration change
```

Do not allow a persisted configuration change without a corresponding catalogue version.

---

## 14. Baseline Version for Existing Data

At Phase 4 migration/initialization:

1. inspect the existing current catalogue/configuration
2. create an initial immutable baseline version
3. assign existing Phase 3 mapping decisions to that baseline

Example:

```text
catalogue_version_id = 1
version_number = 1
```

Do not modify the semantic content of existing Phase 3 mappings during this backfill.

---

## 15. Add `catalogue_version_id` to `mapping_decisions`

Modify:

```text
mapping_decisions
```

Add:

```text
catalogue_version_id
```

Foreign key:

```text
mapping_decisions.catalogue_version_id
    ->
catalogue_versions.catalogue_version_id
```

### Save behavior

When a mapping decision is created or materially edited:

```text
catalogue_version_id = current active/latest catalogue version
```

### Historical behavior

If the catalogue later changes from version 5 to version 6:

existing mappings created under version 5 remain:

```text
catalogue_version_id = 5
```

Do not automatically update them.

If that mapping itself is later edited and saved, it may then receive the current catalogue version.

---

## 16. Canonical Columns UI

Transform the Phase 1 read-only screen into a management interface.

Main table should display at least:

```text
Canonical ID
Canonical Name
Domain
Data Type
Aliases
Active
```

### Search

Search by:

- canonical ID
- canonical name
- alias
- abbreviation
- description
- domain

This is lexical/database search.

Do not use embeddings.

### Filters

Support:

- domain
- data type
- active/inactive
- LOB applicability

### Sorting

Support reasonable sorting by:

- canonical ID
- canonical name
- domain
- data type
- active state

---

## 17. Canonical Detail / Edit View

Selecting a canonical column should expose:

```text
Canonical ID
Canonical Name
Description
Business Definition
Domain
Data Type
Aliases
Abbreviations
Negative Keywords
Example Values
Valid LOB Targets
Active / Inactive
```

### Editable

Allow editing:

- canonical name
- description
- business definition
- domain
- data type
- aliases
- abbreviations
- negative keywords
- example values
- LOB applicability
- active state

### Immutable

Do not allow editing:

```text
canonical_id
```

---

## 18. Add Canonical Column

UI action:

```text
Add Canonical Column
```

Required minimum input:

```text
canonical_id
canonical_name
domain
data_type
```

Other fields may be optional based on validation rules.

Successful creation should:

1. validate input
2. insert canonical row
3. insert aliases/abbreviations
4. insert applicability rows
5. create a new catalogue version
6. commit atomically

If validation fails:

- do not write partial data
- show actionable field-level errors

---

## 19. Edit Canonical Column

An edit operation may update:

- canonical metadata
- aliases
- abbreviations
- applicability
- active state

The operation must be atomic and create exactly one new catalogue version for one committed logical edit.

Do not create multiple catalogue versions for sub-steps of the same user save action.

---

## 20. Deactivation

Do not hard delete managed configuration from the UI.

For canonical columns:

```text
active = false
```

For LOB targets:

```text
active = false
```

For aliases:

```text
active = false
```

Existing historical mappings must remain readable.

Inactive canonical columns/LOB targets should not be offered for new manual mappings by default.

---

## 21. Existing Mapping Integrity

If a canonical column or LOB target is deactivated:

- existing mapping decisions remain intact
- the historical display name/ID must still be retrievable
- existing mapping export must continue to work
- no automatic remapping occurs
- new mapping selectors exclude inactive values by default

---

## 22. LOB Target Management UI

Expose a managed LOB-target view/tab.

Display at least:

```text
LOB Target ID
LOB Target Name
LOB
Entity
State
Active
```

Support:

- search
- add
- edit
- deactivate/reactivate

Do not hard delete.

`lob_target_id` is immutable after creation.

---

## 23. Applicability Editing

Within canonical detail/edit:

show active LOB targets with selectable applicability.

Example:

```text
Valid LOB Targets

[x] MEDICAID_MEMBER
[x] MEDICARE_MEMBER
[ ] PROVIDER
```

Saving applicability changes:

- updates `canonical_lob_applicability`
- creates one new catalogue version
- occurs in the same transaction as the canonical edit if performed together

---

## 24. Catalogue Import

Phase 4 must support:

```text
CSV
JSON
```

### Import mode

Frozen mode:

```text
merge / upsert
```

Semantics:

```text
existing canonical_id -> update
new canonical_id      -> insert
missing canonical_id  -> leave unchanged
```

The import must **not** interpret absence from the file as deletion/deactivation.

Deactivation must be explicit through:

```text
active = false
```

### Atomicity

Workflow:

```text
Upload import
    ->
Parse
    ->
Validate entire payload
    ->
Any errors?
    YES -> no DB changes
    NO
    ->
Begin transaction
    ->
Apply all changes
    ->
Create one catalogue version
    ->
Commit
```

Do not silently skip invalid rows.

---

## 25. Import Validation

Validate at minimum:

- required canonical IDs
- duplicate IDs within import
- duplicate/conflicting aliases
- valid data types
- valid boolean/active values
- valid referenced LOB target IDs
- valid alias types
- malformed JSON/list fields
- invalid applicability references
- immutable-ID constraints where applicable

Return row-level/field-level errors.

Example:

```text
Row 14: duplicate canonical_id CANON_004
Row 27: unknown lob_target_id LOB_999
Row 42: unsupported data_type "foobar"
```

Do not return only:

```text
Import failed
```

---

## 26. Canonical CSV Import Format

Use explicit columns:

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
example_values
valid_lob_target_ids
active
```

### CSV list delimiter

Use:

```text
|
```

Example:

```text
DOB|date of birth|birth date
```

For JSON import, use true arrays instead of delimiter-encoded strings.

---

## 27. LOB Target Import

Phase 4 may support LOB-target import through the same import workflow or a dedicated endpoint/file type.

Required fields:

```text
lob_target_id
lob_target_name
lob
entity
state
active
```

`lob_target_id` is immutable for existing targets.

---

## 28. Catalogue Export

Support:

```text
CSV
JSON
```

Export current managed catalogue/configuration.

Canonical export must include:

- active and inactive canonical rows unless user explicitly filters
- aliases
- abbreviations
- negative keywords
- example values
- applicability
- stable IDs

JSON export should also include:

```text
catalogue_version_id
version_number
snapshot_hash
exported_at
```

where useful.

Do not treat an export as a new catalogue version.

---

## 29. LOB Target Export

Support:

```text
CSV
JSON
```

Include:

```text
lob_target_id
lob_target_name
lob
entity
state
active
```

---

## 30. Search Is Not Semantic Retrieval

Phase 4 search is:

```text
lexical / SQL-backed search
```

over:

- canonical ID
- canonical name
- aliases
- abbreviations
- description
- domain

Do not implement:

- embeddings
- vector search
- cosine similarity
- semantic reranking

Those belong to Phase 7.

---

## 31. Backend API Surface

Exact route naming may follow the existing API style.

### Canonical Columns

Conceptually:

```http
GET    /api/canonical-columns
GET    /api/canonical-columns/{canonical_id}
POST   /api/canonical-columns
PUT    /api/canonical-columns/{canonical_id}
POST   /api/canonical-columns/{canonical_id}/deactivate
POST   /api/canonical-columns/{canonical_id}/activate
```

### LOB Targets

```http
GET    /api/lob-targets
GET    /api/lob-targets/{lob_target_id}
POST   /api/lob-targets
PUT    /api/lob-targets/{lob_target_id}
POST   /api/lob-targets/{lob_target_id}/deactivate
POST   /api/lob-targets/{lob_target_id}/activate
```

### Versions

```http
GET /api/catalogue/version
GET /api/catalogue/versions
GET /api/catalogue/versions/{catalogue_version_id}
```

### Import / Export

```http
POST /api/catalogue/import
GET  /api/catalogue/export?format=csv
GET  /api/catalogue/export?format=json
```

LOB-target import/export may share or extend this API consistently.

---

## 32. System-Owned Fields

The backend, not the client, owns:

- created_at
- updated_at
- catalogue_version_id
- version_number
- snapshot_json
- snapshot_hash

The client must not be allowed to forge these values.

---

## 33. Snapshot Construction

Snapshot generation must be deterministic.

Before hashing:

- sort canonical rows by stable ID
- sort alias rows deterministically
- sort LOB targets by stable ID
- sort applicability records deterministically
- serialize with stable field ordering
- use stable JSON encoding

Then calculate:

```text
SHA-256(canonical serialized snapshot)
```

Equivalent catalogue states should produce the same snapshot hash.

---

## 34. No-Op Updates

If a submitted edit produces no actual persisted configuration difference:

- do not create a new catalogue version
- return current state/version

This prevents meaningless version inflation.

---

## 35. Version History UI

Phase 4 should expose a simple read-only version history view.

Display:

```text
Version
Created At
Change Summary
Snapshot Hash
```

A details view may show summary metadata.

Do not build Phase 5-style before/after entity audit timelines.

---

## 36. Mapping Workspace Integration

Phase 3 mapping selectors must continue to work.

After Phase 4:

### Canonical selector

Show only active canonical columns by default.

### LOB selector

Show only active LOB targets by default.

### Existing historical decisions

Continue displaying inactive referenced values where already saved.

### Catalogue version

New/edited mapping decisions must record the current catalogue version.

Do not automatically modify previously saved decisions solely because catalogue configuration changed.

---

## 37. SQL Server Migration

Use the existing migration mechanism.

Phase 4 migration must:

- extend `canonical_columns`
- add `canonical_aliases`
- add `canonical_lob_applicability`
- add `catalogue_versions`
- add `catalogue_version_id` to `mapping_decisions`
- add foreign keys
- add deliberate indexes
- add uniqueness constraints
- create the baseline catalogue version
- backfill existing mapping decisions to that baseline version
- preserve existing data

Do not drop/recreate the `agent_parser` database.

---

## 38. Testing

### Backend — pytest

Minimum coverage:

#### Canonical validation

- valid canonical create
- required-field failure
- immutable `canonical_id`
- edit metadata
- deactivate/reactivate
- inactive canonical remains historically readable

#### Aliases

- alias create
- abbreviation create
- normalization
- duplicate alias prevention
- deactivate/reactivate alias
- lexical lookup through alias

#### LOB targets

- create
- edit
- immutable ID
- deactivate/reactivate
- historical reference behavior

#### Applicability

- add applicability
- remove applicability
- duplicate pair prevention
- no applicability = unrestricted semantic
- invalid LOB reference rejected

#### Versioning

- initial baseline created
- canonical create increments version
- edit increments version
- alias change increments version
- LOB change increments version
- applicability change increments version
- no-op edit does not increment version
- snapshot deterministic
- snapshot hash deterministic
- failed transaction creates no version
- version record immutable

#### Mapping integration

- existing decisions backfilled
- existing decision version remains unchanged after later catalogue change
- edited mapping receives current catalogue version

#### Import

- valid CSV import
- valid JSON import
- merge/upsert behavior
- duplicate input failure
- invalid row produces no DB changes
- unknown LOB target failure
- one successful import = one catalogue version

#### Export

- CSV
- JSON
- inactive entries preserved by default
- aliases included
- applicability included
- version metadata included where required

### Frontend — Vitest + React Testing Library

Minimum coverage:

- catalogue table
- search by ID
- search by name
- search by alias
- filters
- add canonical form
- edit canonical form
- immutable ID UI
- aliases/abbreviations editing
- negative keywords/examples editing
- LOB applicability selection
- deactivate/reactivate
- LOB target management
- version history
- import validation errors
- import success
- export controls

### Playwright — Phase 4 E2E

Required real-browser workflow:

```text
Start app
    ->
Open Canonical Columns
    ->
Search existing canonical
    ->
Create canonical column
    ->
Add alias
    ->
Configure LOB applicability
    ->
Save
    ->
Verify catalogue version increments
    ->
Edit canonical
    ->
Verify version increments again
    ->
Deactivate canonical
    ->
Verify removed from new Phase 3 mapping dropdown
    ->
Verify existing historical mapping still displays
```

Also test:

```text
Import valid catalogue file
    ->
Verify changes
    ->
Verify one new catalogue version
    ->
Export JSON/CSV
```

---

## 39. Synthetic Test Data

Use synthetic catalogue data only.

Test fixtures should cover:

- active canonical
- inactive canonical
- aliases
- abbreviations
- multiple domains
- multiple data types
- LOB targets
- unrestricted canonical
- restricted canonical
- invalid imports
- duplicate aliases
- conflicting import rows

Do not use real sensitive healthcare data.

---

## 40. Logging

Allowed logs may include:

- canonical ID
- LOB target ID
- catalogue version number
- version ID
- import row count
- import outcome
- export outcome
- error category

Do not log:

- secrets
- full sensitive roster samples
- unnecessary complete snapshots in normal logs

---

## 41. Phase 4 Acceptance Criteria

Phase 4 passes only when all criteria below are demonstrated.

### Database

- [ ] `canonical_aliases` exists.
- [ ] `canonical_lob_applicability` exists.
- [ ] `catalogue_versions` exists.
- [ ] `mapping_decisions.catalogue_version_id` exists.
- [ ] all relevant foreign keys work.
- [ ] uniqueness constraints work.
- [ ] existing Phase 1-3 data is preserved.
- [ ] no audit/memory/semantic tables were introduced.

### Canonical Management

- [ ] canonical columns can be searched.
- [ ] canonical can be created.
- [ ] canonical can be edited.
- [ ] canonical can be deactivated/reactivated.
- [ ] `canonical_id` cannot be changed.
- [ ] inactive canonical remains historically readable.

### Alias Management

- [ ] aliases can be added/edited/deactivated.
- [ ] abbreviations can be added/edited/deactivated.
- [ ] normalized alias is deterministic.
- [ ] duplicate alias constraints work.
- [ ] search by alias finds the canonical column.

### LOB Target Management

- [ ] LOB targets can be created.
- [ ] LOB targets can be edited.
- [ ] LOB targets can be deactivated/reactivated.
- [ ] `lob_target_id` cannot be changed.
- [ ] historical mappings remain readable.

### Applicability

- [ ] canonical-to-LOB applicability can be configured.
- [ ] duplicate applicability rows are prevented.
- [ ] no applicability means unrestricted/unspecified.
- [ ] applicability changes create a new catalogue version.

### Versioning

- [ ] initial baseline version is created.
- [ ] every real managed configuration change creates one new version.
- [ ] no-op updates create no version.
- [ ] snapshot JSON is immutable.
- [ ] snapshot hash is deterministic.
- [ ] failed changes create no version.
- [ ] mapping decisions record catalogue version.
- [ ] existing mappings do not automatically move to newer versions.

### Import

- [ ] CSV import works.
- [ ] JSON import works.
- [ ] import mode is merge/upsert.
- [ ] invalid import applies no partial changes.
- [ ] row-level errors are returned.
- [ ] one successful import creates one catalogue version.
- [ ] missing rows in import do not deactivate existing records.

### Export

- [ ] canonical CSV export works.
- [ ] canonical JSON export works.
- [ ] LOB target export works.
- [ ] aliases are included.
- [ ] applicability is included.
- [ ] inactive entries are preserved by default.
- [ ] version metadata is available where required.

### Mapping Integration

- [ ] active canonical values appear in new mapping dropdowns.
- [ ] inactive canonical values are hidden for new selections.
- [ ] active LOB targets appear for new selections.
- [ ] inactive LOB targets are hidden for new selections.
- [ ] existing decisions referencing inactive values still display correctly.
- [ ] edited/new mapping decisions receive current catalogue version.

### Tests

- [ ] backend pytest suite passes.
- [ ] frontend Vitest suite passes.
- [ ] Phase 4 Playwright workflow passes.
- [ ] import/export browser tests pass.

### Regression

- [ ] applicable Phase 1 tests still pass.
- [ ] applicable Phase 2 tests still pass.
- [ ] applicable Phase 3 tests still pass.
- [ ] file upload still works.
- [ ] extraction still works.
- [ ] manual mapping still works.
- [ ] mapping export still works.
- [ ] startup workflow still works.

---

## 42. Required Phase Completion Report

At completion, Codex must report:

1. files/components changed
2. SQL migration added/applied
3. new/modified database tables and fields
4. API endpoints added/changed
5. import/export schemas implemented
6. commands run
7. pytest results
8. Vitest results
9. Playwright results
10. browser walkthrough evidence
11. known limitations
12. explicit PASS/FAIL against every Phase 4 acceptance criterion

Do not begin Phase 5.

---

## 43. Frozen Phase 4 Decisions

The following are frozen:

1. add `canonical_aliases`
2. add `canonical_lob_applicability`
3. add `catalogue_versions`
4. add `catalogue_version_id` to `mapping_decisions`
5. `canonical_id` is immutable
6. `lob_target_id` is immutable
7. managed configuration uses soft deactivation, not hard delete
8. alias types are:
   - `alias`
   - `abbreviation`
9. negative keywords remain JSON arrays
10. example values remain JSON arrays
11. successful managed configuration changes create a new catalogue version
12. each catalogue version contains immutable snapshot JSON
13. each catalogue version contains deterministic SHA-256 snapshot hash
14. Phase 4 creates a baseline version for existing catalogue state
15. existing Phase 3 mappings are backfilled to that baseline version
16. old mapping decisions do not automatically advance when catalogue version changes
17. mapping decisions edited later use the then-current catalogue version
18. import mode is merge/upsert only
19. import validation is all-or-nothing
20. one successful import creates one catalogue version
21. CSV and JSON import/export are required
22. CSV multi-value delimiter is `|`
23. no applicability rows means no restriction configured
24. Phase 4 search is lexical/SQL-based only
25. no embeddings or semantic retrieval are introduced
26. `audit_events` is not created in Phase 4
27. mapping-memory tables are not created in Phase 4
28. catalogue versioning and Phase 5 audit history are separate concerns

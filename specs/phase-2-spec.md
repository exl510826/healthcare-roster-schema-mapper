# Phase 2 Specification
## File Upload, Sheet Selection, Header Detection, Extraction, and Context Capture

### Status

Implemented under the user's request to proceed with this specification. The proposed
decisions A–G are the defaults used in this implementation. See
`docs/phase-2-completion.md` for verification and operational limits.

This document is the implementation contract for Phase 2.

Codex must read `AGENTS.md` first, inspect the current repository state, and preserve all completed Phase 1 behavior.

Do not begin Phase 3 work while implementing this specification.

---

## 1. Objective

Implement the roster-ingestion and structural extraction layer.

At the end of Phase 2, a user must be able to:

1. upload a supported roster file
2. inspect available workbook sheets where applicable
3. preview rows near the likely header row
4. accept or override the selected header row
5. extract the raw headers exactly as present in the selected row
6. store a normalized form of each header
7. capture limited structural context for each header
8. persist the uploaded-file structure in SQL Server
9. re-extract cleanly when the sheet/header-row choice changes

Phase 2 does **not** perform canonical mapping.

---

## 2. Phase Boundary

### Included in Phase 2

```text
Upload roster
    ->
Validate file
    ->
Inspect workbook / CSV structure
    ->
Select sheet
    ->
Preview rows
    ->
Suggest header row
    ->
User confirms/overrides header row
    ->
Extract headers
    ->
Normalize headers
    ->
Capture limited context
    ->
Persist file/sheet/header structure
```

### Explicitly not included

Do not implement:

- Tier 0 exact-structure cache
- Tier 1 roster-specific mapping
- Tier 2 similar-roster/header-overlap mapping
- Tier 3 global mapping knowledge base
- canonical mapping decisions
- semantic retrieval
- embeddings
- candidate generation
- SLM/Jev/TRM/model inference
- confidence-based mapping
- mapping approval/rejection
- mapping memory
- mapping history/audit
- final roster transformation

The mapping tiers remain a later-phase concern.

---

## 3. Mandatory Programming Paradigm

All Phase 2 application code must follow the functional-programming rules in `AGENTS.md`.

### Backend

Prefer:

- pure transformation functions
- module-level functions
- explicit function arguments
- immutable data flow
- functions for parsing
- functions for normalization
- functions for type inference
- functions for persistence
- functions for file validation
- functions for header-row scoring
- composition through callables/functions

Do not introduce:

- parser classes
- file-manager classes
- database-service classes
- repository classes
- extraction-service classes
- header-detector classes
- factory classes
- OOP inheritance hierarchies

Third-party libraries may internally use classes. The restriction applies to application code written for this project.

### Frontend

Use:

- functional React components
- hooks
- pure helper functions
- reducers where useful
- immutable state updates

Do not use class-based React components.

---

## 4. Existing Phase 1 Constraints

Preserve:

- top-level `ui/` and `backend/` separation
- FastAPI backend
- React + TypeScript + Vite frontend
- SQL Server
- `uv`
- `pyodbc`
- Windows Authentication
- existing migration approach chosen during Phase 1
- existing startup workflow
- existing frontend/backend test foundations
- existing synthetic canonical and LOB data

Database configuration remains:

```text
Server: ASHWATHAMA\SQLEXPRESS
Database: agent_parser
Authentication: Windows Authentication
ODBC Driver: ODBC Driver 17 for SQL Server
```

Do not recreate or drop the database.

---

## 5. Supported File Types

### Required

- `.xlsx`
- `.csv`

### Not required in Phase 2

- `.xls`

Do not claim `.xls` support unless a reliable implementation is explicitly added and tested.

### General rule

Validate the file by both:

- extension
- actual content/signature where practical

Do not trust filename extension alone.

---

## 6. File Handling Strategy

### Proposed Phase 2 behavior

Uploaded files should be stored locally in an application-owned development storage directory so that:

- a selected file can be reopened within the active local workflow
- multiple sheet/header operations do not require re-uploading the file immediately
- parsing can be repeated safely

Recommended conceptual structure:

```text
data/
    uploads/
```

or another project-controlled local storage path configured through environment/settings.

### Required safeguards

- sanitize filenames
- never trust the original filename as a filesystem path
- generate an internal stored filename
- prevent path traversal
- do not execute macros
- do not evaluate spreadsheet formulas
- do not send uploaded files to any external service
- do not store files outside the configured application storage area

### Metadata

Persist:

- original filename
- internal stored filename
- file type
- byte size
- SHA-256 hash
- timestamps
- processing status

The SHA-256 hash is file-identity metadata only.

It is **not** Tier 0 mapping memory.

---

## 7. Phase 2 Database Tables

Create exactly these new application tables for Phase 2:

```text
source_files
source_sheets
source_headers
```

Existing Phase 1 tables remain unchanged unless a migration is explicitly required.

Do not add mapping-memory tables in Phase 2.

---

## 8. `source_files`

Purpose:

Represent one uploaded roster file.

### Proposed schema

```text
source_file_id
original_filename
stored_filename
file_hash
file_type
file_size_bytes
status
created_at
updated_at
```

### Suggested semantics

#### `source_file_id`

- stable application-generated identifier
- primary key
- independent of filename

#### `original_filename`

- exact uploaded filename for display
- not trusted as filesystem path

#### `stored_filename`

- safe internal filename/path token generated by the application

#### `file_hash`

- SHA-256 of uploaded file bytes
- used for file identity/deduplication metadata
- does not trigger mapping reuse in Phase 2

#### `file_type`

Allowed Phase 2 values:

```text
xlsx
csv
```

#### `file_size_bytes`

Original upload size in bytes.

#### `status`

Suggested Phase 2 values:

```text
uploaded
parsed
error
```

Do not introduce unnecessary workflow states.

---

## 9. `source_sheets`

Purpose:

Represent a worksheet within an uploaded Excel file.

For CSV, represent the file as a single logical sheet so the downstream extraction flow remains consistent.

### Proposed schema

```text
source_sheet_id
source_file_id
sheet_name
sheet_index
selected_header_row
header_detection_status
created_at
updated_at
```

### Relationships

```text
source_files
    1
    |
    +---- N source_sheets
```

### CSV behavior

For CSV, use one logical sheet.

Recommended display name:

```text
CSV
```

or another single stable project convention.

Do not invent multiple logical sheets for CSV files.

### `selected_header_row`

Store the row selected by the user after detection/override.

The persistence convention must be explicit.

Recommended internal convention:

```text
0-based row index
```

The UI may display human-friendly row numbers starting from 1.

---

## 10. `source_headers`

Purpose:

Represent one physical column extracted from the selected header row.

One physical source column must always have its own record, even when multiple visible headers have the same text.

### Proposed schema

```text
source_header_id
source_sheet_id
column_index
column_letter
raw_header
normalized_header
inferred_data_type
sample_values_json
neighbor_headers_json
created_at
updated_at
```

### Relationships

```text
source_sheets
    1
    |
    +---- N source_headers
```

### `source_header_id`

- stable internal primary key
- must distinguish duplicate visible headers

Example:

```text
Address | Address
```

must create two different `source_header_id` values.

### `column_index`

Use:

```text
0-based internal index
```

Example:

```text
A -> 0
B -> 1
C -> 2
```

### `column_letter`

For Excel:

```text
A
B
...
Z
AA
AB
...
```

For CSV, generate the same positional label for consistency.

### `raw_header`

Preserve the extracted source value as faithfully as practical.

Do not replace `raw_header` with the normalized form.

Duplicate headers must remain duplicated.

Blank headers must not be silently removed.

### `normalized_header`

Store the deterministic normalized representation defined in this spec.

### `inferred_data_type`

Store the deterministic primitive type inferred from sample values.

### `sample_values_json`

Store only the limited sample values permitted by this spec.

### `neighbor_headers_json`

Store neighboring header context in a structured form.

Recommended format:

```json
{
  "left": "First Name",
  "right": "Gender"
}
```

At the first/last column, the missing side should be `null`.

Do not attempt semantic interpretation of neighbor meaning in Phase 2.

---

## 11. Header Normalization

Normalization is introduced in Phase 2 because later memory/retrieval components depend on a deterministic normalized header.

Normalization must be:

- deterministic
- side-effect free
- independently unit tested
- non-semantic

### Required rules

Apply in this order:

1. convert input to string representation where necessary
2. trim leading/trailing whitespace
3. lowercase
4. replace common separators with spaces:
   - `_`
   - `-`
   - `/`
   - `\`
5. remove or normalize non-semantic punctuation
6. collapse repeated whitespace
7. trim again

Example:

```text
" Member-DOB "
    ->
"member dob"
```

Example:

```text
"MBR_DOB"
    ->
"mbr dob"
```

### Do not perform semantic expansion

Do **not** convert:

```text
mbr -> member
dob -> date of birth
eff -> effective
```

Semantic abbreviation expansion belongs to later retrieval/mapping logic.

### Blank headers

A blank source header remains blank in `raw_header`.

Its normalized form may be empty.

Do not silently fabricate a header name.

The system may use an internal display label such as:

```text
[Blank column 4]
```

but that label must not overwrite the source value.

---

## 12. Header-Row Detection

The system should suggest a likely header row, but the user must always be able to override it.

Never silently lock in a guessed row.

### Detection scope

Inspect only a bounded number of early rows.

Recommended default:

```text
first 25 rows
```

This limit should be configurable.

### Detection signals

Score candidate rows using simple deterministic heuristics such as:

- non-empty cell ratio
- uniqueness ratio
- proportion of text-like values
- duplicate-cell penalty
- proportion of cells that look like headers rather than data values
- structural difference from the following row(s)

Do not use an LLM/model for header-row detection in Phase 2.

### Output

Return:

```text
suggested_header_row
candidate_scores
detection_status
```

Suggested `detection_status` values:

```text
confident
ambiguous
no_candidate
```

The UI must show enough preview context for the user to confirm or change the row.

---

## 13. Row Preview

Before extraction, the user must be able to inspect rows near the proposed header.

### Recommended preview

Show:

- up to 3 rows before
- proposed row
- up to 5 rows after

Bound the number of displayed columns where necessary for usability.

The preview must not require loading the full workbook into the browser.

Backend parsing should provide the preview.

---

## 14. Header Extraction

Extraction occurs after:

```text
file selected
    ->
sheet selected
    ->
header row selected/confirmed
```

The extraction result must preserve:

- source column order
- duplicate header values
- blank header positions
- physical column positions

Do not automatically deduplicate/rename raw headers.

Example:

```text
Name | Address | Address | [blank] | DOB
```

must remain five source-header records.

---

## 15. Sample Values

Sample values provide context for later phases.

Phase 2 must keep sampling limited and privacy-aware.

### Proposed defaults

Per source column:

```text
maximum non-empty samples: 5
maximum characters per sample: 100
```

Skip empty/null cells while sampling.

Prefer the first 5 non-empty values below the selected header row for deterministic behavior.

### Storage

Persist in:

```text
sample_values_json
```

### Privacy

Do not:

- sample entire columns
- log sample values in normal application logs
- send sample values externally
- expose more samples than needed
- store arbitrary full rows

Potential direct identifiers may appear in development data, so treat all sample values as sensitive.

Synthetic files should be used for tests.

---

## 16. Primitive Data-Type Inference

Infer a basic structural type from sampled values.

Allowed Phase 2 result values:

```text
string
integer
decimal
date
datetime
boolean
unknown
```

### Requirements

- deterministic
- rule-based
- no model calls
- independently testable
- use conservative inference
- mixed/inconsistent columns should fall back to `string` or `unknown` according to explicit rules

Do not infer business-specific semantic types such as:

```text
NPI
ZIP
phone
member_id
provider_id
```

Those belong to later guardrail/context logic.

---

## 17. Neighboring Header Context

Use immediate neighbors only in Phase 2.

Persist:

```json
{
  "left": "<raw header or null>",
  "right": "<raw header or null>"
}
```

Use raw neighboring header values, not semantic expansions.

Examples:

```text
First Name | DOB | Gender
```

For `DOB`:

```json
{
  "left": "First Name",
  "right": "Gender"
}
```

For first column:

```json
{
  "left": null,
  "right": "..."
}
```

This representation can evolve in later phases if wider context proves useful.

---

## 18. Re-Extraction Behavior

If the user changes:

- selected sheet
- selected header row

the system must re-extract the source-header set cleanly.

### Phase 2 rule

Do not keep historical extraction versions yet.

For the active sheet/header selection:

1. start a database transaction
2. remove the previous `source_headers` records for that logical extraction
3. update the sheet's selected header row
4. insert the newly extracted headers
5. commit only after successful extraction

If extraction fails:

- preserve the prior valid extraction
- rollback the transaction
- show a clear error

Do not leave stale/duplicate header rows behind.

Detailed extraction-history/audit behavior belongs to a later phase.

---

## 19. Parsing Strategy

### Excel

Use a backend library appropriate for `.xlsx`.

Recommended stack:

- `openpyxl`
- optionally Polars for tabular operations where useful

Do not execute formulas/macros.

Use workbook reading modes appropriate for bounded preview/extraction operations.

### CSV

Prefer Polars for CSV parsing.

Character encoding issues must produce a clear actionable error.

Do not silently corrupt undecodable data.

---

## 20. Backend Functional Modules

Exact filenames may vary, but preserve functional separation.

Recommended conceptual structure:

```text
backend/app/
    api/
        uploads.py
        extraction.py

    parsing/
        files.py
        excel.py
        csv.py

    normalization/
        headers.py

    inference/
        data_types.py

    extraction/
        headers.py
        samples.py
        neighbors.py
        header_row.py

    db/
        source_files.py
        source_sheets.py
        source_headers.py
```

These modules should expose functions.

Do not convert them into service/repository classes.

---

## 21. Backend API Surface

The precise route naming may align with the existing Phase 1 API style, but Phase 2 must provide equivalent capabilities.

### Upload

Conceptually:

```http
POST /api/files
```

Responsibilities:

- validate file
- persist safe local copy
- calculate SHA-256
- create `source_files`
- detect/list sheets
- create relevant `source_sheets`
- return file metadata

### File details

Conceptually:

```http
GET /api/files/{source_file_id}
```

Return persisted file metadata and sheet information.

### Sheet preview

Conceptually:

```http
GET /api/files/{source_file_id}/sheets/{source_sheet_id}/preview
```

Return:

- bounded row preview
- suggested header row
- candidate detection information

### Extract headers

Conceptually:

```http
POST /api/files/{source_file_id}/sheets/{source_sheet_id}/extract
```

Input:

```json
{
  "header_row": 2
}
```

Internal row index is 0-based.

Return extracted source-header records.

### Extracted headers

Conceptually:

```http
GET /api/files/{source_file_id}/sheets/{source_sheet_id}/headers
```

Return persisted headers/context.

Do not create mapping APIs in Phase 2.

---

## 22. Frontend — Mapping Workspace

Phase 2 turns the Mapping Workspace shell into the roster-ingestion interface.

### Required UI elements

#### File upload area

Support:

- drag/drop
- file picker
- `.xlsx`
- `.csv`

Show:

- filename
- file size
- file type
- upload/parse status
- actionable error message when rejected

#### Sheet selector

For `.xlsx`:

- show workbook sheet names
- user selects one sheet

For `.csv`:

- single logical sheet

#### Header-row preview/selection

Show:

- row preview around the suggested row
- suggested row indicator
- header-row selector
- user override control

Never hide the fact that the row was suggested.

#### Extract Headers action

After selection:

```text
Extract Headers
```

#### Extracted-header view

Show at least:

```text
Raw Header
Normalized Header
Column Position
Inferred Data Type
Sample Values
Neighbors
```

This is not yet the Phase 3 mapping table.

---

## 23. Frontend State Behavior

Handle:

- initial/no-file state
- upload in progress
- parsing in progress
- upload success
- malformed/unsupported file
- sheet loading
- preview loading
- header extraction loading
- successful extraction
- extraction error
- changed header row with stale result warning until re-extracted

Do not silently display outdated extracted headers after the selected header row changes.

---

## 24. File and Parsing Error Cases

Phase 2 must handle at minimum:

- empty file
- unsupported extension
- invalid file content
- corrupt `.xlsx`
- unreadable CSV encoding
- workbook with no visible sheets
- sheet with no meaningful rows
- all-blank candidate rows
- duplicate headers
- blank headers
- numeric-looking headers
- one-column files
- large files exceeding configured limits
- failed local persistence
- DB write failure

Errors must be actionable and must not crash the application.

---

## 25. Size and Resource Limits

Use explicit configuration rather than unlimited uploads.

Proposed development defaults:

```text
MAX_UPLOAD_SIZE_MB=50
HEADER_DETECTION_SCAN_ROWS=25
SAMPLE_VALUES_PER_COLUMN=5
MAX_SAMPLE_LENGTH=100
```

These should be configurable.

Do not load arbitrarily large workbooks fully into browser memory.

Backend parsing should remain bounded where practical.

---

## 26. SQL Server Migrations

Use the migration mechanism already frozen and implemented in Phase 1.

Phase 2 migration must:

- add `source_files`
- add `source_sheets`
- add `source_headers`
- add foreign keys
- add deliberate indexes/uniqueness constraints
- avoid touching unrelated existing DB objects

Recommended relational constraints:

```text
source_sheets.source_file_id
    -> source_files.source_file_id

source_headers.source_sheet_id
    -> source_sheets.source_sheet_id
```

Do not cascade-delete unrelated application data without an explicit retention rule.

---

## 27. Testing

### Backend — pytest

Minimum coverage:

#### File validation

- valid `.xlsx`
- valid `.csv`
- invalid extension
- corrupt content
- empty file
- oversize file

#### Hash/storage

- SHA-256 stable
- stored filename safe
- path traversal rejected/sanitized

#### Sheet handling

- Excel sheet listing
- CSV single logical sheet
- empty workbook/sheet behavior

#### Header-row detection

- obvious header row
- header not on first row
- ambiguous candidate
- no candidate

#### Normalization

- whitespace
- uppercase/lowercase
- separators
- punctuation
- blanks
- duplicate values

#### Extraction

- column order preserved
- duplicates preserved
- blanks preserved
- positions correct

#### Type inference

- string
- integer
- decimal
- date
- datetime
- boolean
- mixed/unknown

#### Samples

- limit enforced
- nulls skipped
- max length enforced

#### Re-extraction

- old header rows replaced
- transaction rollback on failure
- no stale duplicates

#### API

- upload
- preview
- extract
- read extracted headers

### Frontend — Vitest + React Testing Library

Minimum coverage:

- file-upload component
- unsupported file error
- upload loading/success/error
- sheet selector
- preview rendering
- suggested header-row display
- manual header-row change
- extracted headers rendering
- duplicate headers displayed separately
- blank-header display behavior
- stale-result state after header-row change

### Playwright — Phase 2 E2E

Required real-browser workflow:

```text
Start app
    ->
Upload synthetic workbook
    ->
View sheet list
    ->
Select sheet
    ->
View proposed header row
    ->
Override header row
    ->
Extract headers
    ->
Verify raw headers
    ->
Verify duplicates/blanks preserved
    ->
Refresh/reopen current file flow where supported
```

Also test one CSV happy path.

---

## 28. Synthetic Test Fixtures

Create synthetic development fixtures.

At minimum:

```text
normal_headers.xlsx
header_on_row_4.xlsx
duplicate_headers.xlsx
blank_headers.xlsx
multiple_sheets.xlsx
mixed_types.xlsx
simple.csv
invalid_or_corrupt fixtures as appropriate
```

Do not use real healthcare roster data in automated tests.

Fixtures should be small and intentionally designed around acceptance cases.

---

## 29. Privacy and Logging

Do not log:

- full roster rows
- full sample-value collections
- sensitive cell values
- uploaded file contents

Allowed operational logs may include:

- internal file ID
- sanitized filename
- file type
- byte size
- selected sheet
- selected header-row index
- number of extracted headers
- parsing duration
- error category

---

## 30. Performance Expectations

Phase 2 is not a performance-optimization phase, but basic behavior must remain responsive.

For normal development fixtures:

- upload should not block the UI without progress feedback
- sheet listing should complete without parsing unnecessary entire datasets where avoidable
- preview should remain bounded
- extraction should show loading/progress state
- large-file rejection must happen before expensive processing where possible

Do not introduce premature distributed processing.

---

## 31. Phase 2 Acceptance Criteria

Phase 2 passes only when all criteria below are demonstrated.

### Database

- [ ] `source_files` exists.
- [ ] `source_sheets` exists.
- [ ] `source_headers` exists.
- [ ] foreign keys are enforced.
- [ ] existing Phase 1 tables continue to work.
- [ ] no mapping-tier tables were added.

### Upload

- [ ] valid `.xlsx` upload works.
- [ ] valid `.csv` upload works.
- [ ] unsupported/corrupt files show actionable errors.
- [ ] uploaded files use safe internal storage names.
- [ ] SHA-256 file hash is persisted.
- [ ] configured file-size limit is enforced.

### Sheet Handling

- [ ] Excel workbook sheets are listed.
- [ ] user can choose a sheet.
- [ ] CSV uses one logical sheet.
- [ ] selected sheet is persisted correctly.

### Header Detection

- [ ] system suggests a likely header row.
- [ ] suggestion is deterministic.
- [ ] user can override the suggested row.
- [ ] row preview is visible.
- [ ] ambiguous/no-candidate cases do not silently select a trusted header.

### Header Extraction

- [ ] selected row extracts exactly one record per physical source column.
- [ ] source column order is preserved.
- [ ] duplicate visible headers remain separate records.
- [ ] blank source headers are preserved.
- [ ] 0-based `column_index` is used internally.
- [ ] `column_letter` is available.

### Normalization

- [ ] deterministic non-semantic normalization is implemented.
- [ ] normalization is separately unit tested.
- [ ] abbreviations are not semantically expanded.

### Context

- [ ] maximum 5 non-empty sample values are stored per column by default.
- [ ] sample length is bounded.
- [ ] primitive data type is inferred.
- [ ] immediate left/right raw neighboring headers are stored.
- [ ] no semantic/business mapping is performed.

### Re-Extraction

- [ ] changing header row re-extracts cleanly.
- [ ] old/stale header records are not duplicated.
- [ ] DB updates are transactional.
- [ ] failed re-extraction preserves the previous valid state.

### UI

- [ ] Mapping Workspace supports file upload.
- [ ] sheet selection works.
- [ ] row preview is readable.
- [ ] suggested header row is clearly indicated.
- [ ] manual override works.
- [ ] extracted-header context is visible.
- [ ] loading and error states are implemented.

### Testing

- [ ] backend pytest suite passes.
- [ ] frontend Vitest suite passes.
- [ ] Playwright `.xlsx` Phase 2 workflow passes.
- [ ] Playwright CSV happy path passes.
- [ ] automated tests use synthetic data.

### Regression

- [ ] all applicable Phase 1 tests still pass.
- [ ] Phase 1 Canonical Columns functionality still works.
- [ ] existing startup workflow still works.

---

## 32. Required Phase Completion Report

At completion, Codex must report:

1. files/components changed
2. SQL migrations added/applied
3. new configuration values
4. commands run
5. pytest results
6. Vitest results
7. Playwright results
8. browser walkthrough evidence
9. known limitations
10. pass/fail against every Phase 2 acceptance criterion

Do not begin Phase 3.

---

## 33. Proposed Decisions for Review

The following choices are currently proposed in this draft and may be changed after review:

### A. File persistence

Proposed:

```text
store uploads locally in an application-owned directory
```

rather than processing uploads as purely temporary streams.

### B. Header normalization

Proposed:

```text
trim
lowercase
separator normalization
punctuation normalization
collapse whitespace
```

with **no semantic abbreviation expansion**.

### C. Header detection scan window

Proposed:

```text
first 25 rows
```

configurable.

### D. Sample values

Proposed:

```text
5 non-empty samples
100 characters max each
```

### E. Neighbor context

Proposed:

```text
immediate left/right headers
stored as JSON
```

### F. Re-extraction

Proposed:

```text
replace current extracted headers transactionally
do not preserve extraction history yet
```

### G. Internal row/column indexing

Proposed:

```text
0-based
```

UI may present human-friendly numbering.

These are intentionally centralized here so they can be reviewed and changed without ambiguity.

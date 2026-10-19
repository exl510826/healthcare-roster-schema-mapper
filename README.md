# Agent-Mapper

A local-first healthcare roster header mapping application. Phase 10 implements and certifies
Medicaid Provider Demographics V1: 33 frozen canonical-to-output-column mappings, synthetic
provider fixtures, guarded demo reseeding, and SQL/API/browser certification.
Source LOB (`MEDICAID`) is distinct from LOB Target (the exact output column, such as `NPI`).

Phase 9 adds versioned deterministic
guardrails, calibrated review eligibility, approval enforcement, and audited soft-rule overrides.
The configured false-mapping validation target is 1%; bulk eligibility remains unavailable
until sufficient labelled evidence establishes a trustworthy operating threshold.
Phase 8 provides bounded JEV
recommendations, selective local Qwen3-8B reasoning, deterministic default LOB targets,
and separately reviewed AI discoveries in Tier 3 staging.
Deterministic mapping memory, filename-derived context, and the reviewed Tier 3 registry remain available.
Mapping history, append-only audit events, revision checks and preserved extraction history remain available. Managed
canonical definitions, aliases, LOB targets, applicability and catalogue import/export
remain available. The manual mapping workflow, Excel/CSV ingestion and structural
extraction remain available. Shipped catalogues and test rosters are synthetic fixtures.
Memory suggestions remain drafts until explicit human review. Local embedding inference
supports candidate discovery; humans still make mapping decisions. Hosted JEV is used
only for explicit AI requests when a backend key is configured; local/manual fallback remains available.

## Current workflow: CR-002

Use **Mapping Workspace** to track header, mapping, and approval milestones.
Upload files in **Header Detection History → Header Detection → Extract Headers → Save Header**.
Then open **Manual Mapping**: its first visit starts one saved bulk job over that sheet's headers.
Memory-resolved columns skip inference. JEV receives up to four independent header questions
per request; only unresolved columns then reach Qwen in batches of up to three. Each column
keeps its own Top-K choices and validation. Reopening the same job reuses its results.
Review/correct the grid, **Save Draft**, then **Approve File Mapping** once for the entire sheet.
This is explicit human review, not calibrated automatic approval. Header edits and approved mapping
edits preserve older revisions. Header exports require Save Header; mapping Excel/JSON requires approval.

Existing uploads need an explicit Save Header; migration does not invent historical confirmations.
Header Detection History contains header review and header exports. Mapping History contains
mapping review, metrics, and approved mapping exports. Identical file bytes, filename, sheet
identity and output context reuse an active confirmed header snapshot; conflicting saved header
interpretations require fresh review. No mapping approval is copied. New uploads are stored separately.
See [CR-002 completion and test evidence](specs/changes/CR-002-completion.md).

## Prerequisites

- Windows with access to the existing `ASHWATHAMA\SQLEXPRESS` / `agent_parser` database.
- Windows Authentication permissions to connect and create application-owned schema objects.
- Microsoft ODBC Driver 17 for SQL Server, matching the Python process architecture.
- Python 3.12+ and `uv` (uv can provision Python 3.12 during setup).
- Node.js 22.12+ and npm. Development was verified with Node 22.23.1.

Manual mapping needs no API key, model runtime, Docker, or SQL username/password.
Phase 7 candidates need the local embedding model. Phase 8 advice additionally uses
Qwen3-8B and optionally a backend-only JEV API key.

## Initial setup

Run these commands in PowerShell from the repository root (`D:\Mapper`):

```powershell
Set-Location D:\Mapper
Copy-Item backend/.env.example backend/.env
Set-Location backend
uv sync --locked --python 3.12
uv run --locked python -m app.db.migrate migrate
uv run --locked python -m app.db.migrate seed
Set-Location ../ui
npm.cmd ci
npx.cmd playwright install chromium
Set-Location ..
```

Copy the example environment only on first setup; preserve any existing `.env`.
Review `backend/.env` before migrating if your SQL Server differs. Environment variables
override the file. Configuration is validated before the backend starts. The supported
authentication mode is `DB_TRUSTED_CONNECTION=yes`. Login/query timeout is
controlled by `DB_TIMEOUT_SECONDS` (1–60 seconds, default 5).

The existing database is never created, dropped, or recreated. Only objects within the
`agent_mapper` schema are managed. Migrations and synthetic seeds are explicit setup
commands and are never run automatically on application startup.

## Start locally

From the repository root, use one command:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

Open **http://127.0.0.1:5173**. Keep the terminal running and press Ctrl+C to stop both
servers. The script rejects occupied ports, checks readiness, and shuts down the other
server if one exits. Child processes run without opening extra windows. Runtime logs
are in `.local/`. Ports 5173 (Vite) and 8000 (FastAPI) are loopback-only.

The UI proxies `/api` to FastAPI on port 8000; no permissive CORS setting is needed.
The Vite proxy is a development feature. Production hosting is outside the current phase.

## What to try

1. **Header Detection History:** choose the output definition and upload an `.xlsx` / UTF-8 `.csv`.
   Review each worksheet, confirm/override the suggested header row, **Extract Headers**, then
   **Save Header**. The Workspace shows completed stages. Open **Mapping History → Start Mapping**,
   review dropdowns and Top-K stars, **Save Draft**, then **Approve File Mapping**. Mapping exports
   appear after approval. Duplicate and blank headers remain separate physical columns.
2. **Canonical Columns:** search definitions by ID, name, alias, abbreviation,
   description or domain. Filter by domain, type, active state and LOB applicability.
   Add/edit definitions, aliases and abbreviations; manage LOB targets in their tab.
   Deactivate/reactivate entries without deleting historical references. The version
   history tab provides immutable snapshots and their SHA-256 hashes.
3. **Mapping History:** filter and page through saved decisions, inspect revisions
   and field-level audit timelines, and export matching audit events as CSV/JSON.
   Superseded extractions remain historically readable.
4. **Settings:** safe runtime information and the SQL-backed Demographics target;
   entity and state are intentionally unspecified.

Navigation uses URL fragments, so views can be refreshed or reached with browser
back/forward. The current uploaded file's opaque ID is included in the workspace URL;
keep that URL or use browser Back to reopen the active workflow. No roster data is
stored in browser storage and no third-party assets are loaded. Mapping History queries saved decisions and their immutable event timelines using
server-side filters and pagination.

## API

| Method/path | Behavior |
| --- | --- |
| `GET /api/health` | Executes `SELECT 1`; returns 200/connected or 503/disconnected. |
| `GET /api/canonical-columns` | Returns active canonical records, ordered by name. |
| `GET /api/lob-targets` | Returns active LOB targets, ordered by name. |
| `POST /api/files` | Multipart field `file`; validates/stores the upload and returns file/sheet metadata (201). |
| `GET /api/files` | Up to 50 recent current upload records for the local roster chooser. |
| `GET /api/files/{file_id}` | Returns stored file metadata and visible sheet records. |
| `GET /api/files/{file_id}/sheets/{sheet_id}/preview?row=3` | Bounded preview, suggestion, deterministic scores/status; optional row is 0-based. |
| `POST /api/files/{file_id}/sheets/{sheet_id}/extract` | JSON `{"header_row":3}`; replaces the active extraction transactionally. |
| `GET /api/files/{file_id}/sheets/{sheet_id}/headers` | Returns persisted ordered headers and limited context. |
| `GET /api/files/{file_id}/sheets/{sheet_id}/mapping` | Source context, current saved decisions, active canonical/LOB lookups. |
| `PUT /api/files/{file_id}/sheets/{sheet_id}/mapping` | Validates and transactionally saves a batch of manual decisions. |
| `GET /api/files/{file_id}/sheets/{sheet_id}/mapping/export?format=csv` | Downloads saved decisions as CSV; `format=json` provides JSON. |

Catalogue database errors return 503 with setup guidance. Driver messages and raw
connection strings are not returned or logged; diagnostic logs include SQLSTATE.
Health checks connectivity, not migration/seed completeness. If health is green but
catalogue reads fail, check that migrations and seeds have been run. Interactive API
documentation is available at `http://127.0.0.1:8000/docs`.

There are no catalogue write APIs in this phase. Invalid files/row
choices return 422, oversize uploads return 413, missing records return 404, and storage
or database failures return 503. The previous extraction survives parse/DB failures.

## Manual mapping, review, and export

After extracting or reopening a roster, click **Manual mapping**. The table shows Raw
Col, Standardized Col, LOB Target, Tier Used, Reasoning, and Status. Search canonical
names/IDs or LOB names/IDs using the search box above each native keyboard-accessible
selector. Stored catalogue descriptions, domains, and types appear where available.
**Details** opens source samples, normalized text, positions, types, neighbors, and the
current mapping/status without adding model candidates.

Choose both a canonical column and a LOB target for a normal mapping. Choose the
explicit `NO_VALID_MAPPING` option when appropriate; it clears/disables LOB and is
stored with NULL canonical/LOB IDs and status `no_mapping`. It is not a catalogue row.

Edits and review actions stay in browser state until **Save mappings** succeeds. Save
persists the changed rows in one transaction; an error keeps browser edits for retry.
There is one current decision per source header, with a stable decision ID. New normal
selections are Draft. **Approve** and **Reject** stage status changes; **Approve selected**
stages eligible rows and reports ineligible columns. Click Save after these actions.
No Mapping decisions need no LOB or separate approval.

Editing an Approved/Rejected mapping returns it to Draft. The backend also enforces
this rule, even if a caller sends `approved` with changed reviewed values; save the
changed draft before re-approving it. Approval/rejection timestamps are generated in
UTC by the backend. Draft has no review timestamp. New No Mapping decisions are final reviewed human
decisions and receive a review timestamp. All saved decisions
use tier `manual`, deterministic provenance, and NULL confidence. Client attempts to
submit provenance/confidence/review timestamps are rejected.

The table supports raw-header search, mapped state, status, canonical/LOB filters,
and sorting by position/raw/canonical/LOB/status. These operate on the current row
state and preserve unsaved edits. Navigation, file/sheet/row changes, and reload/close
warn before discarding unsaved work where browser behavior permits. No browser
persistence of roster data or unsaved mappings is used.

Exports include **saved decision rows only**, in source order, across all current
table filters. Unmapped headers without a saved decision and unsaved browser changes
are excluded. JSON preserves source values exactly and uses JSON null. CSV represents
NULL as an empty field and prefixes spreadsheet-formula-like strings with an apostrophe
so spreadsheet applications do not interpret exported headers as formulas. The source
database values are unchanged. Exports include IDs/display names/status/manual
provenance and omit source sample values. No standardized roster is generated.

Example batch:

```json
{
  "decisions": [
    {
      "source_header_id": "<header UUID>",
      "standardized_col_id": "synthetic.member_first_name",
      "lob_target_id": "synthetic.demographics",
      "status": "draft",
      "revision_number": 0
    }
  ]
}
```

Re-extraction preserves previous headers and mappings. If the current extraction has
saved decisions, the API returns 409 until the caller sends `confirm_reextraction: true`.
The legacy `discard_mappings: true` flag is accepted as confirmation only; it no longer
deletes mappings. The UI explains preservation before confirming. Old headers become
inactive/superseded, new headers receive a new extraction revision, and the change is
audited in the same transaction. Failure leaves the previous active extraction intact.
Each sheet retains its own current extraction; the file has one selected sheet.

## Ingestion configuration and behavior

Existing installations should run `uv sync --locked` and the migration command again.
There is no need to overwrite `.env`; the new settings have defaults and can optionally
be copied from `.env.example`.

| Environment variable | Default | Behavior |
| --- | --- | --- |
| `UPLOAD_STORAGE_DIR` | `data/uploads` | Local application storage; relative paths resolve against `backend/`. |
| `MAX_UPLOAD_SIZE_MB` | `50` | Exact file-byte limit; multipart request overhead is separately bounded to 64 KiB. |
| `HEADER_DETECTION_SCAN_ROWS` | `25` | Early rows scored deterministically; never performs semantic matching. |
| `SAMPLE_VALUES_PER_COLUMN` | `5` | First non-empty values below the chosen row. |
| `MAX_SAMPLE_LENGTH` | `100` | Maximum stored/displayed characters per sample. |
| `MAX_PARSE_ROWS` | `10000` | Maximum row prefix for extraction/sampling and row selection. |
| `MAX_PARSE_COLUMNS` | `512` | Reject wider worksheets/CSV prefixes with an actionable error. |
| `PREVIEW_MAX_COLUMNS` | `30` | Browser preview column cap; extraction retains all allowed columns. |
| `MAX_XLSX_UNCOMPRESSED_MB` | `250` | Maximum declared expanded ZIP size; maximum 10,000 ZIP members. |

Rows and column indexes are 0-based in API/SQL; the UI shows row numbers starting at 1.
The UI requires a deliberate row choice for ambiguous/no-candidate detection. A confident
suggestion still requires the user's Extract action. Preview shows up to 3 rows before
and 5 after the selected row, at most 30 columns and 500 characters per cell by default.
It never sends the full workbook to the browser.

Excel uses openpyxl's read-only mode with external-link retention disabled and safe XML
parsing. Formulas remain text and are never evaluated; macro-enabled/encrypted files and
legacy `.xls` are unsupported. Raw values reflect stored cell values, not Excel display
formatting. Hidden sheets are excluded. CSV accepts UTF-8 (including BOM) and detected
comma/semicolon/tab/pipe delimiters, with comma fallback for one-column files. Other
encodings produce an explicit re-export message.

CSV first tokenizes a bounded record prefix with Python's strict CSV reader to preserve
blank/title rows, quoted newlines, and varying row widths. It pads those records to their
physical width and uses Polars with `has_header=False` / `infer_schema=False`, preserving
duplicate/empty header positions instead of treating them as DataFrame column names.
CSV row numbers refer to logical CSV records, including empty records; a quoted newline
stays within its record.

Primitive inference is conservative: empty columns are `unknown`; matching integers,
decimal numbers, ISO dates/datetimes, and true/false booleans are recognized. Mixed
integer/decimal samples promote to decimal; other inconsistent types fall back to
string. Leading-zero strings and ambiguous date formats stay strings. No healthcare
business type is inferred. Excel date cells may be represented as midnight datetimes
by the reader and remain `datetime` in that case.

Normalization lowercases and normalizes separators/punctuation/whitespace without
expanding abbreviations. Raw headers are stored separately, including whitespace,
duplicates, numeric values converted to text, and empty values. Header IDs are stable
for each sheet/physical column. Immediate raw neighbor values are stored as JSON.

File identity uses SHA-256 without deduplication or mapping reuse. Original filenames
are metadata only; path-bearing/control-character filenames are rejected. Disk tokens
are generated UUID names and checked against the configured root. Failed validation or
DB upload writes clean up the new local copy. No samples, source rows, or file contents
are written to operational logs or sent to external services.

On successful extraction the chosen sheet/row becomes the active persisted selection;
the prior active header set for that file is replaced in one SQL transaction. Once
mapping decisions exist, explicit reset confirmation is required as described above. A failed
operation preserves the prior selection and headers. There is no extraction history.
Uploads remain in local storage and SQL until explicitly maintained; no automated
retention/deletion policy or file-list/history UI is introduced in Phase 2.

## Database changes and seeds

```powershell
Set-Location D:\Mapper\backend
uv run --locked python -m app.db.migrate migrate
uv run --locked python -m app.db.migrate seed
```

- Schema SQL lives in `backend/migrations/NNN_description.sql`. Phase 2 adds
  `002_source_structure.sql` with exactly `source_files`, `source_sheets`, and
  `source_headers`, foreign keys, positional uniqueness, and one active sheet per file.
  Phase 3 adds `003_mapping_decisions.sql`: one current decision per source header,
  three foreign keys, selection/status constraints, manual provenance, and NULL confidence.
- Synthetic seed SQL lives in `backend/app/data/seeds/NNN_description.sql`.
- Applied versions, SHA-256 checksums, and UTC timestamps live in
  `agent_mapper.applied_scripts`, distinguished by migration/seed kind.
- Add a new increasing numeric version for changes. Never edit or remove an applied
  script. Changed checksums, missing applied files, duplicate numbers, and out-of-order
  versions are rejected. Checksums normalize line endings.
- Scripts contain executable T-SQL without `GO`, database-switching, or transaction
  control. The runner owns the transaction. All pending scripts for a command commit
  together, or roll back together; an application lock serializes initialization.
- SQL result sets are drained before a script is marked applied, so later batch errors
  cannot be silently recorded as success.
- Seeds use reserved `synthetic.*` IDs and `is_synthetic=1`; existing records are not
  overwritten. Repeated initialization leaves five canonical fixtures and one target.
- No automatic down-migration or schema-drift repair is supplied. Restoring manually
  deleted data or changing the schema requires a deliberate new version.

## Mock provider contract

`backend/app/providers/mock_mapping.py` exposes a module-level callable:

```python
mock_map_header({
    "source_header": "Member ID",
    "candidate_canonical_ids": ["synthetic.member_id"],
})
# {
#   "canonical_id": "NO_VALID_MAPPING",
#   "status": "needs_review",
#   "provider": "mock",
#   "explanation": "No inference was performed. Human review is required."
# }
```

The input uses typed dictionary validation. The provider always abstains, mutates no
input, makes no network calls, and does not choose a healthcare mapping. The callable
type lives in `app/validation/contracts.py`; no application class hierarchy is used.

## Verification

Backend checks (default pytest does not require a database):

```powershell
Set-Location D:\Mapper\backend
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
```

Opt-in SQL Server integration tests exercise the configured database, repeat migration
and seed loading, read API data, verify migration rollback, and exercise upload, preview,
extraction, sheet changes, re-extraction rollback, and foreign-key enforcement. Phase 2
integration tests remove their own synthetic database records and use temporary storage:

```powershell
$env:RUN_SQL_INTEGRATION = '1'
uv run --locked pytest -q
Remove-Item Env:\RUN_SQL_INTEGRATION
```

Frontend and real-browser checks:

```powershell
Set-Location D:\Mapper\ui
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
```

Playwright starts both applications through the same documented PowerShell script.
Stop a manually started app first. To intentionally reuse one instead, set
`$env:PLAYWRIGHT_REUSE_SERVER='1'`. The tests require migrated and seeded SQL Server
data and do not mock successful catalogue/ingestion requests. The Phase 1 smoke checks
navigation, catalogue data, health, LOB targets, and error/retry recovery. Phase 2 tests
upload a synthetic multi-sheet workbook, override and re-extract headers, preserve
duplicates/blanks, refresh the file URL, and exercise CSV plus corrupt-file feedback.
Phase 3's browser workflow reopens a stored roster, maps duplicate/blank columns,
saves/reviews decisions, refreshes, cancels navigation/file/sheet changes, retries an
injected save error, and checks downloaded CSV/JSON against persisted state.
The browser tests leave their small synthetic uploads and mappings available for local review.
Screenshots are written to `ui/test-results/`; the HTML report is in
`ui/playwright-report/`.

## Troubleshooting

- **Missing configuration:** copy `.env.example` on initial setup and check required values.
- **Driver unavailable / SQLSTATE IM002:** install the configured ODBC driver with matching architecture.
- **Database unavailable / SQLSTATE 08001:** check the SQL Server instance/service and local connectivity.
- **Access denied / SQLSTATE 28000 or 42000:** verify Windows account permissions and the database name.
- **Missing tables / SQLSTATE 42S02:** run the explicit migration command, then seed.
- **Port already in use:** stop the other process or existing Agent-Mapper terminal before restarting.
- **A SQL command fails:** review its version and SQLSTATE; it is rolled back. Do not edit applied files.

## Project layout and phase evidence

`ui/` and `backend/` are independent applications. `scripts/` contains the Windows
launcher. The project rules are in [AGENTS.md](AGENTS.md); the approved contract is in
[specs/phase-1-spec.md](specs/phase-1-spec.md).

Small synthetic fixtures live in `backend/tests/fixtures/`; regenerate them with
`uv run --locked python tests/make_fixtures.py` from `backend/` when intentionally needed.

See [docs/phase-3-completion.md](docs/phase-3-completion.md) for current verification,
browser evidence, limitations, and every Phase 3 acceptance criterion. Earlier
[Phase 1](docs/phase-1-completion.md) and [Phase 2](docs/phase-2-completion.md) reports
record the completed foundation and ingestion milestones.


## Phase 4 catalogue management

For an existing installation, stop the application, apply the new additive migration,
and restart using the same startup command:

```powershell
Set-Location D:\Mapper\backend
uv run --locked python -m app.db.migrate migrate
Set-Location ..
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

Migration `004_managed_catalogue.sql` preserves existing data and creates the first
catalogue snapshot in the same migration transaction. Existing mappings receive that
baseline version. Later configuration changes create one immutable version per save
or import; unchanged saves create none. Mapping edits use the latest catalogue version,
while unchanged saved decisions retain their original version and display names.

Use **Canonical Columns → Import catalogue** for CSV or JSON merge/upsert imports.
Examples: [JSON](docs/phase-4-import-example.json) and [CSV](docs/phase-4-import-example.csv).
Existing IDs update; new IDs insert; missing IDs remain unchanged. Optional omitted
metadata uses defaults, so include the full desired definition when updating a record.
Every row must validate; errors identify the row and field. Imports are limited to
5 MiB / 5,000 records. CSV is UTF-8, uses `|` for list values and `true`/`false` for
booleans. JSON uses arrays. Supported types: string, integer, decimal, boolean, date,
datetime. Domains remain free text.

JSON exports include all canonical rows, inactive alias records, applicability, LOB
exports when selected, and current version metadata. A canonical JSON export can be
imported again without a new version when nothing changes. CSV contains the documented
flat columns and active alias/abbreviation lists; use JSON to preserve inactive alias
flags or list items containing a literal `|`. Exports include inactive canonical/LOB
rows and create no new version. LOB targets are managed through forms and have CSV/JSON
exports; optional bulk LOB import is not included.

No selected applicability targets means unrestricted/unspecified. This phase stores
applicability without enforcing mapping guardrails. Inactive entries are absent from
new mapping choices; saved mappings retain their version, name and ID. Historical
snapshot details are read-only. No audit/memory/semantic functionality is introduced.

Managed API additions:

- `GET /api/canonical-columns?active=all&q=...&domain=...&data_type=...&lob=...`
- Canonical/LOB detail, POST create, PUT full-definition update and POST
  `/{id}/activate` or `/{id}/deactivate` on their existing collections.
- `GET /api/catalogue/version`, `/versions`, `/versions/{version_id}`.
- `POST /api/catalogue/import?format=csv|json` with multipart field `file`.
- `GET /api/catalogue/export?format=csv|json&kind=canonical|lob`.

IDs are immutable. Timestamps, provenance, hashes and version IDs are backend-owned.
The default no-query catalogue collection endpoints retain their active lookup shape
for compatibility. Use `active=all` to retrieve the enriched management records.

See [Phase 4 completion report](docs/phase-4-completion.md) for acceptance evidence.


## Phase 5 governance and history

Stop running servers before applying `005_governed_history.sql`, then restart using
`scripts/start-local.ps1`. Migrations remain explicit and preserve the existing database.
Migration 005 adds audit events, mapping revisions, and extraction-revision fields.
Existing mapping decisions receive revision 1 and one `mapping_baseline` event with
`actor_type=system` and explicit backfill metadata. No earlier creation/approval events
are invented. Previously deleted source history cannot be reconstructed.

Every material mapping edit/status transition increments its revision once and appends
an event in the same transaction. Save requests carry `revision_number`: use 0 for an
unsaved source header and the loaded revision for an existing decision. Stale/missing
expected revisions on existing decisions return HTTP 409, leaving the whole batch
unchanged. The UI preserves local edits and offers **Reload saved mappings** with an
explicit discard confirmation. Editing a reviewed mapping reopens it to Draft; review
timestamps are cleared. Selecting No Mapping records a reviewed final human decision.
Legacy baseline review timestamps remain as originally recorded; unknown past review
times are not fabricated.

Configuration edits now append canonical/alias/LOB/applicability events together with
the catalogue version. One catalogue import emits one high-level event with summary
counts, not a second full imported snapshot. No-op saves/imports emit no new event.
Logical bulk saves share an operation UUID. Interactive actors are `user/local_user`;
imports use `import`; migration/backfill uses `system`. This is a local prototype actor,
not authenticated identity.

History endpoints:

- `GET /api/mapping-history`: page/page_size (50 default, 200 maximum), raw_header,
  filename, sheet, status, canonical_id, lob_target_id, catalogue_version_id,
  start_date and end_date. Dates filter the decision's updated UTC date inclusively.
- `GET /api/mapping-history/{decision_id}`: current saved decision, including
  superseded-header/extraction information.
- `GET /api/mapping-history/{decision_id}/events`: chronological, paginated timeline.
- `GET /api/mapping-history/export?format=csv|json`: all audit events for decisions
  matching the same history filters, independent of the current page.
- `GET /api/audit-events`: optional entity_type/entity_id/operation_id filters and
  bounded pagination for configuration/extraction audit inspection.

History export is separate from current mapping export and excludes roster samples.
The history UI is read-only; open the current roster in Mapping Workspace to make a
new audited change. There is no restore/rollback-to-revision action. Phase 6 adds derived
mapping memory as described below.

Queries page narrow IDs before loading text and use indexed loop joins to fit the
local SQL Server's small query-memory pool. Historical catalogue snapshots are fetched
only for referenced versions, outside the row-sorting query. No SQL Server memory
settings were changed.

See [Phase 5 completion report](docs/phase-5-completion.md) for verification and the
acceptance checklist.

## Phase 6 mapping memory

Stop local servers, run `uv run --locked python -m app.db.migrate migrate` from
`backend/`, then restart with `scripts/start-local.ps1`. Migration 006 adds four tables:
`structure_fingerprints`, `approved_mapping_memory`, `tier3_mapping_staging`, and
`tier3_mapping_registry`. It extends file context and mapping provenance and backfills
all retained extraction revisions and current approved/no_mapping decisions. Migration
007 adds history indexes that avoid sort-memory waits as audit data grows. Setup does
not invent approvals or audit events. Older applied migrations remain unchanged.

Use filenames such as `MEDICAID_TX_R123_Aetna_20261016T183000.csv` (or `.xlsx`).
The five components must have exactly four underscore delimiters; component escaping
is not supported. LOB/roster ID accept letters, digits and hyphens; state requires two
letters; each context component is bounded to 80 characters. Timestamp format is
`YYYYMMDDTHHMMSS` and must be a real calendar date/time. Source timestamps have no
inferred timezone. LOB/state are stored uppercase; roster/provider spelling is retained.
Context comparison is case-insensitive. Malformed or ambiguous filenames retain the
original name, store null context, and skip Tier 1 without blocking ingestion.

In Mapping Workspace → Manual mapping, click **Resolve memory**, then **Apply Memory
Suggestions**. Only matched, undecided rows are applied; existing manual work is
preserved. Applying does not save or approve. **Save mappings** saves drafts. A negative
suggestion also remains a draft until the user explicitly approves it as No Mapping.
Manual changes clear memory intent and persist manual provenance. Conflict rows remain
unselected and display disagreeing outcomes. Support and overlap are evidence, never
model confidence; saved confidence remains null.

Resolution order is Tier 0 → Tier 1 → Tier 2 → Tier 3. Each tier needs unanimous eligible
evidence; any conflict stops resolution. Tier 0 hashes stable ordered `[index, normalized
header]` JSON with SHA-256 and preserves duplicates/blanks. It matches by position.
Tier 1 uses LOB+state+roster ID+provider and the exact normalized header. Tier 2 uses
multiset Jaccard, excluding blanks and retaining duplicate counts. Configure
`TIER2_MIN_STRUCTURE_OVERLAP=0.85` in `backend/.env` or the environment; restart after
changes. Tier 1–3 skip repeated normalized headers in the current structure. Tier 3
uses active, reviewed registry rows with specificity provider+state+LOB → state+LOB →
LOB → global. It never reads pending/rejected staging rows. Inactive canonical/LOB
references and contradictory applicability block reuse. A header's own decision is
excluded as corroborating evidence.

Only final approved/no_mapping decisions project into reusable memory. Mapping writes,
audit events and projection synchronization commit together. Changes/reopening/rejection
invalidate old observations; reapproval creates a new observation for the new revision.
Historical observations are retained. Approved decisions on preserved superseded
extractions remain historical evidence until their authoritative decision changes.

Rebuild the derived projection explicitly (safe to repeat, no mapping/audit writes):

```powershell
Set-Location D:\Mapper\backend
uv run --locked python -m app.memory.commands rebuild-mapping-memory
```

Settings → **Tier 3 curated memory** provides staging/registry views and manual candidate
creation. Scope is global, LOB, LOB+state, or LOB+state+provider. Pending entries can be
approved or rejected once. Promotion validates current catalogue/applicability and commits
registry insertion, review metadata and audit events atomically. Rejections remain in
staging; registry entries may be deactivated/reactivated with audit events. Conflicting
curated knowledge remains visible to the resolver as a conflict; no majority vote or
silent overwrite occurs. Actors remain the local prototype identity `local_user`.

Phase 6 endpoints:

- `POST /api/files/{file_id}/sheets/{sheet_id}/memory/resolve`: read-only deterministic
  suggestions, per-tier trace, counts and parsed context. No mapping writes or audit noise.
- Mapping save accepts optional `accept_memory: true` as intent only. Backend recomputes
  eligible resolution and verifies the selected outcome before generating tier, reasoning
  and `provenance_json`. Direct tier/provenance/evidence fields are rejected. Changed or
  invalid evidence returns 409; manual mapping remains available.
- `GET /api/tier3/staging` / `GET /api/tier3/registry`: bounded page/page_size (max 200),
  normalized_header, lob, state, provider_name, canonical_id, start_date/end_date filters;
  staging also supports review_status. Dates select inclusive UTC creation dates.
- `POST /api/tier3/staging`: manual fields only, pending/system-owned review state.
- `POST /api/tier3/staging/{id}/approve` / `/reject`: pending-only governed review.
- `POST /api/tier3/registry/{id}/activate` / `/deactivate`: governed availability.

Resolver reads load the active local projection in process; Phase 10-scale indexing,
retention and performance hardening remain future work. Memory/audit provenance excludes
sample values. Roster headers and context still require sensitive-data handling.
Phase 6 introduced no embeddings or language-model fallback; Phase 7 adds the semantic
candidate retrieval described below.

See [Phase 6 completion report](docs/phase-6-completion.md) for the full acceptance report.

## Phase 7 local semantic candidates

Phase 7 uses **LangChain → local Ollama → qwen3-embedding:0.6b**, with normalized
1024-dimensional float32 vectors persisted in SQL Server. It adds only
`semantic_index_versions` and `canonical_embeddings` through migration 008. No vector
database, reranker, language-model mapping decision or automatic Tier 3 staging is used.

Local model setup (once, with network access for the download):

```powershell
Set-Location D:\Mapper
# Use an installed Ollama, or extract the official standalone Windows ZIP into .tooling/ollama.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-embeddings.ps1 -PullModel
Set-Location backend
uv sync --locked
uv run --locked python -m app.db.migrate migrate
uv run --locked python -m app.semantic.commands rebuild-semantic-index
Set-Location ..
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

`start-embeddings.ps1` starts the portable runtime in the background when needed,
stores its models under `.local/ollama-models`, and disables Ollama cloud features.
If an existing Ollama service is already listening, its own model-directory settings
apply. The ordinary app starter does not require Ollama; manual and memory workflows
continue when it is stopped. After setup, embedding inference needs no external AI API.

Configuration in `backend/.env` or process environment:

```dotenv
OLLAMA_BASE_URL=http://localhost:11434
EMBEDDING_MODEL=qwen3-embedding:0.6b
EMBEDDING_MODEL_REVISION=ac6da0dfba84
EMBEDDING_DIMENSION=1024
SEMANTIC_TOP_K=5
EMBEDDING_TIMEOUT_SECONDS=120
EMBEDDING_KEEP_ALIVE_SECONDS=0
```

Only loopback Ollama URLs are accepted. Model revision must be updated when changing
the installed model identity, and the index rebuilt. Top-K is bounded to 1–10. The
timeout accommodates local cold starts. Keep-alive defaults to zero so model memory
is released after each embedding batch; larger machines may increase it up to 3600
seconds after checking SQL Server headroom. This trades latency for lower resident RAM.

Canonical documents contain name, domain, description, business definition, datatype,
active aliases and abbreviations. Negative keywords remain candidate metadata and are
not embedded. Versioned query context contains raw/normalized headers, datatype,
neighbor header names and parsed LOB/state/provider/roster ID. Raw sample values and
full source rows are excluded. The fixed v1 retrieval instruction is never generated
dynamically. Exact cosine search uses NumPy, descending score, then canonical ID for
deterministic ties. Similarity is evidence; mapping confidence remains NULL.

In Manual mapping, click **Retrieve semantic candidates**. The backend first runs the
complete memory chain. Only true no-match rows after Tier 3 get candidates; memory
matches, conflicts, and conservative duplicate/blank skips do not call embeddings.
The **Top-K Candidates** column sits immediately after **Standardized Col**. Click a
candidate chip to populate the canonical choice and stage an unsaved draft. A checkmark
and pressed state mark the selection. Choose the LOB target separately, then Save.
Retrieval and chip selection never save or approve automatically. The separate
NO_VALID_MAPPING action remains a human decision, not a semantic search result.

Candidate saves carry `accept_semantic: true` as intent only. Backend retrieval is
recomputed for selected rows outside write locks, then index, extraction and memory
eligibility are revalidated inside the save transaction. Backend generates manual
tier, the Top-K selection reasoning and provenance containing index ID, rank and score.
Direct client tier/index/rank/score/provenance fields are rejected. Manual canonical
overrides drop semantic intent. Save, audit and approved-memory synchronization remain
transactional. Unreviewed semantic drafts never enter approved memory.

Settings → **Local semantic retrieval** shows model/revision/dimension, current and
indexed catalogue versions, index identity and Ready/Stale/Building/Failed/Model
Unavailable status. **Rebuild Index** is explicit and idempotently reuses an unchanged
ready index. Catalogue changes transactionally mark prior ready/building indexes stale;
no older index is silently used as current. A catalogue edit during embedding prevents
publishing that build. Failed builds remain inspectable without partial ready vectors.

Endpoints:

- `GET /api/semantic/status`: index configuration/state and bounded local model probe.
- `POST /api/semantic/rebuild`: explicit current-catalogue index build/reuse.
- `POST /api/files/{file}/sheets/{sheet}/semantic/retrieve`: memory-gated candidates.

Evaluation uses current approved positive decisions as labels, excludes inactive
canonical targets, and never adds label pairs to canonical documents. It measures dense
retrieval directly, bypassing memory, and outputs Recall@1/3/5, MRR, mean and P95 latency.
An optional limit selects the newest approved labels deterministically:

```powershell
Set-Location D:\Mapper\backend
uv run --locked python -m app.semantic.commands evaluate-semantic-retrieval --limit 20
# Omit --limit to evaluate all eligible approved labels.
```

Development results use synthetic approved fixtures and are a functional baseline,
not evidence of accuracy on a representative healthcare roster dataset. A curated
holdout is needed for quality conclusions. Recall@5 is the primary retrieval metric.

The existing local `agent_parser` database had AUTO_CLOSE enabled. It was disabled
explicitly during Phase 7 verification to avoid repeated database unload/startup cycles:
`ALTER DATABASE [agent_parser] SET AUTO_CLOSE OFF`. This changed no application data.
App startup does not change database options automatically. See Microsoft's
[AUTO_CLOSE guidance](https://learn.microsoft.com/en-us/sql/relational-databases/policy-based-management/set-the-auto-close-database-option-to-off?view=sql-server-ver17).

See the [Phase 7 completion report](docs/phase-7-completion.md) for model identity,
measured evaluation, test results, browser evidence and the complete acceptance checklist.
## Phase 8 bounded AI recommendations

The runtime order is **Tier 0–3 → local semantic Top-K → JEV → selective Qwen → human review**.
Memory matches/conflicts and unavailable/empty Top-K never invoke either decision model.
AI discovers only the standardized column. The backend derives the default LOB target;
valid human dropdown overrides remain available and are audited.

Setup (preserves the existing database and files):

```powershell
Set-Location D:\Mapper
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-embeddings.ps1 -PullReasoningModel
Set-Location backend
uv sync --locked
uv run --locked python -m app.db.migrate migrate
uv run --locked python -m app.semantic.commands rebuild-semantic-index
uv run --locked python -m app.reasoning.commands check-phase8-readiness
```

Put `JEVMODEL_API_KEY=<your key>` only in `backend/.env` or the ignored
`backend/backend.env`. Never put it in the UI. Phase 8 settings merge `.env`, then
`backend.env`, then process environment; `PHASE8_ENV_FILE` may name a different secret
file. `.env.example` lists all settings. Restart the backend after configuration changes.
The default JEV endpoint is `https://jevmodel.org/v1/systemone`; configured model alias
is `jev-latest`, whose resolved model identity is retained in provenance.

The baseline uses `SLM_MODEL=qwen3:8b`, prompt v1, temperature 0, thinking enabled,
one validation retry, 4096 context, 2048 output-token budget, 180-second timeout and
keep-alive zero. All Qwen model invocation goes through LangChain ChatOllama. The
embedding architecture remains unchanged. Local inference needs sufficient free RAM
and GPU memory; other large workloads may need to be stopped before loading the 8B model.

Readiness defaults to configuration/database/index/inventory checks, with no paid call.
Use `--probe-models` for real local model probes and `--check-jev` for one small paid
synthetic JEV access probe. The output distinguishes configuration readiness from live
invocation verification. Missing JEV access is a supported local-Qwen fallback.

The current sheet mapping editor runs the saved batch pipeline: memory first, then
JEV for eligible misses (up to 4 questions and 8,000 serialized state characters), then
Qwen for unresolved columns (up to 3). **Retry AI** creates a new revision for selected
unresolved/no-mapping columns; **Retry unresolved AI** covers all such columns.
Other saved choices remain unchanged. Save Draft first. There are no implicit paid retries.
The older per-header API remains available for legacy integrations.
JEV receives only bounded, allowlisted header/type/neighbor/LOB/state and candidate
context. Provider name and roster ID are excluded from JEV. Up to three masked sample values
of 64 characters per column are now included in JEV and Qwen prompts. Descriptions/definitions
are bounded to reduce input cost. Qwen uses richer local metadata, with complete source rows
still excluded. Neither model chooses a LOB target.

The star and JEV/Qwen badge mark advice. **Accept JEV/Qwen recommendation** stages an
unsaved draft. The operator may instead choose another candidate or use the full
selector. LOB auto-populates from the backend catalogue default whenever canonical
selection changes and remains editable. Save and approval stay explicit. Negative AI
advice is an unreviewed draft until explicitly confirmed. Probability is routing evidence;
Qwen confidence is uncalibrated and stored as provenance, while mapping confidence stays NULL.

One explicit default LOB target plus optional allowed alternatives was approved for
Phase 8. Migration 009 adds the default foreign key and backfills the five original
synthetic columns to Demographics. It also derives existing defaults where exactly one
allowed active target exists. Missing/inactive/unusable defaults generate warnings;
allowed manual selection stays available. Catalogue edits/versioning/import/export
include the explicit default. Old snapshots remain unchanged.

JEV escalates when disabled/unavailable/invalid/timed out, when it needs review, or when
probability is below `0.80` or top-minus-runner-up probability is below `0.10`. These
are configurable routing thresholds, never approval policy. Valid clear JEV results
skip Qwen. Invalid Qwen JSON/decision output retries once; subsequent failure leaves
Top-K manually selectable. Hidden thinking is discarded, never stored or displayed.

Save uses opaque server-signed recommendation evidence. Accepted AI is revalidated
against active extraction, current index, reproducible candidate ranking and catalogue.
It does not repeat paid JEV or Qwen calls. Accepted JEV uses tier `jev`; accepted Qwen
uses `slm`; overrides use `manual` and preserve the original recommendation. An explicit
manual override may retain signed historical advice even when the index changed, without
claiming it as current AI evidence. Unsaved tokens expire for AI acceptance after one hour
and are invalidated by backend restart; reload or request advice again after a restart.

Clear AI map/no-mapping discoveries enter **pending Tier 3 staging**. Needs-review results
do not stage. Pending discoveries consolidate by normalized header, scope, outcome,
canonical and final validated LOB target. Occurrence/first/last-seen metadata is retained;
repeat discovery refreshes model/provenance metadata. A human LOB override can stage its
validated alternative as a distinct proposal. The original unreviewed AI-default proposal
remains separately reviewable. Rejected/approved history is preserved. Only the separate
human **Approve entry** action may promote to the runtime registry.

Endpoints:

- `POST /api/files/{file}/sheets/{sheet}/reason`, body `{ "source_header_id": "<id>" }`:
  one bounded decision flow, candidate metadata, recommendation, signed evidence and
  pending staging identity. It never saves mapping truth.
- `GET /api/reasoning/status`: public nonsecret configuration; makes no model/API calls.
- `GET /api/canonical-columns/{id}/lob-default`: current backend-derived default,
  allowed targets and warning.
- Mapping Save accepts `accept_ai`, `recommendation_token`, and explicit
  `lob_target_override` intent. Direct tier/provenance/model fields remain rejected.

Evaluate a small number of reviewed labels explicitly (this can make paid JEV calls):

```powershell
Set-Location D:\Mapper\backend
uv run --locked python -m app.reasoning.commands evaluate-phase8-decisions --limit 3
```

Default limit is 5; maximum is 25. Evaluation bypasses memory and uses current reviewed
positive/negative labels. It measures JEV, escalated Qwen and final recommendations
separately. False mapping rate means incorrect positive recommendations divided by
all positive recommendations. Metrics without a denominator are NULL. Every conclusive
recommendation still needs human review; the manual-review metric counts cases where AI
could not decide. Threshold comparisons reuse the same JEV responses and measured stage
latencies, obtaining local Qwen only for cases escalated under the strictest compared
policy. No staging or mapping writes occur during evaluation.

Tests use deterministic provider callables for most routing/failure cases. Run:

```powershell
Set-Location D:\Mapper\backend
$env:RUN_SQL_INTEGRATION='1'
uv run --locked pytest -q
Set-Location ..\ui
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
npm.cmd run test:e2e:phase8
```

The dedicated Phase 8 browser factory lives under `backend/tests`, is never loaded by
the normal starter, and runs five deterministic decision flows plus one explicitly live
paid JEV flow and one real local Qwen fallback. The ordinary browser suite preserves
Phase 1–7 behavior. See [Phase 8 implementation decisions](docs/phase-8-implementation-notes.md)
and the [completion report](docs/phase-8-completion.md) for evidence and limitations.


## Phase 9 governance

Governance evaluates existing proposals; it never chooses a standardized column or runs
another model. Mapping rows show Eligible, Needs Review, or Blocked evidence in Reasoning.
Details shows the policy version, calibrated confidence (or Unavailable), raw confidence
labelled uncalibrated, and each deterministic rule. Existing draft/review statuses remain.

Only Eligible rows can be selected for bulk approval. Needs Review rows require an
individual Approve action. Blocked rows must be corrected. Review and approval still
require Save mappings. A configured soft-rule override requires a written reason in
Details and is audited when saved. Settings shows the active immutable policy and the
1% validation target. There is no silent auto-approval.

Apply the forward-only migration before starting the updated app:

```powershell
Set-Location D:\Mapper\backend
uv run --locked python -m app.db.migrate migrate
uv run --locked python -m app.policy.commands evaluate-mapping-policy
```

The evaluation command is offline: no JEV, Qwen, embedding inference, or API spending.
It reads reviewed labels and frozen proposal/audit evidence, groups repeated structures,
and reports held-out accuracy, false-mapping rate, coverage, review/block rates,
calibration quality, threshold trade-offs and source-specific metrics. Its timings measure
policy replay, not upload/inference/SQL latency. Synthetic development history cannot
establish production quality. Missing calibration produces NULL confidence, zero eligible
coverage, and no chosen threshold. Undefined precision/Brier/calibration error remain NULL.

`--activate` creates a new policy only when validation supports the target. An optional
`POLICY_ELIGIBLE_CONFIDENCE_THRESHOLD` must match a validated operating point; it cannot
bypass evidence requirements. Rule/configuration changes can also create versions through
the functional `app.policy.store.activate_policy` interface; activated config cannot be
edited or deleted. Existing mapping/audit history keeps its original policy version.

```powershell
Set-Location D:\Mapper\ui
npm.cmd run test:e2e:phase9
```

This dedicated browser command uses real SQL/APIs/UI with synthetic provider/calibration
fixtures. It performs no paid JEV calls. The normal starter loads `app.main:create_app`.
See [Phase 9 decisions](docs/phase-9-implementation-notes.md) and
[completion evidence](docs/phase-9-completion.md).


## Phase 10: Medicaid Provider Demographics V1

The supplied `specs/medicaid-provider-demographics-v1.csv` defines all 33 canonical/output pairs.
`LOB Target` now means the final output column (`NPI`, `FirstName`, `ZipCode`, etc.).
Source LOB (`MEDICAID`) and domain/category are separate metadata. Historical Phase 1-9
category targets remain in archived catalogue/history records. Each V1 canonical has one
default and exactly one allowed target; structural edits require a new schema version.

From `D:\Mapper\backend`:

```powershell
uv run python -m app.db.migrate migrate
uv run python scripts/reset_demo_data.py --confirm --environment development
uv run python scripts/certify_tiers.py --confirm --environment development
uv run python scripts/certify_agent_mapper.py --confirm --environment development
```

The reset archives known synthetic demo rows and deactivates legacy synthetic definitions;
it never drops the database/tables or removes migrations, decisions or audit history. It
preserves unknown user uploads. Exact official filenames plus SHA-256 identify synthetic
fixture uploads, including browser runs. Inspect `reports/phase10_reset.json` for row counts.
The explicit seed command approves the documented synthetic baseline one row at a time and
promotes curated aliases through reviewed Tier 3 staging. No fabricated bulk eligibility is used.

The workspace defaults new uploads to `MEDICAID_PROVIDER_DEMOGRAPHICS_V1`. Select Legacy
catalogue only for old test workflows. Settings shows the 33 output columns, types, domains
and canonical transformation metadata. Mapping exports preserve exact raw headers, canonical
names, final targets, source LOB, schema ID and schema version. Archived demo decisions remain
accessible through Mapping History's Include archived demo history option.

`LOCAL_ONLY=true` disables hosted JEV at both routing and provider boundaries. Optional
local Qwen remains available. To explicitly enable JEV, set `LOCAL_ONLY=false` and
`JEV_ENABLED=true` in the backend environment; the key stays in ignored `backend/backend.env`.
Only normalized header/type, bounded neighbors, LOB/state and Top-K catalogue metadata cross
the hosted boundary. No uploaded file, provider roster rows, sample values or vendor name is
sent to JEV. Qwen and embedding inference stay on loopback Ollama. Provider errors are sanitized.

Canonical transformations preserve identifiers/leading zeros, validate populated ten-digit
NPI-like values, uppercase taxonomy codes, map explicitly configured boolean codes and format
valid ISO dates. They never infer unsupported codes, names, address mappings or conversions.
This application exports mapping decisions; it does not execute a downstream roster ETL pipeline.

```powershell
# Launch UI and backend from the repository root; Ctrl+C stops both.
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-local.ps1
# In ui, with a reseeded normal app running:
npm.cmd run test:e2e:phase10
# Backend regression tests temporarily activate legacy fixtures and restore their prior flags:
$env:RUN_SQL_INTEGRATION='1'
uv run --directory backend pytest -q
```

Run SQL-mutating test suites and browser/certification commands sequentially. Legacy regression
runs can stale the index; rebuild it in Settings or run certification afterward. Optional live
Phase 8 browser probes require `RUN_LIVE_PROVIDER_TESTS=1`; default certification makes zero
paid calls. Performance reports include sample counts and p50/p95 for bounded extraction,
Tier 0-3, real semantic retrieval, local Phase 8 where available, Phase 9 and 45/250/1,000-row
synthetic roster workflows. Synthetic certification does not establish production calibration.

See [fixture provenance and regeneration](backend/data/phase10/README.md),
[certification results](reports/agent_mapper_certification.md), and
[Phase 10 completion report](docs/phase-10-completion.md).
# CR-001 workflow and isolated tests

The workspace now opens a file dashboard. Use **Header Detection** on a file card, confirm
the sheet and row, and extract. **Manual Mapping** opens only for the persisted current
sheet/revision. Existing mapping, review, history, and export actions remain available.

CR-001 tests use `agent_parser_cr001_test`, ports **8011/5181**, synthetic model fixtures,
and upload/evidence storage under ignored `.local/cr001-tests/`. The browser launcher
refuses occupied test ports and verifies the backend's test-database identity before
starting the UI. SQL pytest runs refuse the working database.

Prepare the test database from `backend`:

```powershell
.\.venv\Scripts\python.exe -B scripts\cr001_environment.py prepare
```

Then run the browser acceptance suite from `ui`:

```powershell
npm run test:e2e:cr001
```

The optional existing ingestion/mapping/history browser subset uses
`CR001_LEGACY=1` with that same command. It enables legacy catalogue fixtures only in the
guarded test database. It has no paid-provider dependency. The completion report is
[`specs/changes/CR-001-completion.md`](specs/changes/CR-001-completion.md).

### Qwen deadlines and model-call inspection

The current sheet worker rotates waiting files after each provider batch. Qwen uses a total batch deadline (`SLM_TIMEOUT_SECONDS`, default 180); invalid-answer repair shares that budget. A timeout becomes Needs review without an automatic retry, and queued files continue without an open browser tab.

After every column finishes, **JEV prompts & responses** and **QWEN prompts & responses** beside Retry unresolved AI open saved actual requests and visible answers. The popup offers `.txt` and `.md` downloads. Captures are stored separately in `model_call_captures` (migration 014); keys/private thinking are excluded. Older runs have no reconstructed prompts. See [the main guide](docs/AGENT-MAPPER-EXPLAINED.md#see-the-actual-jevqwen-prompts-and-answers).

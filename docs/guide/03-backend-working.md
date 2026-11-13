# Backend working: from a button to saved records

[Guide index](README.md) · [Main guide](../AGENT-MAPPER-EXPLAINED.md) · [Every table and its UI use](06-terms-database-memory.md)

Updated 20 October 2026. The current workflow saves drafts per sheet and approves the whole sheet together. Short IDs below explain relationships; real file/sheet/run IDs are UUIDs.

## Candidate search update — 25 October 2026

After a true memory miss, both searches use only the selected output schema. The backend embeds only the header, computes cosine and BM25, keeps best 10 per branch, and uses RRF to produce final Top-5. A BM25 word index is built once per retrieval batch. Candidate JSON/provenance preserves raw scores, positions, contribution flags, method, window and RRF constant.

[Examples, window 10 and table flow](09-hybrid-candidate-search.md).

## The backend's job

The browser says what the person wants. The Python backend checks whether that action is valid, reads/writes SQL, and coordinates local files and models.

```mermaid
flowchart LR
  UI["Button or page"] --> Request["API request"]
  Request --> Route["FastAPI route<br/>check request shape"]
  Route --> Logic["Functions<br/>check current state and rules"]
  Logic --> SQL["SQL reads/writes"]
  Logic --> File["Local file or model work"]
  SQL --> Answer["Response with saved facts or error"]
  File --> Answer
  Answer --> UI
```

| HTTP word | Usually means | Example |
|---|---|---|
| GET | Read information. | Load sheet cards. Current export GET routes also append export audit. |
| POST | Ask for an operation. | Upload, confirm headers, start a run or approve. |
| PUT | Save supplied changes. | Save a run draft. |

The application uses functions rather than custom service/repository classes. Inputs and callables are passed explicitly, so tests can replace model responses without changing the real implementation.

## Startup and configuration

`app.main.create_app` registers the source, sheet workflow, catalogue, history, memory, semantic, reasoning, policy and output-schema routes. Startup does not recreate the database or automatically run migration/seed/reset commands.

| Configuration | Source/purpose |
|---|---|
| Database | Backend environment; Windows Authentication to SQL Server. |
| Parsing/storage | Upload directory, file/row/column/sample limits. |
| Semantic search | Local model/revision, dimension, Top-K and timeout. |
| JEV/Qwen | Enabled/local-only flags, key, routing thresholds and batch sizes. |
| Policy | Versioned SQL rule/calibration configuration. |

Normal environment variables override file configuration. Reasoning also reads the configured secrets file, normally `backend/backend.env`. Public settings exclude the JEV key.

A database connection is opened for a defined request/work step. Unfinished transactions are rolled back during cleanup and the connection is closed. The implementation disables ODBC pooling to keep SQL Express connection/transaction ownership clear.

## Upload: local bytes and SQL identities

```text
POST /api/files
multipart:
  output_schema_id = MEDICAID_PROVIDER_DEMOGRAPHICS_V1
  file = Excel/CSV bytes
```

```mermaid
flowchart TD
  Receive["Receive bounded upload"] --> Validate["Check name, type, size and actual contents"]
  Validate --> Store["Store with generated internal filename;<br/>calculate whole-file hash"]
  Store --> Discover["Discover visible worksheets / CSV sheet"]
  Discover --> Insert["Insert source_files and source_sheets;<br/>parse filename context; check output LOB"]
  Insert --> Reuse["Check matching active header confirmations"]
  Reuse --> Finish["Commit upload metadata and any header reuse together"]
```

The original name is kept for display/context; it does not directly construct the storage path. A generated token is used inside the configured storage directory. Macros/encrypted/invalid workbook content and unsafe paths are rejected. Formulas are not executed.

If database persistence fails after storage succeeds, the route attempts to remove that unsuccessful stored upload. It does not call the upload a success merely because bytes reached disk.

For a duplicate confirmed file, reuse writes fresh header IDs, fingerprint, workflow pointer, confirmation and audit in the upload transaction. It does not copy mapping decisions or approval. Matching requires same bytes/name/type/output/sheet identity and agreeing usable confirmations.

## Preview, extraction and confirmation

Let `S = /api/files/{file}/sheets/{sheet}`.

| Operation | Processing | Persistent effect |
|---|---|---|
| `GET S/preview` | Read source rows; use current confirmed row if available, otherwise score likely rows. | No new extraction. |
| `POST S/extract` | Build column records from selected row; infer limited sample types/neighbors. | New extraction, headers and layout signature. |
| `POST S/workflow/confirm` | Check current extraction/row/type and expected state. | Fixed header snapshot, workflow pointer and audit. |
| `POST S/workflow/reject` | Require a reason; reject this sheet. | Rejection state; confirmation gate cleared; audit. |
| `POST S/workflow/reopen` | Require a reason; reopen this sheet. | Rejection cleared; confirmation must be valid again; audit. |

Unconfirmed preview/extraction uses `header-evidence-v3`. It combines layout scores with whole-label matches from a versioned healthcare list and active canonical names/aliases. Long source headers can also match a field phrase at the start, after common qualifiers such as Legal or Primary. Instructions and unrecognized prose remain negative evidence; length alone no longer rejects a recognized header. This reads the catalogue; it does not insert mappings or call models. Comparison keys never overwrite raw headers, line breaks, or vector occurrence numbers.

The preview returns each candidate's score, readable reasons, weighted components, and the scoring/list version. Following-record checks inspect at most three non-blank rows within the next five rows. A best score below 0.80 or a lead below 0.08 stays ambiguous. Saved confirmations retain priority. No new tables or migrations were added.

Example confirmation request:

```json
{
  "expected_revision": 1,
  "state_version": 1,
  "header_row": 3,
  "sheet_type": "DEMOGRAPHICS"
}
```

This confirms visible row 4 of H1, provided the loaded state is still current. Optional sheet type is needed when multi-sheet type cannot be inferred. The backend, not the browser, decides whether the request matches current facts.

A re-extraction creates a new H number and header IDs. Old headers are marked inactive; old mappings/confirmations remain in history. A failure rolls back the new extraction. The older `discard_mappings` compatibility flag is confirmation of re-extraction, not a request to hard-delete history.

## How page cards are assembled

```text
source_files + source_sheets
  + active source_headers and extraction revision
  + sheet_workflows confirmed/rejected state
  + header_confirmations reuse metadata
  + latest sheet_mapping_runs and calculated metrics
           ↓
GET /api/sheet-cards → UI cards
```

There is no separate card table. The same backend facts support Workspace progress and header history, while the UI shows only the controls relevant to each page.

## Starting and resuming a mapping run

```text
POST S/workflow/runs
{"expected_revision": 1}
```

Default action is `ensure`: return the existing latest run for that confirmed extraction, or create one if none exists. It avoids a fresh run for every refresh.

```mermaid
flowchart TD
  Ensure["Ensure run"] --> Gate["Require current confirmed headers"]
  Gate --> Existing{"Run already exists?"}
  Existing -->|Yes| Reuse["Return the existing run"]
  Existing -->|No| Queue["Create queued M revision<br/>one pending JSON item per header"]
  Queue --> Worker["Background task acquires shared inference-worker lock"]
  Reuse -->|"unfinished work"| Worker
  Worker --> Prepare["Read memory, source facts and compatible search index"]
  Prepare --> Classify["Reuse memory; embed misses;<br/>JEV batches then selective Qwen batches"]
  Classify --> Checkpoint["Save durable progress/results"]
  Checkpoint --> Draft["Finished run is a draft, not approval"]
```

One inference worker spans app instances through a SQL session lock. There is a queue limit of 20 queued/running jobs. The saved business transactions do not remain open for the entire external/local model call.

Requests record run configuration without keys. `rows_json` holds results per header; `config_json` holds configuration; `approved_snapshot_json` remains empty until approval.

### Checkpoints around calls

```text
1. Save which batch is starting and commit.
2. Call provider outside the business transaction.
3. Validate each header's result against its own candidates.
4. Save results or completed JEV checkpoint and commit.
5. Save a completed batch, then give the next waiting file a turn. Continue draining the queue without a browser refresh.
```

An unknown in-flight result after interruption is marked for review rather than silently repeated. Completed rows remain available. A saved JEV checkpoint can continue at Qwen without another JEV call.

Default maximums are 4 questions per JEV request and 3 unresolved headers per Qwen request. Local embeddings are batched. Each header then gets its own cosine and BM25 rankings, RRF merge and final Top-5. The [AI guide](05-ai-usage.md) shows actual prompt/response shapes.

Before accepting/staging model evidence, the backend rechecks relevant source, memory, catalogue/index freshness. During final approval it checks current evidence again. A long-running result is not permanent authority to save a stale mapping.

## Draft request: what changes and what does not

```text
PUT /api/sheet-runs/{run}
```

Illustrative request, with placeholder header ID:

```json
{
  "edit_version": 7,
  "edits": [{
    "source_header_id": "<actual source-header UUID>",
    "standardized_col_id": "medicaid.v1.provider_npi",
    "lob_target_id": "medicaid.v1.NPI",
    "no_mapping": false,
    "rule_overrides": [],
    "conflict_resolution": ""
  }]
}
```

The UI currently submits the row choices in its Save Draft request. Each entry must belong to this run's current sheet/extraction; duplicate header IDs and invalid relationships are refused. The API supports bounded edit lists up to 512 entries.

A negative edit uses null canonical/target and `no_mapping=true`. This is distinct from leaving an undecided row with no canonical and no explicit negative decision.

```text
Save Draft writes:
  sheet_mapping_runs.rows_json / edit_version / status
  mapping_draft_saved audit

Save Draft does NOT write a reviewed mapping_decisions approval
and does NOT create reviewed mapping memory merely because a draft was saved.
```

Manual corrections change the final source to Manual and retain earlier advice in provenance. User input cannot supply arbitrary trusted confidence, tier or hidden model evidence as proof.

## Selective retry: preserve the rest of the draft

`POST /api/sheet-runs/{run}/retry` receives:

```json
{"edit_version": 8, "header_ids": ["00000000-0000-0000-0000-000000000001"]}
```

The ID is a teaching placeholder. The real ID must belong to the current draft. The server checks the edit version, latest run, current confirmed headers and current catalogue. Duplicate/foreign IDs and positive settled rows are refused. An approved run must first create an editable revision.

```text
M1: A correct; B no mapping; C manually corrected
Retry B → M2: copy A/C unchanged; reset B only → normal batch worker
M1 remains; M2.config_json.retry_header_ids identifies B
M2.rows_json[B].retry_history keeps prior attempt evidence
```

No new SQL table is required. The retry appends `mapping_retry_requested` audit, uses the existing worker and rechecks memory/safety. A stale repeated request cannot create another revision or repeat paid work silently.

Both JEV and Qwen prompts now include at most three masked samples of 64 characters per header. See the [AI guide](05-ai-usage.md) for exact examples and the privacy limits. JEV state is capped at 8,000 serialized characters; groups shrink to fit. Response provenance retains validated probabilities/confidence and a numeric HTTP status when available, with no provider error body.

## Validation and whole-sheet approval

```text
GET /api/sheet-runs/{run}/validation
POST /api/sheet-runs/{run}/approve
```

Approval request:

```json
{
  "edit_version": 8,
  "reviewer": "local_user",
  "attested": true
}
```

`attested=true` means the caller confirms human review. The current prototype's reviewer text is not a complete authenticated identity system.

The backend checks:

1. This is the latest editable mapping revision with the expected edit version.
2. Headers belong to the current confirmed extraction.
3. Every current header appears exactly once with a complete positive or negative decision.
4. Current catalogue/output/target relationships and rule checks permit approval.
5. Required warning/conflict explanations are present.
6. Model/memory evidence is current enough for its claimed source.

Then it saves the whole result:

```mermaid
flowchart TD
  Checks["Approval checks pass"] --> Decisions["Create/update mapping_decisions"]
  Decisions --> Memory["Synchronize approved_mapping_memory"]
  Memory --> Snapshot["Write fixed approved snapshot and reviewer/time"]
  Snapshot --> Audit["Append decision and sheet approval audit"]
  Audit --> Commit["Commit all of this approval together"]
  Checks -->|"invalid"| Stop["Refuse approval; preserve saved state"]
```

A failure within these writes rolls the approval back. Known SQL lock codes return a clear busy/conflict response; immutable approval code 51022 asks for Edit Mapping. Other database failures return 503 and keep the saved draft. Logs contain SQLSTATE and numeric native codes only. Native SQL error 2628 later identified an explanation-length mismatch: Qwen permits 500 characters but the old decision field held 200. Migration 013 widens reasoning_summary to nvarchar(1000), preserving full 500-character Unicode explanations without changing existing row values. The existing draft can be approved again after this migration; no model rerun or seed is required. Current whole-sheet approval does not use the old UI's several per-status Save requests.

## Version conflicts and repeated requests

```text
Browser A loads edit_version 7.
Browser B saves a change → version 8.
A sends version 7 → HTTP 409; B's work remains.
```

`edit_version`, sheet mapping revision M, header revision H, per-header decision revision and catalogue version are independent counters.

Repeated ensure reuses the existing job. An exact already-completed approval replay returns its saved result rather than deliberately duplicating approval. Stale/newer evidence still needs review.

Edit Mapping creates an M2 draft from approved M1 without rewriting M1. Re-run creates a new mapping revision and can invoke providers again. Database triggers protect already-approved run rows and confirmed header snapshots from normal updates/deletes.

Creating M2 as a draft does not alone replace M1's official decision/memory view. A successful newer approval applies reviewed changes. Old immutable snapshots remain readable.

## Catalogue and output targets

```text
Chosen canonical
    ↓ canonical_columns.default_lob_target_id
Default output target
    ↓ canonical_lob_applicability
Validate that the target is allowed and active in the right output schema
```

The target is not the first arbitrary dropdown option. JEV/Qwen do not choose it. Allowed alternatives require a permitted configured relationship; V1 has one fixed default/allowed output per canonical.

Catalogue saves/imports validate records, update definitions/aliases/allowed pairs, write a new snapshot/version for real changes and append audit. An import commits as one operation. A version change makes old search indexes stale until a compatible index is prepared.

The frozen 33-pair CSV prevents silently redefining V1 outputs under already-reviewed history.

## AI discoveries and Tier 3 review

```text
Clear model map/no-mapping
  → pending staging record (deduplicated for the same pending discovery)
  → later human approval in Settings
  → active registry entry in its schema/context scope
```

This write can happen before sheet approval. It is not new approved mapping memory and not direct registry promotion by the model. Rejecting discovery keeps the review record but creates no active registry answer.

Current manual staging form omits output-schema selection. A NULL-schema record does not match V1. Seeded/AI-staged V1 knowledge carries schema context; do not describe the manual form as a complete schema-authoring tool.

## History and exports

Current Mapping History lists run revisions from `sheet_mapping_runs`, with file/sheet names and metrics. Legacy decision/audit history uses `mapping_decisions` and `audit_events` and remains in the expandable section.

Header exports read the selected confirmation snapshot. Approved mapping exports read `approved_snapshot_json`. They do not rebuild an old report from today's edited catalogue or unsaved browser state. These GET export routes append export audit, so a download is not a zero-write operation even though it does not edit a mapping.

## Current API map

All routes start with `/api`. `S` below means `/api/files/{file}/sheets/{sheet}`.

| Method/path | Purpose |
|---|---|
| `GET /health` | SQL connection status. |
| `GET /sheet-cards` | Paged output-filtered sheet progress cards. |
| `GET /files`, `POST /files` | List stored files / upload a new file. |
| `GET /files/{file}` | File and discovered sheets. |
| `GET S/preview`, `GET S/headers` | Source preview / active extracted headers. |
| `POST S/extract` | New extraction revision. |
| `GET S/workflow` | Current sheet confirmation/rejection/mapping state. |
| `POST S/workflow/confirm`, `/reject`, `/reopen` | Header workflow actions. |
| `GET S/workflow/confirmations` | Saved confirmation metadata. |
| `GET S/workflow/headers-export` | Confirmed header JSON/XLSX, with export audit. |
| `POST S/workflow/runs` | Ensure/resume or explicitly create edit/rerun revision. |
| `GET /sheet-runs`, `GET /sheet-runs/{run}` | Mapping revision history / saved run. |
| `PUT /sheet-runs/{run}` | Save draft choices/reasons. |
| `POST /sheet-runs/{run}/retry` | New revision; reset only requested unresolved/no-mapping rows. |
| `GET /sheet-runs/{run}/validation` | Current rule results or frozen approved checks. |
| `POST /sheet-runs/{run}/approve` | Whole-sheet human approval when a run still needs review. |
| `GET /sheet-runs/{run}/export` | Approved JSON/XLSX snapshot, with export audit. |
| Catalogue routes | Manage canonical definitions, aliases, targets, imports and versions. |
| `GET /output-schemas`, `GET /output-schemas/{id}` | Output choices/reference fields. |
| `GET /semantic/status`, `POST /semantic/rebuild` | Search status/health and index build. |
| `GET /reasoning/status`, `GET /policy/status` | Safe effective model/policy configuration. |
| `GET /tier3/staging`, `GET /tier3/registry` | Knowledge review lists. |
| Tier 3 staging/review/activation POST routes | Separate knowledge governance. |
| `/mapping-history` and `/audit-events` reads | Older per-decision history and audit inspection. |

### Older APIs still in the repository

`S/mapping`, `S/memory/resolve`, `S/semantic/retrieve`, `S/reason`, `S/mapping/evaluate-policy`, and saved-decision CSV/JSON export remain for compatibility. `S/reason` handles one source header. Do not mistake this for the current sheet worker's batching, and do not use legacy writes to bypass whole-sheet approval on a managed run.

Test-only policy-switch helpers are not registered by `app.main:create_app`.

## Read errors as business outcomes

| Result | Plain meaning |
|---|---|
| 201 | New record created, such as an upload. |
| 422 | Input or relationship invalid; correct the request/choice. |
| 404 | File/sheet/run not found in that scope. |
| 409 | Current state/revision/evidence differs; reload and review. |
| 413 | Upload exceeds size bound. |
| 429 | Mapping queue full; resume/wait for pending jobs. |
| 503 | Required storage/database operation unavailable. |
| HTTP success with a model needs-review result | The request was handled, but the model did not settle the mapping. |

Errors do not make model guesses into approvals. The manual dropdown remains the way to settle unresolved choices when the supporting services are unavailable.

## Source map

| Work | Code |
|---|---|
| Assemble backend | [main.py](../../backend/app/main.py) |
| Upload/preview/extract | [api/ingestion.py](../../backend/app/api/ingestion.py) |
| Current workflow APIs and reports | [api/sheet_workflow.py](../../backend/app/api/sheet_workflow.py) |
| Header states and confirmations | [services/sheet_workflow.py](../../backend/app/services/sheet_workflow.py) |
| Identical-file header reuse | [services/header_reuse.py](../../backend/app/services/header_reuse.py) |
| Run/draft/approval operations | [services/bulk_mapping.py](../../backend/app/services/bulk_mapping.py) |
| Batched worker | [services/batch_workflow.py](../../backend/app/services/batch_workflow.py) |
| Prompts/requests/retries | [reasoning/batch.py](../../backend/app/reasoning/batch.py) |
| Decision/memory transaction | [db/mapping_decisions.py](../../backend/app/db/mapping_decisions.py) and [db/memory.py](../../backend/app/db/memory.py) |

[Next: testing framework](04-testing-framework.md)

## When Qwen is slow: a total deadline and fair file turns

The local timeout is a limit on the **whole Qwen batch**, not a fresh allowance for every token or invalid-answer retry. The default is 180 seconds. If an invalid answer needs one repair attempt, it uses the time left in that same allowance. A timeout is not automatically retried.

```mermaid
sequenceDiagram
    participant Queue as Waiting files
    participant Worker as One inference worker
    participant Qwen as Local Qwen
    Worker->>Qwen: File A: one unresolved batch
    Note over Worker,Qwen: Whole-batch deadline, normally 180 seconds
    Qwen--xWorker: No complete answer before deadline
    Worker->>Queue: Save A as Needs review; close HTTP connection
    Queue->>Worker: File B gets its next turn
    Worker->>Qwen: File B: next batch
    Qwen-->>Worker: Valid final JSON
    Worker->>Queue: Save B; continue oldest waiting turn
```

**Example:** A has nine uncertain columns and B has one. After each provider batch A moves behind waiting files. A slow Qwen batch can occupy its turn until the deadline; it cannot hold the queue indefinitely. B advances without leaving its browser tab open. There is still one active inference worker, so simultaneous Qwen calls do not compete for local memory.

The deadline includes the Qwen call, and the HTTP connection closes on cancellation. The app does not start a second inference thread and leave the first running. A timed-out column stays editable; use **Retry unresolved AI** or its row's **Retry AI** only when you want another attempt. Human approval remains required. After an application interruption, a request with an unknown outcome is not silently repeated.

## Vector occurrence API and table changes

`POST /api/files/{file}/sheets/{sheet}/vector-target` receives `source_header_id`, `canonical_id`, `expected_revision`, and optionally `occurrence`. The backend checks the current saved header extraction and the vector's output scope. If the number is omitted, it reads it from the original header; ambiguous cues require review.

The backend reads `canonical_columns.field_type`, `vector_target_template`, and its default wildcard target. It looks up or creates a concrete `lob_targets` instance with `vector_canonical_id` and `vector_occurrence`. A per-slot transaction lock and unique owner/number index prevent duplicate instance records. This endpoint returns the target; Save Draft or a classification checkpoint stores the row's choice in `sheet_mapping_runs.rows_json`. It does not approve the sheet.

Runtime instances are excluded from catalogue snapshot hashes/import/export, so creating a numbered target does not change the catalogue version or stale the search index. Changes to the vector definition itself are catalogue changes. Generated instances cannot be edited as ordinary definitions, and a vector with instances cannot have its kind/template redefined in place. [See the data model](../DATA-MODEL.md).

## Saved model call API

`GET /api/sheet-runs/{run}/model-calls?provider=jev|qwen` reads actual captured calls after processing. `/model-calls/download?provider=qwen&format=txt|md` exports the same saved evidence. Running/queued runs return 409. Both reads use `Cache-Control: no-store` and never trigger inference. Completed capture rows are immutable; request IDs also let metrics count physical calls once even when several columns share a batch. A retry only inherits referenced calls from the same sheet and header revision.

## How the UI explains approval blockers

For a new run with a valid Tier 0 decision for every column, the backend confirms the exact matches before publishing the approved snapshot. This is recorded as a system action. Previously approved **No mapping** decisions can be reused. This path skips the manual review policy, including type warnings and confidence. If any column lacks an exact Tier 0 decision, the sheet still needs review. System copies do not create new entries in approved mapping memory.

The editor reads `/api/sheet-runs/{run}/validation`. Each column has rule results. A `block` prevents approval. A `review` that requires a supported reason also prevents approval until its override is saved. Other informational `review` results remain visible in Details but do not disable human whole-sheet approval.

The UI uses the same readiness calculation for the button, its reason box and the highlighted rows. Duplicate messages add the selected canonical name and the other source columns. Validation must cover the exact current header IDs and saved edit version. Editing does not quietly reuse older checks to enable approval. Retry validation only rereads the saved draft's checks; the backend still rechecks all rules when a person actually approves. No database change is needed for this explanation feature.

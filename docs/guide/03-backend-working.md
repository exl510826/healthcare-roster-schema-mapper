# 3. Backend working — requests, functions and saved data

[Guide index](README.md) · [Database and memory detail](06-terms-database-memory.md)


## Find a topic

- [3.1 What a backend request means](#31-what-a-backend-request-means)
- [3.2 Startup and application structure](#32-startup-and-application-structure)
- [3.3 Configuration and connections](#33-configuration-and-connections)
- [3.4 Upload: bytes become a stored file plus SQL metadata](#34-upload-bytes-become-a-stored-file-plus-sql-metadata)
- [3.5 Preview and header-row detection](#35-preview-and-header-row-detection)
- [3.6 Extraction: what each function contributes](#36-extraction-what-each-function-contributes)
- [3.7 Re-extraction preserves source history](#37-re-extraction-preserves-source-history)
- [3.8 Load the mapping workspace](#38-load-the-mapping-workspace)
- [3.9 Resolve memory and retrieve candidates](#39-resolve-memory-and-retrieve-candidates)
- [3.10 Derive the target deterministically](#310-derive-the-target-deterministically)
- [3.11 Save request: what the browser is allowed to submit](#311-save-request-what-the-browser-is-allowed-to-submit)
- [3.12 Save processing, in order](#312-save-processing-in-order)
- [3.13 Transactions: what rolls back together](#313-transactions-what-rolls-back-together)
- [3.14 Revision conflict: two open browsers](#314-revision-conflict-two-open-browsers)
- [3.15 Policy dry-run versus actual approval](#315-policy-dry-run-versus-actual-approval)
- [3.16 Catalogue saves and versioning](#316-catalogue-saves-and-versioning)
- [3.17 AI discovery and Tier 3 promotion writes](#317-ai-discovery-and-tier-3-promotion-writes)
- [3.18 History and export reads](#318-history-and-export-reads)
- [3.19 Complete API map](#319-complete-api-map)
- [3.20 Errors: read the outcome correctly](#320-errors-read-the-outcome-correctly)
- [3.21 Backend source map](#321-backend-source-map)

## 3.1 What a backend request means

The backend is the Python application that receives requests from the browser.

```text
UI action        HTTP request         FastAPI route        Python work
Extract Headers → POST .../extract  → ingestion.extract → parse/check/save
```

An **API endpoint** is an address plus an action. `GET` normally reads information; `POST` requests an operation; `PUT` saves a supplied update. Not every POST writes mapping data: memory resolution and policy evaluation are examples of read/dry-run operations.

An **ID** identifies an exact record. Names are for people; IDs prevent duplicate names from pointing to the wrong record.

In examples, `<file>`, `<sheet>` and `<header>` stand for real UUIDs. Short labels like `H-A` below are explanatory placeholders, not valid production UUID values.

## 3.2 Startup and application structure

[create_app](D:/Mapper/backend/app/main.py) assembles FastAPI and registers the routers.

```text
create_app
 ├── database settings / connection function
 ├── health + catalogue routes
 ├── ingestion + mapping routes
 ├── history + memory routes
 ├── semantic + reasoning routes
 ├── policy + output-schema routes
 └── upload-body limit + error handlers
```

Startup does not migrate, seed or reset the database. Those are explicit maintenance commands.

The code follows functional design: small module-level functions pass explicit data to other functions. Model/database callables can be replaced in tests. There is no application `MemoryEngine` or `Repository` class that hides the whole workflow.

### Example of the separation

```text
normalize_header(" NPI_1 ") → "npi 1"     pure text function
save_mapping_decisions(...)              database-writing operation
```

The first can be tested without SQL. The second needs careful transaction and integration checks.

## 3.3 Configuration and connections

| Configuration group | Used for | Example |
|---|---|---|
| DB settings | SQL Server, database, ODBC driver, timeout | `agent_parser` with Windows Authentication. |
| Ingestion settings | Storage and parsing limits | 50 MiB upload default; 10,000 parsed rows. |
| Semantic settings | Local embedding model/index identity | qwen3-embedding:0.6b, 1024 dimensions, Top-5. |
| Reasoning settings | JEV and local Qwen routing | Probability .80; margin .10; local Qwen tag. |
| Policy versions | Persisted rule matrix/calibration/threshold | 1% maximum false-mapping validation target. |

Normal environment variables override file values. Reasoning also reads the configured secrets file, by default `backend/backend.env`. Keys stay in backend configuration and are excluded from public settings.

[open_connection](D:/Mapper/backend/app/db/connection.py) opens a pyodbc connection, yields it to the request, ends unfinished transactions on cleanup and closes it. ODBC pooling is disabled in this implementation. A typical request gets its own connection scope; it does not reuse one shared mutable application connection.

## 3.4 Upload: bytes become a stored file plus SQL metadata

Request:

```text
POST /api/files
multipart fields:
  file = uploaded Excel/CSV bytes
  output_schema_id = MEDICAID_PROVIDER_DEMOGRAPHICS_V1
```

Flow:

```text
api.ingestion.upload
 → store_upload
     validate original filename
     generate internal filename
     stream bytes with size limit
     calculate file SHA-256
     validate file content
     list visible worksheets, or create CSV sheet entry
 → insert_source_file
     store file/sheet rows
     parse filename context
     validate selected output schema/source LOB
 → return IDs and metadata
```

### Example

```text
Original name: MEDICAID_TX_R1001_Aetna_20261020T090000.xlsx
Stored token: <generated 32-hex ID>.xlsx
Parsed context: MEDICAID / TX / R1001 / Aetna
```

The original filename is not used to construct a storage path. Path separators/control characters are rejected; stored paths must stay inside configured storage.

XLSX validation checks ZIP content, expanded-size/member limits, encryption and macros. CSV validation checks UTF-8/control data and bounded parsing. An extension alone is not enough.

If the SQL insert fails after local storage succeeds, the route attempts to remove that unsuccessful stored upload. A successful upload already writes `source_files` and `source_sheets`; it does not wait for Mapping Save.

## 3.5 Preview and header-row detection

```text
GET /api/files/<file>/sheets/<sheet>/preview?row=3
```

The requested row is zero-based: `3` means row 4 in Excel/UI.

```text
Read bounded source rows
 → score candidate header rows
 → return suggestion + scores + bounded preview
```

The detector uses cell density, text ratio, uniqueness, short text and type differences from the following row. Its thresholds determine confident versus ambiguous, not business meaning.

Example:

```text
Row 1: "Monthly submission"            mostly a title
Row 4: "NPI 1", "Prov FName", "Zip"    possible header
Row 5: "0000001000", "Example", "00501"
```

It may suggest row 4, but a person still confirms it. Preview does not persist source-header records.

Default preview shows up to 3 rows before and 5 after the selected row, capped at 30 columns and 500 characters per cell. These are bounded source previews, not an entire file download.

## 3.6 Extraction: what each function contributes

```text
POST .../extract
{"header_row": 3}
```

| Function | Work | Example |
|---|---|---|
| `read_rows` | Opens correct stored format/sheet within limits. | Reads Providers sheet. |
| `extract_headers` | Preserves physical positions and collects context. | A is NPI 1; B is Prov FName. |
| `normalize_header` | Lowercase/punctuation/spacing cleanup. | `NPI_1` → `npi 1`. |
| `infer_data_type` | Infers a primitive type from limited nonempty samples. | `00501` stays string; `42` can be integer. |
| `replace_source_headers` | Saves a new active extraction revision. | Prior headers become superseded. |
| `fingerprint_revision` | Stores deterministic structure signature. | Ordered normalized-header hash + multiset. |

Default samples: first 5 nonempty values per column, stored/displayed at at most 100 characters each. Default extraction reads at most 10,000 rows and 512 columns.

### Example source-header record

```json
{
  "source_header_id": "<real generated UUID>",
  "column_index": 0,
  "column_letter": "A",
  "raw_header": "NPI 1",
  "normalized_header": "npi 1",
  "inferred_data_type": "string",
  "sample_values": ["0000001000"],
  "neighbor_headers": {"left": null, "right": "Prov FName"}
}
```

The values are illustrative. Blank headers and duplicate text are retained as separate physical columns.

### Format-specific behavior

- Excel uses read-only openpyxl; formulas remain text and are not evaluated; external links are not retained. A special bounded-width reader handles sheets without declared dimensions.
- CSV first tokenizes a bounded prefix, preserving preambles/blank records/ragged widths, then uses Polars without treating the first row as dataframe headers.
- Source stored values are read, not Excel display formatting. A numeric cell formatted to look like `00501` may already contain only the number 501.

## 3.7 Re-extraction preserves source history

```text
Current sheet extraction revision 1
       ↓ confirmed re-extraction
Old headers: active=false; superseded timestamp
New headers: extraction revision 2; active=true
Sheet: current_extraction_revision=2
New fingerprint + re-extraction audit
```

The write happens in a transaction. A parse/write failure leaves the old active extraction intact. Old mappings still refer to their old header IDs and remain readable in History.

The legacy request flag `discard_mappings` acts as confirmation; it no longer means deleting the old mappings.

## 3.8 Load the mapping workspace

```text
GET .../mapping → get_mapping_workspace
```

It combines:

```text
current active source headers
+ current saved decisions for those headers
+ active schema-scoped canonical choices
+ active schema-scoped targets
+ default-target information
```

Saved canonical/target display names can be read from the historical catalogue snapshot so old work does not silently adopt a renamed meaning.

Example: the browser receives header A with a saved approved revision, while a new header B has no saved decision and displays Unmapped.

## 3.9 Resolve memory and retrieve candidates

```text
POST .../memory/resolve
 → resolve_sheet
 → load active reviewed evidence
 → filter to the same output schema
 → resolve_memory_mapping (Tier 0 → 1 → 2 → 3)
```

No suggestion is automatically written to `mapping_decisions`. Conflicts stop broader fallback. Pending staging is not read as Tier 3 knowledge.

```text
POST .../semantic/retrieve
 → prepare_retrieval (includes memory gates)
 → retrieve_prepared (local embeddings + cosine Top-K)
 → recheck index and extraction after inference
```

Model work is done without holding long business locks. Afterward the backend checks that catalogue/index/extraction have not changed. If they changed, old candidates are withdrawn rather than presented as current evidence.

The [AI guide](05-ai-usage.md) explains the actual model payload and mathematics.

## 3.10 Derive the target deterministically

```text
GET /api/canonical-columns/medicaid.v1.provider_npi/lob-default
 → resolve_default
```

Conceptual response:

```json
{
  "default_lob_target_id": "medicaid.v1.NPI",
  "allowed_lob_target_ids": ["medicaid.v1.NPI"],
  "lob_default_warning": null
}
```

The default is a stored canonical field, not “the first target in a list.” `validate_lob_selection` accepts a different target only with explicit human-override intent and an allowed configured relationship.

A missing/inactive/unallowed default gives a warning/error path. Generic catalogue editing can admit incomplete configuration; current mapping checks are the protection against approving unusable choices.

## 3.11 Save request: what the browser is allowed to submit

Illustrative request:

```json
{
  "decisions": [{
    "source_header_id": "<actual UUID from the workspace>",
    "standardized_col_id": "medicaid.v1.provider_npi",
    "lob_target_id": "medicaid.v1.NPI",
    "status": "approved",
    "revision_number": 1
  }]
}
```

Additional allowed intent fields include memory/semantic/AI acceptance, a signed recommendation token, explicit target override, expected policy version and supported rule overrides.

The client may not provide arbitrary `tier_used`, confidence, reasoning, review timestamp or raw provenance. Typed request validation rejects unknown/system-owned fields.

### Why intent is not proof

```text
Browser says accept_memory=true
 → server reruns memory resolution
 → verifies the proposed canonical AND target match current evidence
 → generates its own tier/reason/provenance
```

Changing the flag alone cannot manufacture a trusted Tier 0 answer.

## 3.12 Save processing, in order

```text
api.mapping.process
  verify any signed AI evidence
  retrieve current semantic evidence when required
          ↓
save_mapping_decisions
  acquire catalogue/memory/file coordination locks
  load current workspace + source/schema
  reject archived mapping saves/inactive schema
  validate header ownership, IDs and target relationship
  compare expected revision
  build final status/provenance
  evaluate current policy + validate approval
  write decision + audit + memory changes
  commit and return refreshed workspace
```

### Case A: new mapping

No decision exists, so expected revision is 0. A new decision receives a stable mapping ID and initial revision 1.

### Case B: edit a reviewed mapping

```text
Old: Approved / PROVIDER_NPI
New request changes critical choice
 → status becomes Draft
 → reviewed timestamp cleared
 → next revision saved
```

### Case C: No Mapping

Canonical and target must both be NULL. A confirmed human No Mapping is final/reviewed and can create negative approved memory.

### Case D: unchanged save

An unchanged decision does not need a fake new revision/audit event. Changes to meaningful provenance/overrides can still be governed changes even when IDs look unchanged.

## 3.13 Transactions: what rolls back together

A transaction is a group of writes that either commit together or roll back together.

```text
SAVE REQUEST
 ├── mapping_decisions write
 ├── audit_events append
 └── approved_mapping_memory synchronization
          ↓ all succeeded
        COMMIT

Any step fails → ROLLBACK this request
```

Example: audit insertion fails after updating the decision. The transaction restores the prior decision; there is no silently unrecorded approved change.

Each request has an operation ID grouping its audit events. One bulk request shares it across changed rows.

**Current UI limitation:** one Save click can send drafts in one request and individually reviewed rows in later requests. Earlier committed requests cannot be rolled back by failure of a later request. This is different from a transaction bug inside one backend request.

## 3.14 Revision conflict: two open browsers

```text
Browser A loads revision 2
Browser B loads revision 2
B saves a meaningful change → SQL revision 3
A tries to save expected revision 2
                     ↓
HTTP 409 Conflict; newer revision is preserved
```

The UI keeps A's local edits and offers reload. It must not quietly overwrite revision 3.

This prevents accidental stale edits even without a full multi-user authentication system. The prototype's actor can still be `local_user`; it is not proof of a named authenticated user.

## 3.15 Policy dry-run versus actual approval

```text
POST .../mapping/evaluate-policy
 → same authoritative proposal/evidence preparation
 → evaluate_record
 → return evaluations
 → rollback; no persistent mapping/audit/memory save
```

Before actual final approval, the backend checks again. A browser's earlier green result is not a permanent permission.

Example: target was active during dry-run, then deactivated before Save. The later request must obey current configuration.

## 3.16 Catalogue saves and versioning

```text
create/update/import
 → validate_record / parse_import
 → save_records
 → update definitions/aliases/allowed pairs
 → create_version from deterministic snapshot/hash
 → append configuration audit
 → commit
```

The entire import is validated/committed as one operation. JSON can contain an array of canonical records or a `canonical_columns` array. CSV list fields use `|`.

No-op snapshots do not create another catalogue version. A new catalogue version triggers the old semantic index to become stale. Old mapping records retain their saved catalogue version.

`validate_frozen_mapping` checks the V1 names/types/default/allowed pairs against the authoritative CSV. Renaming V1 `NPI` to a category like `Demographics` is refused.

## 3.17 AI discovery and Tier 3 promotion writes

```text
reason_header → valid clear advice
 → stage_discovery
 → pending row + audit committed before returning advice
```

Repeated identical pending discoveries update occurrence counts instead of creating unlimited copies. The identity includes header, scope/schema, positive/negative decision, canonical and final target.

Separate promotion:

```text
review_staging(approve)
 → verify pending record + active allowed mapping + schema
 → insert registry entry
 → mark staging approved / reviewer / time
 → append audit
 → commit all together
```

Rejecting staging records the decision but does not create reusable registry knowledge.

## 3.18 History and export reads

History queries current saved decisions and links their audit events. It pages narrow IDs before loading larger JSON payloads to reduce SQL Express query-memory pressure.

Filters apply to matching decisions. History export returns their audit events; the date filter is based on decision updated time, not a separate arbitrary event-date search.

Mapping export calls `export_mapping_rows` and `render_mapping_export`. It reads saved current-extraction decisions in source order, includes V1 schema/provenance fields and omits source samples. JSON keeps null values; CSV uses empty cells and escapes formula-like leading text.

## 3.19 Complete API map

For sheet operations below, `S = /api/files/{file_id}/sheets/{sheet_id}`. Braces denote route parameters. This table groups endpoints by purpose, including public API-only reads.

| Method | Address | Main work |
|---|---|---|
| GET | `/api/health` | Check SQL connection. |
| GET | `/api/canonical-columns` | Active list or managed filters. |
| POST | `/api/canonical-columns` | Create canonical. |
| GET / PUT | `/api/canonical-columns/{identifier}` | Read/update one canonical. |
| POST | `/api/canonical-columns/{identifier}/{action}` | Activate/deactivate. |
| GET | `/api/canonical-columns/{identifier}/lob-default` | Derive default/allowed targets. |
| GET / POST | `/api/lob-targets` | List/create targets. |
| GET / PUT | `/api/lob-targets/{identifier}` | Read/update target. |
| POST | `/api/lob-targets/{identifier}/{action}` | Activate/deactivate. |
| GET | `/api/catalogue/version` | Current catalogue version. |
| GET | `/api/catalogue/versions` | Version list. |
| GET | `/api/catalogue/versions/{identifier}` | Snapshot detail. |
| POST | `/api/catalogue/import` | Atomic canonical merge. |
| GET | `/api/catalogue/export` | Editable canonical/target configuration download. |
| GET / POST | `/api/files` | Recent current uploads / new upload. |
| GET | `/api/files/{file_id}` | File with sheet metadata. |
| GET | `S/preview` | Bounded rows + header suggestion. |
| POST | `S/extract` | Persist current extraction revision. |
| GET | `S/headers` | Active extracted headers. |
| GET / PUT | `S/mapping` | Load workspace / save decisions. |
| POST | `S/mapping/evaluate-policy` | Validate/evaluate without persistent save. |
| GET | `S/mapping/export` | Saved mapping CSV/JSON. |
| POST | `S/memory/resolve` | Tier 0–3 suggestions. |
| GET | `/api/tier3/{kind}` | Staging/registry filtered page. |
| POST | `/api/tier3/staging` | Manual pending candidate. |
| POST | `/api/tier3/staging/{identifier}/{action}` | Approve/reject pending knowledge. |
| POST | `/api/tier3/registry/{identifier}/{action}` | Activate/deactivate reusable entry. |
| GET | `/api/semantic/status` | Index state + local embedding health. |
| POST | `/api/semantic/rebuild` | Rebuild current vectors/index. |
| POST | `S/semantic/retrieve` | Local semantic Top-K after memory gates. |
| GET | `/api/reasoning/status` | Safe AI configuration; no paid probe. |
| POST | `S/reason` | One-header bounded advice. |
| GET | `/api/policy/status` | Current active policy visibility. |
| GET | `/api/output-schemas` | Active schemas. |
| GET | `/api/output-schemas/{identifier}` | Schema columns and rule descriptions. |
| GET | `/api/mapping-history` | Filtered/paged saved decisions. |
| GET | `/api/mapping-history/export` | Filtered audit export. |
| GET | `/api/mapping-history/{identifier}` | Decision details. |
| GET | `/api/mapping-history/{identifier}/events` | Revision timeline page. |
| GET | `/api/audit-events` | Generic audit query; no direct normal screen control. |

`action` values are constrained to the operation's activate/deactivate or approve/reject set. There is no normal hard-delete or restore-revision endpoint. The Phase 1 mock is a callable test/development boundary, not a registered inference endpoint.

## 3.20 Errors: read the outcome correctly

| Response | Example | Meaning |
|---|---|---|
| 201 | Successful upload or staging creation | A new record was created. |
| 400-family validation, usually 422 | Invalid target pair; malformed input | Correct the request/choice. |
| 404 | Wrong file/sheet/header ID | Requested record/context not found. |
| 409 | Revision, evidence or confirmed-re-extraction conflict | Refresh/review current state. |
| 413 | Upload too large | Size bound exceeded. |
| 503 | SQL/storage unavailable | Operational dependency problem. |
| 200 with unavailable/review status | Semantic/model failure handled safely | HTTP request succeeded, but no usable model answer. |

Database driver details and provider exception payloads are sanitized; they are not intended to appear as secrets/full source rows in UI errors.

## 3.21 Backend source map

| Folder/file | Responsibility |
|---|---|
| `api/` | HTTP request/response boundaries. |
| `parsing/`, `extraction/`, `normalization/`, `inference/` | Source structure and primitive context. |
| `db/` | SQL reads/writes, transactions, migrations, projections/history. |
| `services/catalogue.py`, `services/audit.py`, `services/mapping_export.py` | Pure validation/snapshots/export helpers. |
| `validation/` | Typed request contracts and mapping state rules. |
| `memory/` | Fingerprints, context keys, deterministic tiers, maintenance command. |
| `semantic/` | Documents, vectors, index/search/evaluation. |
| `reasoning/` | JEV/Qwen boundaries, routing, signed evidence, staging/evaluation. |
| `policy/` | Guardrails, calibration, versions, approval validation/evaluation. |
| `output_schema/` | V1 catalogue/manifest and value helper. |
| `certification/` | Synthetic demo reset/certification; not ordinary request startup. |

Start with [api/mapping.py](D:/Mapper/backend/app/api/mapping.py) → [db/mapping_decisions.py](D:/Mapper/backend/app/db/mapping_decisions.py) to follow a real save. Follow [api/ingestion.py](D:/Mapper/backend/app/api/ingestion.py) for a file.

[Next: testing layers and examples](04-testing-framework.md)

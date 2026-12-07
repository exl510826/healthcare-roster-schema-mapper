# Agent-Mapper repository reference

Source review dated 3 December 2026. This reference describes the checked-out implementation, the design history that explains it, and the checks available to verify it. Runtime behavior and historical test results have different evidence levels. This review did not start services, inspect a live database, invoke providers, or rerun certification.

## 1. Product and vocabulary

Agent-Mapper is a Windows-oriented, local-first operator workspace for turning inconsistent healthcare roster headers into approved, reusable mapping decisions. It accepts Excel workbooks and CSVs, preserves sheet and column identity, and exports a report of the decided column connections. Full roster transformation, enterprise authentication, cloud deployment, downstream production writes, and additional AI phases are outside the current project scope.

| Concept | Example | Role |
|---|---|---|
| Raw header | Rendering NPI | Original source spelling, retained for review and provenance |
| Normalized header | rendering npi | Comparison key for matching |
| Canonical field | PROVIDER_NPI | Business meaning within the selected catalogue scope |
| LOB target | NPI | Exact output column for current Medicaid schemas |
| Source LOB | MEDICAID | Business context from the source |
| Domain | Provider identifier domain | Catalogue grouping and meaning metadata |
| Output schema | MEDICAID_PROVIDER_DEMOGRAPHICS_V1 | Version of the output contract attached to the upload |
| Catalogue version | Version snapshot ID | Record of the canonical configuration used by a decision or index |
| NO_VALID_MAPPING | Internal vendor note | Explicit reviewed decision with no canonical or output target |
| Confidence | Provider or policy score | Evidence used in routing and review |
| Reasoning summary | Approved exact structure reused | Concise evidence and provenance |

Legacy rows can carry broad LOB category targets. Treat their stored meaning as historical. Canonical names, target names and stable IDs are distinct. New V1 mappings select a canonical and derive its single configured target deterministically. V2 and later scopes also support vector occurrences.

## 2. Architecture and repository layout

~~~mermaid
flowchart LR
    Operator --> React["React / TypeScript / Vite"]
    React --> API["FastAPI /api"]
    API --> Uploads["Local file storage"]
    API --> SQL["SQL Server / agent_mapper"]
    API --> Ollama["Ollama embeddings and Qwen"]
    API --> JEV["Optional hosted JEV"]
    SQL --> Export["Approved mapping snapshot"]
~~~

- **ui/** contains a React functional-component app with Bootstrap and Yantramanav. Vite serves on loopback and proxies /api to MAPPER_BACKEND_URL or http://127.0.0.1:8000. Vitest uses jsdom and Testing Library. Playwright has separate configurations for phased and post-deployment workflows.
- **backend/** contains the Python 3.12+ FastAPI app, uv lockfile, SQL migrations, synthetic fixtures, pytest tests, operational commands, and hybrid retrieval experiments. openpyxl/defusedxml support workbook parsing, Polars supports CSV parsing, pyodbc talks to SQL Server, and NumPy and Ollama support retrieval.
- **backend/app/main.py** composes router factories. Its injectable settings, connection factory, embedding callable and individual/batch reasoning callables provide functional dependency injection. A per-app secret is used by evidence handling. Startup installs ingestion errors and an upload-body limiter.
- **backend/app/db/** contains parameterized SQL and transaction-oriented functions. **services/** coordinates workflow and persistence. **parsing/**, **extraction/**, **normalization/** and **inference/** handle source structure. **memory/**, **semantic/**, **reasoning/** and **policy/** implement different stages. **output_schema/** owns versioned output definitions and transformation-rule metadata.
- **scripts/** contains PowerShell runtime and test launchers and the synthetic fixture generator. **backend/scripts/** contains guarded reset and certification entry points. **specs/** contains Phases 1–10, the frozen V1 CSV and post-deployment change records. **docs/** includes dated guides and offline HTML walkthroughs. **outputs/** contains authored workbooks, experiment results and presentation assets.
- Application code favors module functions, typed dictionaries, callables and hooks. The UI and backend are separate top-level applications and use independent dependency workflows.

## 3. Operator workflow and UI

| Navigation | Component | Main behavior |
|---|---|---|
| Process a File | ProcessFile | Select the active output format, upload and open header review |
| Review Headers | SheetWorkList / HeaderDetection / HeaderRowPreview | Choose a sheet and header row, compare scoring evidence, extract, confirm or reject |
| Map Columns | SheetWorkList / ManualMappingPage / BulkMappingReview | Start, resume, edit or rerun sheet work, inspect candidates, save draft, validate and approve |
| File Lifecycle | FileLifecycle | Inspect derived sheet stages and navigate to the current action |
| Header History | HeaderDetectionHistory | Reopen confirmations and download header reports |
| Past Mappings | SheetMappingHistory | Inspect revisions and export approved snapshots |
| Standard Columns | CatalogueManagement / OutputVersionManager | Manage definitions, linked targets, import/export and output version selection |
| Tier 3 Review | MemoryRegistry | Review separately staged global knowledge, move an approved entry back to staging and export staging CSV |
| System Information | SemanticSettings / ReasoningSettings / PolicySettings | Inspect runtime readiness, rebuild index and view review policy |

App.tsx registers the hash-based views. workspaceRoutes.ts builds revision-aware links and useMappingNavigation.ts handles navigation and dirty state. API clients are grouped by feature. useApi.ts manages loading/error/retry for reads. mappingState.ts contains pure row transitions used in the manual flow. ApprovalExplanation.tsx explains blocked approval, while ModelCallsDialog.tsx surfaces saved request and response evidence. AutoApprovalNotifications.tsx surfaces automatic approvals.

### Upload, inspection and confirmation

1. The upload request is multipart and binds a schema to the file. The parser validates supported type and content within configured limits. Bytes go to an internally generated local path and receive a whole-file hash. SQL stores metadata and discovered sheets. Upload persistence failures trigger an attempt to remove the unsuccessful stored file.
2. A compatible identical upload can reuse confirmed headers. Matching uses file bytes, original name, file type, output scope and sheet identity, and compatible existing confirmations. Reuse creates fresh upload/header identities and confirmation evidence. Approval still goes through the mapping workflow.
3. Filename parsing expects LOB_STATE_ROSTERID_PROVIDER_YYYYMMDDTHHMMSS.xlsx or .csv with exactly five underscore-separated parts. State must be two letters, LOB and roster accept alphanumeric/hyphen, and the date must parse. Ambiguity leaves the context invalid. Case-folded LOB, state, roster and provider form the roster-context key.
4. Preview provides row evidence. Internally the selected row is zero-indexed and the UI presents one-based row labels. Extraction preserves raw labels,  positional identities, bounded samples, inferred data type and neighbors. Duplicate headers retain separate positions. Header detection supports long descriptive labels whose opening phrase identifies a known field.
5. Extract creates or updates extraction state. Save Header confirms a specific extraction and writes a fixed snapshot and audit record. Reject and reopen require a reason. Re-extraction can create a new revision while earlier confirmations and approved mapping snapshots remain available.

### Header scoring details

header-evidence-v3 caps the weighted score to 0–1. The evidence inputs are filled cells (+0.20), text (+0.10), uniqueness (+0.05), label style (+0.10), known labels (+0.30), following records (+0.15), value transition (+0.10), data-like cells (−0.20) and sentences/formulas (−0.20). Each coefficient is multiplied by its measured feature. Following-record evidence examines up to three nonempty rows within the next five rows. Confident selection requires score ≥0.80 and lead ≥0.08. The response gives candidate scores, explanations, contribution weights and scoring/list identities. Confirmed choices have priority in preview. Catalogue labels and aliases are read alongside a versioned healthcare vocabulary. [Scorer](backend/app/extraction/header_row.py)

### Sheet runs, review and persistence

A mapping run is scoped to a confirmed sheet extraction and a mapping revision. Run JSON retains per-header proposals, processing checkpoints, evidence and errors. The operator can keep mapping manually when inference is unavailable. Selected unresolved rows can be retried. Draft saves use an edit version to reject stale writes. A rerun can refresh evidence against current catalogue/index versions. An edit of approved work creates a separate revision. SQL application locks coordinate catalogue, sheet, memory and inference operations. Background processing lives in the application and records SQL checkpoints.

A dropdown change edits browser state. Save Draft persists the proposed changes. Approval validates the saved run and requires a decision for each current header exactly once. An explicitly chosen no-mapping is a decision. Unresolved rows, processing errors, stale versions, hard guardrails and unresolved overrideable warnings can block approval. The approval transaction publishes decisions, provenance, applicable reusable memory, audit and the fixed approved snapshot. An exact replay of an already-approved version returns the existing result. The approval label refers to the current sheet even where the UI says Approve File Mapping. Approved reports use the immutable snapshot. The sheet workflow offers XLSX/JSON, while earlier mapping/history APIs also expose CSV/JSON. Export GET requests can write audit.

### Exact Tier 0 auto-approval

The current sheet workflow adds a narrow automatic publication path. Every row must be done, draft, and an exact Tier 0 decision, with complete mapped IDs or an explicit prior no-mapping. Errors, memory conflicts, user corrections and rule overrides disqualify the run. Under publication locks the service checks the current catalogue, resolves the memory again, and requires the same decision kind, canonical and target. It records automatic_tier_0 and system approval provenance. The path skips the manual review policy evaluation, including sample-type checks. It still checks current header coverage and decision persistence invariants. If exact reuse no longer qualifies, the run can remain a draft. Tier 1–3 and model suggestions go through human review. [Publication implementation](backend/app/services/bulk_mapping.py)

## 4. Mapping pipeline

| Stage | Mechanism | Meaning of a hit |
|---|---|---|
| Tier 0 | SHA-256 over ordered [column index, normalized header] pairs, with current context/scope and row position | Reuse an exact approved structure decision if applicable and agreeing |
| Tier 1 | Same roster-context key plus approved normalized-header evidence | Context-specific prior decision |
| Tier 2 | Count-sensitive multiset Jaccard overlap, minimum 0.85 by default | Prior decision from a sufficiently similar eligible structure |
| Tier 3 | Reviewed registry keyed by normalized-header hash, with current catalogue/scope checks | Shared approved alias knowledge |
| Retrieval | Schema-scoped BM25 + header-only cosine + reciprocal rank fusion | Ranked eligible canonical candidates |
| JEV → Qwen | Bounded choice or abstention with limited source context | Draft recommendation with evidence |
| Policy and review | Deterministic guardrails plus operator attestation | Persisted result eligible for later reuse |

Multiset Jaccard is sum of per-key minima divided by sum of per-key maxima. Exact fingerprints include order and position. Blank names are excluded from the multiset. Conflicting eligible decisions are surfaced for review. Memory checks selection validity against the current catalogue and output scope. Only approved outcomes enter reusable memory. Tier 3 approval is a separate governance action. Migration 019 enforces a unique registry header hash, archives supersession evidence in audit, and returns affected staging entries to pending where appropriate. [Resolver](backend/app/memory/resolver.py) · [Registry persistence](backend/app/db/tier3.py)

### Candidate retrieval

The production query is the fixed instruction plus the raw header, with normalized header as fallback. The query identity is v3-header-rrf10. Catalogue documents incorporate canonical name, domain, definition, description, datatype, aliases and abbreviations. The local embedding model defaults to qwen3-embedding:0.6b, revision ac6da0dfba84, dimension 1024. Stored canonical vectors carry catalogue and index identity. Source query vectors are transient. Index incompatibility or staleness requires an explicit rebuild.

BM25 scores word evidence in an in-memory index over the scoped catalogue. Cosine ranks the header embedding against stored vectors. Each branch contributes up to ten ranked candidates. RRF adds 1/(60 + rank) for each contributing branch and uses canonical ID as a stable tie-breaker. The final shortlist defaults to five. Provenance keeps individual ranks and scores, RRF score, branch contribution flags, window and ranking method. Similarity and ranking scores do not express model confidence. [Hybrid scorer](backend/app/semantic/hybrid.py) · [Index](backend/app/semantic/index.py)

### Bounded reasoning and observability

JEV is optional and hosted. LOCAL_ONLY=true disables it even when JEV_ENABLED=true. The batched flow defaults to four independent JEV questions per request and up to three unresolved rows per Qwen batch. JEV escalation defaults are confidence 0.80 and margin 0.10. Local Qwen defaults to qwen3:8b with temperature zero, a 180-second batch deadline and one repair retry within that deadline. Prompt construction uses candidate definitions plus bounded context and masked samples. The providers choose only from supplied canonical IDs or abstain. Output-target derivation happens afterward. Invalid output, failures and abstentions are represented in processing evidence and can be reviewed manually. Stored capture projections include whitelisted provider input/output evidence, lifecycle details, retry information and row-level attribution. [Batch orchestration](backend/app/services/batch_workflow.py) · [Reasoning](backend/app/reasoning) · [Captures](backend/app/services/model_calls.py)

### Deterministic governance

Policy versions capture rules and thresholds. Approval checks current applicability, target pair validity, expected data type/value evidence, duplicate mappings and business rules. Repeating vector canonicals may use different concrete targets. Reusing the same occurrence can conflict. Overrideable checks include duplicate canonical, negative keywords and alternative LOB target where permitted by policy. An override records a reason and underlying rule evidence. Hard blocks remain authoritative. The Phase 9 confidence-based bulk eligibility gate remains disabled pending labelled calibration against the 1% false-mapping target. The whole-sheet manual attestation and exact Tier 0 path are separate from that gate. [Policy rules](backend/app/policy/rules.py)

## 5. Output and catalogue mechanics

- **V1** freezes 33 canonical-to-target pairs. The CSV in specs is authoritative. Domain and datatype are separate from target naming. NPI, ZIP and ID fields use string semantics to preserve leading zeros when present in source text. Structural edits require a new schema version.
- **V2** has 43 field definitions, including 41 scalar and two vector definitions. Specialty and Language repeat with wildcard templates such as Specialty_* and Provider_language_*. Primary/first, secondary/second and tertiary/third map to 1/2/3. Additional/addl defaults to 3 if no explicit occurrence is found. Conflicting or missing numbers prompt review. Occurrences use the positive SQL bigint range. The service derives a stable hash ID from canonical and occurrence, locks that identity, and materializes or reuses the concrete target.
- **V2 amendments** include billing address fields, the directory print indicator, age restrictions, TIN and PROVIDER_TYPE. Existing IDs such as medicaid.v2.TaxID remain linked to the renamed labels. The next migration clarifies service-address meaning and aliases separately from billing.
- **Imported versions** use a UTF-8 CSV up to 5 MiB or 5,000 definitions. Required columns are standardized_col_name, lob_target, data_type and domain. Optional fields are description, aliases (pipe-separated), and field_type. Validation checks unique standard and target names and vector syntax. Identical content hashes are rejected. Import creates a new inactive Medicaid version with row-derived IDs, target links, value rules, a catalogue snapshot and audit. Activation is transactional and new uploads use the chosen format. Existing files keep their schema. Catalogue edits require index rebuild. Activation by itself does not change embeddings.
- **Transformation rules** are field configuration and validation metadata. The application exports mapping reports rather than executing a roster-wide transformation.

## 6. Storage relationships

The database is SQL Server using Windows trusted authentication and pyodbc. The configured server/database are environment settings. Application tables live in agent_mapper. The migration ledger belongs to the same schema. Migration scripts run forward against an existing database.

| Table family | Tables and primary relationships |
|---|---|
| Source | source_files → source_sheets → source_headers. A file carries output schema, hash, storage identity and parsed context. A sheet tracks extraction revision. Headers carry extraction revision and source position. |
| Sheet lifecycle | sheet_workflows points to state for a sheet. header_confirmations records fixed header snapshots. sheet_mapping_runs holds bound extraction/catalogue/policy/index configuration, edit version, per-header draft JSON and approved snapshot. |
| Catalogue | canonical_columns and lob_targets are joined by canonical_lob_applicability. canonical_aliases belongs to the canonical. catalogue_versions snapshots the configuration used by decisions and indexes. |
| Output | output_schemas scopes targets and source uploads. canonical_transformation_rules belongs to canonical definitions. Concrete vector targets point back to vector canonicals. |
| Decisions and audit | mapping_decisions refers to a source header, optional canonical/target and catalogue version. audit_events records operation/entity IDs and before/after/metadata JSON, including revision provenance. |
| Memory | structure_fingerprints attaches normalized structure evidence to sheet revisions. approved_mapping_memory links reviewed outcomes to source/structure context. tier3_mapping_staging records discoveries and review state. tier3_mapping_registry is published reusable alias knowledge. |
| Inference | semantic_index_versions records build identity/status. canonical_embeddings stores catalogue vectors for an index. model_call_captures belongs to a sheet run and tracks projected provider evidence. |
| Governance and migrations | mapping_policy_versions records rule/policy versions. The migration ledger tracks applied SQL changes. |

SQL foreign keys govern relational IDs. Snapshot JSON carries additional application-level IDs and evidence, including recommendations, vector occurrence provenance and policy results. An approved snapshot captures the data needed for historical reporting after live names or configuration change. [Detailed data model](docs/DATA-MODEL.md)

## 7. Running and verifying locally

- Provision Python via uv and install from backend/uv.lock with **uv sync --locked --python 3.12**. Install the UI from ui/package-lock.json with **npm.cmd ci**. Configure the existing database using backend/.env.example. The supplied development environment uses ASHWATHAMA\SQLEXPRESS, agent_parser, the ODBC Driver 17 and Windows Authentication.
- From backend, run **uv run --locked python -m app.db.migrate migrate** to apply the forward migrations. From the repository root use **scripts/start-local.ps1**. The UI is at http://127.0.0.1:5173, health at http://127.0.0.1:8000/api/health and API docs at http://127.0.0.1:8000/docs. App startup is separate from migration, reset, and index rebuild.
- For local suggestions run Ollama and install the configured embedding and Qwen models. From backend use **uv run --locked python -m app.semantic.commands rebuild-semantic-index**. Degraded/manual workflows are available when providers are absent. Hosted inference additionally requires opt-in environment settings and a Typesafe key in backend/backend.env or the environment.
- Default ingestion bounds include 50 MB upload, 250 MB XLSX uncompressed size, 10,000 parse rows, 512 columns, 25 header scan rows, 30 preview columns, five samples per column and 100 characters per sample. These are runtime limits, distinct from workbook size and theoretical catalogue capacity. [Settings template](backend/.env.example)
- Routine checks are backend **uv run --locked pytest**, UI **npm.cmd test** and **npm.cmd run build**. SQL integration is opt-in with RUN_SQL_INTEGRATION=1 and the isolated agent_parser_cr001_test database. Browser configs cover smoke, ingestion, mapping, history, semantic, reasoning, policy, Phase 10 and post-deployment changes. Playwright, SQL tests and certification that mutate SQL must run sequentially.
- Use the guarded backend reset/certification scripts for synthetic exercises. Keep LOCAL_ONLY=true for mandatory certification, use the approved fixture manifest, preserve existing audit and migrations, and keep semantic holdout aliases out of reusable seeds. certify_tiers.py checks tier evidence. certify_agent_mapper.py covers frozen catalogue, tiers, fallback, policy, privacy and timing and writes JSON/Markdown reports. Optional unconfigured models can be skipped. [Testing guide](docs/guide/04-testing-framework.md)

## 8. Evidence, constraints and maintenance notes

- Phase 1 established the app and SQL foundation. Phase 2 added parsing and extraction. Phase 3 added manual mapping. Phase 4 added managed/versioned catalogue. Phase 5 added governed history. Phase 6 introduced memory tiers. Phase 7 added retrieval/evaluation. Phase 8 introduced bounded reasoning and staging. Phase 9 added deterministic policy. Phase 10 froze the V1 output semantics and established certification. Post-deployment changes implemented sheet-centric runs, captures, vectors, hybrid search, V2 amendments and output lifecycle governance.
- Historical Phase 10 guidance refers to query version v2-source-priority. Production semantic configuration uses v3-header-rrf10. Earlier review descriptions predate the narrow all-Tier-0 automatic path. Use current source and applicable post-deployment changes to interpret these differences.
- A dated hybrid experiment reports matching 134 saved rankings and 117/118 Top-5, 105/118 Top-1 across authored positive examples. Those numbers describe retrieval on dated synthetic cases. They do not establish live decision accuracy, privacy certification, or calibration against production traffic. [Hybrid evidence](docs/guide/09-hybrid-candidate-search.md)
- Local-first still includes sensitive local uploads, extracted samples, saved snapshots, and observability records. The upload parser bounds file and decompression work, does not execute Excel formulas/macros and does not send full files to hosted providers. Validate handling of local storage, SQL permissions and optional provider opt-in in the actual environment.
- Backend hosted-provider readiness, local model availability, SQL configuration and index readiness can fail independently. Inspect service status before attributing a missing suggestion to retrieval quality. Review saved provenance to distinguish historical evidence from current settings.
- Source checkout is sufficient to map code and intended invariants. Live database contents, the installed migration/index version, runtime latency and current branch test results remain unverified in this documentation review.


## 9. HTTP route inventory

All routes below are declared in the FastAPI router modules. Suffixes in braces are path parameters. Catalogue registration produces a canonical and a LOB variant. Query parameters and request bodies are defined in the linked modules.

| Method | Path | Handler |
|---|---|---|
| GET | `/api/canonical-columns/{identifier}/lob-default` | [lob_default](backend/app/api/catalogue.py#L35) |
| GET | `/api/catalogue/version` | [current](backend/app/api/catalogue.py#L43) |
| GET | `/api/catalogue/versions` | [history](backend/app/api/catalogue.py#L48) |
| GET | `/api/catalogue/versions/{identifier}` | [version_detail](backend/app/api/catalogue.py#L53) |
| POST | `/api/catalogue/import` | [import_catalogue](backend/app/api/catalogue.py#L61) |
| GET | `/api/catalogue/export` | [export_catalogue](backend/app/api/catalogue.py#L80) |
| GET | `/api/canonical-columns/{identifier}` | [detail](backend/app/api/catalogue.py#L122) |
| GET | `/api/lob-targets/{identifier}` | [detail](backend/app/api/catalogue.py#L122) |
| POST | `/api/canonical-columns` | [create](backend/app/api/catalogue.py#L127) |
| POST | `/api/lob-targets` | [create](backend/app/api/catalogue.py#L127) |
| PUT | `/api/canonical-columns/{identifier}` | [update](backend/app/api/catalogue.py#L150) |
| PUT | `/api/lob-targets/{identifier}` | [update](backend/app/api/catalogue.py#L150) |
| POST | `/api/canonical-columns/{identifier}/{action}` | [activate](backend/app/api/catalogue.py#L168) |
| POST | `/api/lob-targets/{identifier}/{action}` | [activate](backend/app/api/catalogue.py#L168) |
| GET | `/api/mapping-history` | [history](backend/app/api/history.py#L48) |
| GET | `/api/mapping-history/export` | [export](backend/app/api/history.py#L57) |
| GET | `/api/mapping-history/{identifier}` | [detail](backend/app/api/history.py#L102) |
| GET | `/api/mapping-history/{identifier}/events` | [events](backend/app/api/history.py#L107) |
| GET | `/api/audit-events` | [audit](backend/app/api/history.py#L117) |
| POST | `/api/files` | [upload](backend/app/api/ingestion.py#L48) |
| GET | `/api/files` | [stored_files](backend/app/api/ingestion.py#L71) |
| GET | `/api/files/{file_id}` | [file_details](backend/app/api/ingestion.py#L80) |
| GET | `/api/files/{file_id}/sheets/{sheet_id}/preview` | [preview](backend/app/api/ingestion.py#L85) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/extract` | [extract](backend/app/api/ingestion.py#L129) |
| GET | `/api/files/{file_id}/sheets/{sheet_id}/headers` | [headers](backend/app/api/ingestion.py#L169) |
| GET | `/api/files/{file_id}/sheets/{sheet_id}/mapping` | [workspace](backend/app/api/mapping.py#L22) |
| PUT | `/api/files/{file_id}/sheets/{sheet_id}/mapping` | [save](backend/app/api/mapping.py#L29) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/mapping/evaluate-policy` | [evaluate](backend/app/api/mapping.py#L45) |
| GET | `/api/files/{file_id}/sheets/{sheet_id}/mapping/export` | [export](backend/app/api/mapping.py#L124) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/memory/resolve` | [resolve](backend/app/api/memory.py#L30) |
| GET | `/api/tier3/{kind}` | [entries](backend/app/api/memory.py#L35) |
| GET | `/api/tier3/staging/export` | [export_staging](backend/app/api/memory.py#L64) |
| POST | `/api/tier3/staging` | [stage](backend/app/api/memory.py#L81) |
| POST | `/api/tier3/staging/{identifier}/{action}` | [review](backend/app/api/memory.py#L86) |
| POST | `/api/tier3/registry/{identifier}/{action}` | [activate](backend/app/api/memory.py#L91) |
| GET | `/api/output-schemas` | [schemas](backend/app/api/output_schema.py#L13) |
| POST | `/api/output-schemas/import` | [import_version](backend/app/api/output_schema.py#L18) |
| POST | `/api/output-schemas/{identifier}/activate` | [activate](backend/app/api/output_schema.py#L27) |
| GET | `/api/output-schemas/{identifier}` | [details](backend/app/api/output_schema.py#L34) |
| GET | `/api/policy/status` | [status](backend/app/api/policy.py#L10) |
| GET | `/api/reasoning/status` | [status](backend/app/api/reasoning.py#L21) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/reason` | [reason](backend/app/api/reasoning.py#L30) |
| GET | `/api/health` | [health](backend/app/api/routes.py#L22) |
| GET | `/api/canonical-columns` | [canonical_columns](backend/app/api/routes.py#L47) |
| GET | `/api/lob-targets` | [lob_targets](backend/app/api/routes.py#L64) |
| GET | `/api/semantic/status` | [status](backend/app/api/semantic.py#L19) |
| POST | `/api/semantic/rebuild` | [rebuild](backend/app/api/semantic.py#L32) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/semantic/retrieve` | [retrieve](backend/app/api/semantic.py#L36) |
| GET | `/api/sheet-cards` | [cards](backend/app/api/sheet_workflow.py#L191) |
| GET | `/api/files/{file_id}/sheets/{sheet_id}/workflow` | [state](backend/app/api/sheet_workflow.py#L205) |
| GET | `/api/files/{file_id}/sheets/{sheet_id}/workflow/headers-export` | [headers_export](backend/app/api/sheet_workflow.py#L211) |
| GET | `/api/files/{file_id}/sheets/{sheet_id}/workflow/confirmations` | [confirmations](backend/app/api/sheet_workflow.py#L240) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/workflow/runs` | [start](backend/app/api/sheet_workflow.py#L252) |
| GET | `/api/sheet-runs` | [history](backend/app/api/sheet_workflow.py#L276) |
| GET | `/api/sheet-runs/auto-approvals` | [recent_auto_approvals](backend/app/api/sheet_workflow.py#L309) |
| GET | `/api/sheet-runs/{run_id}` | [result](backend/app/api/sheet_workflow.py#L329) |
| GET | `/api/sheet-runs/{run_id}/model-calls` | [model_calls](backend/app/api/sheet_workflow.py#L334) |
| GET | `/api/sheet-runs/{run_id}/model-calls/download` | [model_calls_download](backend/app/api/sheet_workflow.py#L340) |
| GET | `/api/sheet-runs/{run_id}/validation` | [validate](backend/app/api/sheet_workflow.py#L356) |
| PUT | `/api/sheet-runs/{run_id}` | [draft](backend/app/api/sheet_workflow.py#L365) |
| POST | `/api/sheet-runs/{run_id}/retry` | [retry](backend/app/api/sheet_workflow.py#L370) |
| POST | `/api/sheet-runs/{run_id}/approve` | [approve](backend/app/api/sheet_workflow.py#L382) |
| GET | `/api/sheet-runs/{run_id}/export` | [mapping_export](backend/app/api/sheet_workflow.py#L391) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/workflow/{action}` | [headers_action](backend/app/api/sheet_workflow.py#L413) |
| POST | `/api/files/{file_id}/sheets/{sheet_id}/vector-target` | [vector_target](backend/app/api/sheet_workflow.py#L423) |

## 10. Forward migration ledger

| Migration | Purpose |
|---|---|
| [001_catalogues](backend/migrations/001_catalogues.sql) | Canonical and LOB target foundation. |
| [002_source_structure](backend/migrations/002_source_structure.sql) | Uploaded files, sheets and positional headers. |
| [003_mapping_decisions](backend/migrations/003_mapping_decisions.sql) | Manual mapping decisions and relational selection constraints. |
| [004_managed_catalogue](backend/migrations/004_managed_catalogue.sql) | Managed definitions, aliases, allowable pairs and catalogue snapshots. |
| [005_governed_history](backend/migrations/005_governed_history.sql) | Extraction/decision revisions and append-oriented audit. |
| [006_mapping_memory](backend/migrations/006_mapping_memory.sql) | Context, fingerprints, approved memory, staging and published registry. |
| [007_history_memory_indexes](backend/migrations/007_history_memory_indexes.sql) | History and memory lookup indexes. |
| [008_semantic_retrieval](backend/migrations/008_semantic_retrieval.sql) | Versioned semantic indexes and canonical vector storage. |
| [009_phase8_reasoning](backend/migrations/009_phase8_reasoning.sql) | Default targets, reasoning tier and staging evidence. |
| [010_mapping_policy](backend/migrations/010_mapping_policy.sql) | Versioned mapping policy and audit coverage. |
| [011_medicaid_output_schema](backend/migrations/011_medicaid_output_schema.sql) | Versioned output schemas, target metadata and value rules. |
| [012_sheet_mapping_workflow](backend/migrations/012_sheet_mapping_workflow.sql) | Sheet workflow state, header confirmations and mapping runs. |
| [013_mapping_reasoning_summary_capacity](backend/migrations/013_mapping_reasoning_summary_capacity.sql) | Larger persisted reasoning summaries. |
| [014_model_call_captures](backend/migrations/014_model_call_captures.sql) | Model-call capture linked to mapping runs. |
| [015_vector_fields](backend/migrations/015_vector_fields.sql) | Scalar/vector definitions and occurrence metadata. |
| [016_hybrid_retrieval](backend/migrations/016_hybrid_retrieval.sql) | Hybrid retrieval business meanings and catalogue update. |
| [017_medicaid_v2_amendments](backend/migrations/017_medicaid_v2_amendments.sql) | V2 AMENDMENTS including billing, directory and age. |
| [018_medicaid_v2_address_context](backend/migrations/018_medicaid_v2_address_context.sql) | V2 service-address context and clearer distinctions. |
| [019_output_version_and_registry](backend/migrations/019_output_version_and_registry.sql) | Single selected output schema and one registry record per header hash. |

## 11. Frozen V1 mapping pairs

[Authoritative CSV](specs/medicaid-provider-demographics-v1.csv)

| Standardized column | Exact target | Datatype | Domain |
|---|---|---|---|
| PROVIDER_NPI | NPI | string | Provider Identifier |
| PROVIDER_MEDICAID_ID | MedicaidProviderID | string | Provider Identifier |
| PROVIDER_ENTITY_TYPE | ProviderType | string | Provider Demographics |
| PROVIDER_FIRST_NAME | FirstName | string | Provider Demographics |
| PROVIDER_MIDDLE_NAME | MiddleName | string | Provider Demographics |
| PROVIDER_LAST_NAME | LastName | string | Provider Demographics |
| PROVIDER_NAME_PREFIX | NamePrefix | string | Provider Demographics |
| PROVIDER_NAME_SUFFIX | NameSuffix | string | Provider Demographics |
| PROVIDER_CREDENTIALS | Credentials | string | Provider Demographics |
| PROVIDER_ORGANIZATION_NAME | OrganizationName | string | Provider Demographics |
| PROVIDER_LEGAL_NAME | LegalName | string | Provider Demographics |
| PROVIDER_DBA_NAME | DBAName | string | Provider Demographics |
| PROVIDER_TAX_ID | TaxID | string | Provider Identifier |
| PROVIDER_SEX | Gender | string | Provider Demographics |
| PROVIDER_DATE_OF_BIRTH | DateOfBirth | date | Provider Demographics |
| PROVIDER_TAXONOMY_CODE | TaxonomyCode | string | Provider Classification |
| PROVIDER_SPECIALTY | Specialty | string | Provider Classification |
| ACCEPTING_NEW_PATIENTS_INDICATOR | AcceptingNewPatients | boolean | Provider Network |
| PROVIDER_LOCATION_ID | LocationID | string | Provider Location |
| PROVIDER_ADDRESS_TYPE | AddressType | string | Provider Location |
| PROVIDER_ADDRESS_LINE_1 | AddressLine1 | string | Provider Location |
| PROVIDER_ADDRESS_LINE_2 | AddressLine2 | string | Provider Location |
| PROVIDER_CITY | City | string | Provider Location |
| PROVIDER_STATE | State | string | Provider Location |
| PROVIDER_ZIP_CODE | ZipCode | string | Provider Location |
| PROVIDER_COUNTY_CODE | CountyCode | string | Provider Location |
| PROVIDER_PHONE_NUMBER | Phone | string | Provider Contact |
| PROVIDER_FAX_NUMBER | Fax | string | Provider Contact |
| PROVIDER_EMAIL_ADDRESS | Email | string | Provider Contact |
| PROVIDER_MEDICAID_EFFECTIVE_DATE | MedicaidEffectiveDate | date | Medicaid Enrollment |
| PROVIDER_MEDICAID_END_DATE | MedicaidEndDate | date | Medicaid Enrollment |
| PROVIDER_MEDICAID_ENROLLMENT_STATUS | EnrollmentStatus | string | Medicaid Enrollment |
| PROVIDER_ENROLLMENT_APPLICATION_DATE | ApplicationDate | date | Medicaid Enrollment |

## 12. Source and test file lookup

Use this inventory to locate the owning module or regression suite. A test file indicates coverage in the repository. Test execution and pass status depend on the environment and enabled configurations.

### Backend source and fixtures

- **backend/app/** ? [__init__.py](backend/app/__init__.py), [config.py](backend/app/config.py), [ingestion_config.py](backend/app/ingestion_config.py), [main.py](backend/app/main.py)
- **backend/app/api/** ? [__init__.py](backend/app/api/__init__.py), [catalogue.py](backend/app/api/catalogue.py), [history.py](backend/app/api/history.py), [ingestion.py](backend/app/api/ingestion.py), [mapping.py](backend/app/api/mapping.py), [memory.py](backend/app/api/memory.py), [output_schema.py](backend/app/api/output_schema.py), [policy.py](backend/app/api/policy.py), [reasoning.py](backend/app/api/reasoning.py), [routes.py](backend/app/api/routes.py), [semantic.py](backend/app/api/semantic.py), [sheet_workflow.py](backend/app/api/sheet_workflow.py), [upload_limit.py](backend/app/api/upload_limit.py)
- **backend/app/certification/** ? [__init__.py](backend/app/certification/__init__.py), [workflow.py](backend/app/certification/workflow.py)
- **backend/app/data/** ? [__init__.py](backend/app/data/__init__.py), [canonical_meanings_v1.json](backend/app/data/canonical_meanings_v1.json), [medicaid_v2_address_context.json](backend/app/data/medicaid_v2_address_context.json), [medicaid_v2_amendments.json](backend/app/data/medicaid_v2_amendments.json)
- **backend/app/data/seeds/** ? [001_synthetic_catalogues.sql](backend/app/data/seeds/001_synthetic_catalogues.sql)
- **backend/app/db/** ? [__init__.py](backend/app/db/__init__.py), [audit.py](backend/app/db/audit.py), [catalogue.py](backend/app/db/catalogue.py), [connection.py](backend/app/db/connection.py), [diagnostics.py](backend/app/db/diagnostics.py), [history.py](backend/app/db/history.py), [lob_defaults.py](backend/app/db/lob_defaults.py), [mapping_decisions.py](backend/app/db/mapping_decisions.py), [memory.py](backend/app/db/memory.py), [migrate.py](backend/app/db/migrate.py), [queries.py](backend/app/db/queries.py), [source_files.py](backend/app/db/source_files.py), [source_headers.py](backend/app/db/source_headers.py), [tier3.py](backend/app/db/tier3.py)
- **backend/app/extraction/** ? [__init__.py](backend/app/extraction/__init__.py), [header_labels.py](backend/app/extraction/header_labels.py), [header_row.py](backend/app/extraction/header_row.py), [headers.py](backend/app/extraction/headers.py)
- **backend/app/inference/** ? [__init__.py](backend/app/inference/__init__.py), [data_types.py](backend/app/inference/data_types.py)
- **backend/app/memory/** ? [__init__.py](backend/app/memory/__init__.py), [commands.py](backend/app/memory/commands.py), [config.py](backend/app/memory/config.py), [filename_context.py](backend/app/memory/filename_context.py), [fingerprints.py](backend/app/memory/fingerprints.py), [resolver.py](backend/app/memory/resolver.py)
- **backend/app/normalization/** ? [__init__.py](backend/app/normalization/__init__.py), [headers.py](backend/app/normalization/headers.py)
- **backend/app/output_schema/** ? [__init__.py](backend/app/output_schema/__init__.py), [catalogue.py](backend/app/output_schema/catalogue.py), [transformations.py](backend/app/output_schema/transformations.py), [v2_amendments.py](backend/app/output_schema/v2_amendments.py), [vectors.py](backend/app/output_schema/vectors.py), [versions.py](backend/app/output_schema/versions.py)
- **backend/app/parsing/** ? [__init__.py](backend/app/parsing/__init__.py), [csv.py](backend/app/parsing/csv.py), [excel.py](backend/app/parsing/excel.py), [files.py](backend/app/parsing/files.py)
- **backend/app/policy/** ? [__init__.py](backend/app/policy/__init__.py), [calibration.py](backend/app/policy/calibration.py), [commands.py](backend/app/policy/commands.py), [evaluation.py](backend/app/policy/evaluation.py), [rules.py](backend/app/policy/rules.py), [service.py](backend/app/policy/service.py), [store.py](backend/app/policy/store.py)
- **backend/app/providers/** ? [__init__.py](backend/app/providers/__init__.py), [mock_mapping.py](backend/app/providers/mock_mapping.py)
- **backend/app/reasoning/** ? [__init__.py](backend/app/reasoning/__init__.py), [batch.py](backend/app/reasoning/batch.py), [commands.py](backend/app/reasoning/commands.py), [config.py](backend/app/reasoning/config.py), [decision.py](backend/app/reasoning/decision.py), [evaluation.py](backend/app/reasoning/evaluation.py), [jev.py](backend/app/reasoning/jev.py), [provenance.py](backend/app/reasoning/provenance.py), [qwen_ollama.py](backend/app/reasoning/qwen_ollama.py), [qwen_prompt.py](backend/app/reasoning/qwen_prompt.py), [qwen_schema.py](backend/app/reasoning/qwen_schema.py), [readiness.py](backend/app/reasoning/readiness.py), [routing.py](backend/app/reasoning/routing.py), [sample_context.py](backend/app/reasoning/sample_context.py), [service.py](backend/app/reasoning/service.py), [staging.py](backend/app/reasoning/staging.py)
- **backend/app/semantic/** ? [__init__.py](backend/app/semantic/__init__.py), [commands.py](backend/app/semantic/commands.py), [config.py](backend/app/semantic/config.py), [documents.py](backend/app/semantic/documents.py), [embeddings.py](backend/app/semantic/embeddings.py), [evaluation.py](backend/app/semantic/evaluation.py), [hybrid.py](backend/app/semantic/hybrid.py), [index.py](backend/app/semantic/index.py), [meanings.py](backend/app/semantic/meanings.py), [query_context.py](backend/app/semantic/query_context.py), [retrieval.py](backend/app/semantic/retrieval.py), [similarity.py](backend/app/semantic/similarity.py)
- **backend/app/services/** ? [__init__.py](backend/app/services/__init__.py), [audit.py](backend/app/services/audit.py), [batch_workflow.py](backend/app/services/batch_workflow.py), [bulk_mapping.py](backend/app/services/bulk_mapping.py), [catalogue.py](backend/app/services/catalogue.py), [extraction_state.py](backend/app/services/extraction_state.py), [header_reuse.py](backend/app/services/header_reuse.py), [mapping_export.py](backend/app/services/mapping_export.py), [model_calls.py](backend/app/services/model_calls.py), [sheet_workflow.py](backend/app/services/sheet_workflow.py), [vector_fields.py](backend/app/services/vector_fields.py)
- **backend/app/validation/** ? [__init__.py](backend/app/validation/__init__.py), [contracts.py](backend/app/validation/contracts.py), [mapping.py](backend/app/validation/mapping.py)
- **backend/data/phase10/** ? [README.md](backend/data/phase10/README.md)
- **backend/data/phase10/fixtures/** ? [manifest.json](backend/data/phase10/fixtures/manifest.json), [MEDICAID_CA_R7001_HealthNet_20261022T090000.xlsx](backend/data/phase10/fixtures/MEDICAID_CA_R7001_HealthNet_20261022T090000.xlsx), [MEDICAID_FL_R9001_Molina_20261015T090000.xlsx](backend/data/phase10/fixtures/MEDICAID_FL_R9001_Molina_20261015T090000.xlsx), [MEDICAID_NY_R6001_Fidelis_20261023T090000.xlsx](backend/data/phase10/fixtures/MEDICAID_NY_R6001_Fidelis_20261023T090000.xlsx), [MEDICAID_OH_R8001_CareSource_20261021T090000.xlsx](backend/data/phase10/fixtures/MEDICAID_OH_R8001_CareSource_20261021T090000.xlsx), [MEDICAID_TX_PERF1000_Synthetic_20261025T090000.csv](backend/data/phase10/fixtures/MEDICAID_TX_PERF1000_Synthetic_20261025T090000.csv), [MEDICAID_TX_PERF250_Synthetic_20261025T090000.csv](backend/data/phase10/fixtures/MEDICAID_TX_PERF250_Synthetic_20261025T090000.csv), [MEDICAID_TX_R1001_Aetna_20261001T090000.csv](backend/data/phase10/fixtures/MEDICAID_TX_R1001_Aetna_20261001T090000.csv), [MEDICAID_TX_R1001_Aetna_20261001T090000.xlsx](backend/data/phase10/fixtures/MEDICAID_TX_R1001_Aetna_20261001T090000.xlsx), [MEDICAID_TX_R1001_Aetna_20261020T090000.xlsx](backend/data/phase10/fixtures/MEDICAID_TX_R1001_Aetna_20261020T090000.xlsx), [MEDICAID_TX_R5001_Aetna_20261024T090000.xlsx](backend/data/phase10/fixtures/MEDICAID_TX_R5001_Aetna_20261024T090000.xlsx)

### Browser and UI implementation

- **ui/public/** ? [catalogue-sample.json](ui/public/catalogue-sample.json), [favicon.svg](ui/public/favicon.svg)
- **ui/src/** ? [api.ts](ui/src/api.ts), [App.tsx](ui/src/App.tsx), [ApprovalExplanation.tsx](ui/src/ApprovalExplanation.tsx), [AutoApprovalNotifications.tsx](ui/src/AutoApprovalNotifications.tsx), [BulkMappingReview.tsx](ui/src/BulkMappingReview.tsx), [catalogueApi.ts](ui/src/catalogueApi.ts), [CatalogueManagement.tsx](ui/src/CatalogueManagement.tsx), [FileLifecycle.tsx](ui/src/FileLifecycle.tsx), [HeaderDetection.tsx](ui/src/HeaderDetection.tsx), [HeaderDetectionHistory.tsx](ui/src/HeaderDetectionHistory.tsx), [HeaderRowPreview.tsx](ui/src/HeaderRowPreview.tsx), [historyApi.ts](ui/src/historyApi.ts), [ingestionApi.ts](ui/src/ingestionApi.ts), [JevEvidence.tsx](ui/src/JevEvidence.tsx), [LookupSelect.tsx](ui/src/LookupSelect.tsx), [main.tsx](ui/src/main.tsx), [ManualMapping.tsx](ui/src/ManualMapping.tsx), [ManualMappingPage.tsx](ui/src/ManualMappingPage.tsx), [mappingApi.ts](ui/src/mappingApi.ts), [MappingHistory.tsx](ui/src/MappingHistory.tsx), [mappingState.ts](ui/src/mappingState.ts), [memoryApi.ts](ui/src/memoryApi.ts), [MemoryRegistry.tsx](ui/src/MemoryRegistry.tsx), [MemorySuggestions.tsx](ui/src/MemorySuggestions.tsx), [MetricFilters.tsx](ui/src/MetricFilters.tsx), [ModelCallsDialog.tsx](ui/src/ModelCallsDialog.tsx), [outputSchemaApi.ts](ui/src/outputSchemaApi.ts), [OutputVersionManager.tsx](ui/src/OutputVersionManager.tsx), [policyApi.ts](ui/src/policyApi.ts), [PolicyDetails.tsx](ui/src/PolicyDetails.tsx), [PolicySettings.tsx](ui/src/PolicySettings.tsx), [ProcessFile.tsx](ui/src/ProcessFile.tsx), [reasoningApi.ts](ui/src/reasoningApi.ts), [ReasoningSettings.tsx](ui/src/ReasoningSettings.tsx), [semanticApi.ts](ui/src/semanticApi.ts), [SemanticCandidates.tsx](ui/src/SemanticCandidates.tsx), [SemanticSettings.tsx](ui/src/SemanticSettings.tsx), [SheetMappingHistory.tsx](ui/src/SheetMappingHistory.tsx), [sheetWorkflowApi.ts](ui/src/sheetWorkflowApi.ts), [SheetWorkList.tsx](ui/src/SheetWorkList.tsx), [styles.css](ui/src/styles.css), [useApi.ts](ui/src/useApi.ts), [useMappingNavigation.ts](ui/src/useMappingNavigation.ts), [workspaceRoutes.ts](ui/src/workspaceRoutes.ts)

### Tests and runners

- **backend/scripts/** ? [certify_agent_mapper.py](backend/scripts/certify_agent_mapper.py), [certify_tiers.py](backend/scripts/certify_tiers.py), [cr001_environment.py](backend/scripts/cr001_environment.py), [reset_demo_data.py](backend/scripts/reset_demo_data.py)
- **backend/tests/** ? [conftest.py](backend/tests/conftest.py), [cr001_browser.py](backend/tests/cr001_browser.py), [cr002_followup_browser.py](backend/tests/cr002_followup_browser.py), [make_fixtures.py](backend/tests/make_fixtures.py), [phase8_browser.py](backend/tests/phase8_browser.py), [phase9_browser.py](backend/tests/phase9_browser.py), [test_approval_summary_sql.py](backend/tests/test_approval_summary_sql.py), [test_batch_reasoning.py](backend/tests/test_batch_reasoning.py), [test_catalogue.py](backend/tests/test_catalogue.py), [test_catalogue_sql.py](backend/tests/test_catalogue_sql.py), [test_cr001_sql.py](backend/tests/test_cr001_sql.py), [test_cr002_followup_sql.py](backend/tests/test_cr002_followup_sql.py), [test_cr002_sql.py](backend/tests/test_cr002_sql.py), [test_extraction_state.py](backend/tests/test_extraction_state.py), [test_foundation.py](backend/tests/test_foundation.py), [test_governance.py](backend/tests/test_governance.py), [test_governance_sql.py](backend/tests/test_governance_sql.py), [test_header_detection.py](backend/tests/test_header_detection.py), [test_hybrid.py](backend/tests/test_hybrid.py), [test_hybrid_sql.py](backend/tests/test_hybrid_sql.py), [test_ingestion.py](backend/tests/test_ingestion.py), [test_ingestion_sql.py](backend/tests/test_ingestion_sql.py), [test_mapping.py](backend/tests/test_mapping.py), [test_mapping_refinements.py](backend/tests/test_mapping_refinements.py), [test_mapping_sql.py](backend/tests/test_mapping_sql.py), [test_memory.py](backend/tests/test_memory.py), [test_memory_sql.py](backend/tests/test_memory_sql.py), [test_model_calls_sql.py](backend/tests/test_model_calls_sql.py), [test_phase10.py](backend/tests/test_phase10.py), [test_phase10_sql.py](backend/tests/test_phase10_sql.py), [test_policy.py](backend/tests/test_policy.py), [test_policy_sql.py](backend/tests/test_policy_sql.py), [test_qwen_deadline_captures.py](backend/tests/test_qwen_deadline_captures.py), [test_reasoning.py](backend/tests/test_reasoning.py), [test_reasoning_sql.py](backend/tests/test_reasoning_sql.py), [test_semantic.py](backend/tests/test_semantic.py), [test_semantic_sql.py](backend/tests/test_semantic_sql.py), [test_sql_server.py](backend/tests/test_sql_server.py), [test_tier0_auto_approval_sql.py](backend/tests/test_tier0_auto_approval_sql.py), [test_v2_amendments.py](backend/tests/test_v2_amendments.py), [test_v2_amendments_sql.py](backend/tests/test_v2_amendments_sql.py), [test_vector_fields.py](backend/tests/test_vector_fields.py), [test_vector_fields_sql.py](backend/tests/test_vector_fields_sql.py), [vector_browser.py](backend/tests/vector_browser.py)
- **scripts/** ? [build-phase10-fixtures.mjs](scripts/build-phase10-fixtures.mjs), [start-cr001-tests.ps1](scripts/start-cr001-tests.ps1), [start-cr002-followup-tests.ps1](scripts/start-cr002-followup-tests.ps1), [start-embeddings.ps1](scripts/start-embeddings.ps1), [start-local.ps1](scripts/start-local.ps1), [start-vector-tests.ps1](scripts/start-vector-tests.ps1), [stop-local.ps1](scripts/stop-local.ps1)
- **ui/** ? [playwright.config.ts](ui/playwright.config.ts), [playwright.cr001.config.ts](ui/playwright.cr001.config.ts), [playwright.cr002-followup.config.ts](ui/playwright.cr002-followup.config.ts), [playwright.cr002.config.ts](ui/playwright.cr002.config.ts), [playwright.header.config.ts](ui/playwright.header.config.ts), [playwright.phase10.config.ts](ui/playwright.phase10.config.ts), [playwright.phase8.config.ts](ui/playwright.phase8.config.ts), [playwright.phase9.config.ts](ui/playwright.phase9.config.ts), [playwright.vector.config.ts](ui/playwright.vector.config.ts)
- **ui/tests/** ? [App.test.tsx](ui/tests/App.test.tsx), [ApprovalExplanation.test.ts](ui/tests/ApprovalExplanation.test.ts), [BulkMappingReview.test.tsx](ui/tests/BulkMappingReview.test.tsx), [CatalogueManagement.test.tsx](ui/tests/CatalogueManagement.test.tsx), [HeaderDetection.test.tsx](ui/tests/HeaderDetection.test.tsx), [HeaderDetectionHistory.test.tsx](ui/tests/HeaderDetectionHistory.test.tsx), [ManualMapping.test.tsx](ui/tests/ManualMapping.test.tsx), [MappingHistory.test.tsx](ui/tests/MappingHistory.test.tsx), [MappingWorkspace.test.tsx](ui/tests/MappingWorkspace.test.tsx), [Memory.test.tsx](ui/tests/Memory.test.tsx), [ModelCallsDialog.test.tsx](ui/tests/ModelCallsDialog.test.tsx), [OutputSchema.test.tsx](ui/tests/OutputSchema.test.tsx), [Policy.test.tsx](ui/tests/Policy.test.tsx), [Reasoning.test.tsx](ui/tests/Reasoning.test.tsx), [Semantic.test.tsx](ui/tests/Semantic.test.tsx), [setup.ts](ui/tests/setup.ts)
- **ui/tests/e2e/** ? [catalogue.spec.ts](ui/tests/e2e/catalogue.spec.ts), [cr001.spec.ts](ui/tests/e2e/cr001.spec.ts), [cr002-followup.spec.ts](ui/tests/e2e/cr002-followup.spec.ts), [cr002.spec.ts](ui/tests/e2e/cr002.spec.ts), [header-detection.spec.ts](ui/tests/e2e/header-detection.spec.ts), [history.spec.ts](ui/tests/e2e/history.spec.ts), [hybrid-retrieval.spec.ts](ui/tests/e2e/hybrid-retrieval.spec.ts), [ingestion.spec.ts](ui/tests/e2e/ingestion.spec.ts), [mapping.spec.ts](ui/tests/e2e/mapping.spec.ts), [memory.spec.ts](ui/tests/e2e/memory.spec.ts), [phase10.spec.ts](ui/tests/e2e/phase10.spec.ts), [phase8.spec.ts](ui/tests/e2e/phase8.spec.ts), [phase9.spec.ts](ui/tests/e2e/phase9.spec.ts), [semantic.spec.ts](ui/tests/e2e/semantic.spec.ts), [smoke.spec.ts](ui/tests/e2e/smoke.spec.ts), [vector-fields.spec.ts](ui/tests/e2e/vector-fields.spec.ts), [workspace-navigation.spec.ts](ui/tests/e2e/workspace-navigation.spec.ts)

### Specifications, guides and experiments

- **backend/experiments/hybrid_retrieval/** ? [cases-round2.json](backend/experiments/hybrid_retrieval/cases-round2.json), [cases.json](backend/experiments/hybrid_retrieval/cases.json), [context_baseline.py](backend/experiments/hybrid_retrieval/context_baseline.py), [meaning_definitions.json](backend/experiments/hybrid_retrieval/meaning_definitions.json), [ranking.py](backend/experiments/hybrid_retrieval/ranking.py), [report.py](backend/experiments/hybrid_retrieval/report.py), [report_round2.py](backend/experiments/hybrid_retrieval/report_round2.py), [round2.py](backend/experiments/hybrid_retrieval/round2.py), [run.py](backend/experiments/hybrid_retrieval/run.py), [snapshot.py](backend/experiments/hybrid_retrieval/snapshot.py), [test_ranking.py](backend/experiments/hybrid_retrieval/test_ranking.py), [verify_database.py](backend/experiments/hybrid_retrieval/verify_database.py), [verify_production.py](backend/experiments/hybrid_retrieval/verify_production.py)
- **docs/guide/** ? [01-overall-architecture.md](docs/guide/01-overall-architecture.md), [02-ui-working.md](docs/guide/02-ui-working.md), [03-backend-working.md](docs/guide/03-backend-working.md), [04-testing-framework.md](docs/guide/04-testing-framework.md), [05-ai-usage.md](docs/guide/05-ai-usage.md), [06-terms-database-memory.md](docs/guide/06-terms-database-memory.md), [07-worked-example.md](docs/guide/07-worked-example.md), [08-scalar-vector-fields.md](docs/guide/08-scalar-vector-fields.md), [09-hybrid-candidate-search.md](docs/guide/09-hybrid-candidate-search.md), [README.md](docs/guide/README.md)
- **outputs/hybrid-retrieval-20261025/** ? [results-round2.json](outputs/hybrid-retrieval-20261025/results-round2.json), [results.json](outputs/hybrid-retrieval-20261025/results.json)
- **specs/** ? [BACKLOG.md](specs/BACKLOG.md), [phase-1-spec.md](specs/phase-1-spec.md), [phase-10-spec.md](specs/phase-10-spec.md), [phase-2-spec.md](specs/phase-2-spec.md), [phase-3-spec.md](specs/phase-3-spec.md), [phase-4-spec.md](specs/phase-4-spec.md), [phase-5-spec.md](specs/phase-5-spec.md), [phase-6-spec.md](specs/phase-6-spec.md), [phase-7-spec.md](specs/phase-7-spec.md), [phase-8-spec.md](specs/phase-8-spec.md), [phase-9-spec.md](specs/phase-9-spec.md)
- **specs/changes/** ? [CR-002-004-sheet-workflow-bulk-mapping.md](specs/changes/CR-002-004-sheet-workflow-bulk-mapping.md), [CR-002-completion.md](specs/changes/CR-002-completion.md), [CR-002-impact-plan.md](specs/changes/CR-002-impact-plan.md), [vector-field-mapping.md](specs/changes/vector-field-mapping.md)

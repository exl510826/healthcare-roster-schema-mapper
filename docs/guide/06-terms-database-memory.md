# Tables, UI connections and the four memory tiers

[Guide index](README.md) · [Main guide](../AGENT-MAPPER-EXPLAINED.md)

Updated 20 October 2026. Read the page/table map first, then the file hierarchy and the 24 table descriptions. The final appendix lists all 40 current SQL foreign keys. For grouped diagrams, cardinalities, the complete column dictionary, and interactive parent/child highlighting, use the [data model](../DATA-MODEL.md) or [interactive map](../ui/data-model.html).

## Candidate search update — 25 October 2026

BM25 reads scoped definitions/aliases; cosine reads matching vectors. RRF combines temporary lists. No new SQL table is added. Run JSON and approved decision provenance retain candidate ranking evidence. Migration 016 improves meanings and records a catalogue/audit version; it does not create reviewed memory.

[Examples, window 10 and table flow](09-hybrid-candidate-search.md).

## Technical words, translated

| Word | Meaning here | Example |
|---|---|---|
| API | A backend address the UI asks to do something. | Save Draft sends a PUT request. |
| ID | A stable identifier for an exact record. | Two NPI labels in A/B have different header IDs. |
| Primary key | The field(s) that identify one table row. | `source_file_id`. |
| Foreign key | A stored link SQL checks against an existing parent. | Sheet points to its file. |
| JSON | Structured text containing named values/lists. | One run's `rows_json` contains its draft rows. |
| Snapshot | A saved copy of information at a point in time. | Approved M1 report stays fixed. |
| Transaction | Writes that commit together or roll back together. | Whole-sheet approval. |
| Checkpoint | Saved progress used to continue safely. | JEV result saved before Qwen starts. |
| Provenance | Evidence of where an answer came from. | Tier, model, candidate rank, original advice and human changes. |
| Catalogue | The field/output dictionary. | PROVIDER_NPI defaults to NPI. |
| Index | A versioned collection of search vectors. | One compatible vector per canonical. |
| Calibration | Checking score reliability with independent labelled examples. | Does a high score actually have a low observed error rate? |
| Active / inactive | Available now / retained but not used as current evidence. | A retired registry entry stays in history. |
| Archived | Hidden from ordinary current lists, with retained history. | A deliberately archived demo upload. |

## Page → API → table map

“Read” means load existing records. “Write” means create or update records after an action. Some tables are read indirectly by the backend rules or models.

| Page/action | Main API | Tables read | Tables written |
|---|---|---|---|
| Workspace: show/refresh progress | `GET /api/sheet-cards` | `source_files`, `source_sheets`, `source_headers`, `sheet_workflows`, `header_confirmations`, `sheet_mapping_runs` | None for status refresh. |
| Header History: choose output | `GET /api/output-schemas` | `output_schemas` | Browser remembers selection; no new SQL file yet. |
| Upload | `POST /api/files` | Output definition; prior confirmations for reuse | New `source_files` and `source_sheets`; a successful reuse also writes fresh headers, workflow, confirmation, fingerprint and audit. |
| Header preview | `GET /api/files/{file}/sheets/{sheet}/preview` | File/sheet/workflow state; original local file; active canonical names/aliases when scoring is needed | None. |
| Extract Headers | `POST .../extract` | File/sheet and original local file | `source_headers`, `source_sheets`, `source_files`, `structure_fingerprints`; re-extraction also records audit. |
| Save Header / Reject / Reopen | `POST .../workflow/confirm`, `/reject`, `/reopen` | Current extraction/workflow | `sheet_workflows`, `audit_events`; Save Header adds a fixed `header_confirmations` record. |
| Start/resume mapping | `POST .../workflow/runs` | Source, catalogue, memory, index and policy inputs | `sheet_mapping_runs`, `model_call_captures`, `audit_events`; clear model discoveries can also update `tier3_mapping_staging`. |
| Mapping editor: load/progress | `GET /api/sheet-runs/{run}` and mapping lookup | Run rows plus source/catalogue | Reads saved results. The editor may separately ensure/resume an unfinished job. |
| Inspect/download JEV or Qwen calls | `GET /api/sheet-runs/{run}/model-calls` and `/download` | `sheet_mapping_runs`, `source_headers`, `model_call_captures` | None. No provider is called. |
| Save Draft | `PUT /api/sheet-runs/{run}` | Current run, source and allowed field relationships | `sheet_mapping_runs`, `audit_events`. It does not approve `mapping_decisions`. |
| Approve File Mapping | `POST /api/sheet-runs/{run}/approve` | Whole run, current rules/catalogue/source/memory | `mapping_decisions`, `approved_mapping_memory`, `sheet_mapping_runs` and `audit_events`, together. |
| Header or mapping export | `GET .../headers-export` or `/sheet-runs/{run}/export` | The chosen saved snapshot | Adds an `export_generated` audit event; does not change the approved answer. |
| Catalogue save/import | Catalogue APIs | Definitions/targets/current version | Catalogue tables, `catalogue_versions`, `audit_events`. |
| Settings: Rebuild Index | `POST /api/semantic/rebuild` | Current catalogue and local model | `semantic_index_versions`, `canonical_embeddings`. |
| Approve a discovery in Tier 3 Review | Tier 3 review API | Pending discovery, scope, active definitions | `tier3_mapping_staging`, `tier3_mapping_registry`, `audit_events`. |

The exact current sheet prefix is `/api/files/{file}/sheets/{sheet}`. Curly-braced values are real IDs supplied by the app.

## The main file-to-decision hierarchy

```mermaid
flowchart TD
  F["source_files<br/>one upload"] --> S["source_sheets<br/>one row per worksheet"]
  S --> H["source_headers<br/>one row per physical column and extraction"]
  S --> W["sheet_workflows<br/>current confirmation/rejection state"]
  S --> HC["header_confirmations<br/>fixed saved header snapshots"]
  S --> R["sheet_mapping_runs<br/>M1, M2, ...; draft rows and approved snapshots"]
  R --> Calls["model_call_captures<br/>actual JEV/Qwen requests and visible answers"]
  Calls --> Popup["Mapping editor popup<br/>read-only .txt / .md downloads"]
  S --> FP["structure_fingerprints<br/>header-layout signatures"]
  H --> D["mapping_decisions<br/>reviewed outcome for a header"]
  D --> M["approved_mapping_memory<br/>usable reviewed evidence"]
  FP --> M
  R -.->|"approval writes decisions through backend"| D
  R -.->|"row IDs inside rows_json"| H
  D -.-> A["audit_events<br/>history of changes"]
  W -.-> A
  R -.-> A
```

Solid arrows in this diagram follow stored parent/child references. Dashed arrows show application flow or IDs inside JSON. **There is no direct `run_id` foreign key in `mapping_decisions`.** The backend connects a run to decisions through its sheet, extraction, header IDs and approved snapshot.

Example:

```text
File F1
  Sheet S1: Provider_Demographics
    Extraction H1
      column A = header HA1
      column B = header HB1
    Confirmation C1 confirms H1
    Mapping M1 contains draft choices for HA1/HB1
    Approve M1 → decisions DA1/DB1 + fixed M1 snapshot + reviewed memory
```

`F1`, `S1`, `HA1` and similar short labels explain relationships. Actual source/run IDs are UUIDs.

## The independent version numbers

| Version | Changes when | Example |
|---|---|---|
| Header extraction `H` | You re-extract a sheet. | H1 → H2. |
| Sheet mapping `M` | You create a new mapping revision through Edit/Re-run/Retry AI. | H1/M1 → H1/M2. |
| Run `edit_version` | The saved run changes, including progress or edits. | Reject an older browser's save to avoid overwriting newer work. |
| Per-header decision revision | A reviewed decision meaningfully changes. | Decision revision 1 → 2 after a later approval changes it. |
| Catalogue version | Field configuration changes. | C17 → C18 after an alias edit. |
| Policy/index versions | Rules or search configuration are versioned. | Preserve which evidence supported an answer. |

**Save Draft does not mean M2.** It edits the same draft M1. **Edit Mapping** on an approved M1 creates an editable M2. **Re-run Mapping** creates a new run and can invoke providers again. **Retry AI** creates a new revision but resets only the selected unresolved/no-mapping columns; other saved choices are copied unchanged.

## Every table explained

The current `agent_mapper` schema contains **24 tables**. A database schema is a named container for related tables; here the database is `agent_parser` and the container is `agent_mapper`.

Each entry below names the stored record, its links, its writers and its visible use. A table can matter even when it has no editing page.

### How the catalogue connects to a mapping

```mermaid
flowchart LR
  OS["output_schemas"] --> LT["lob_targets"]
  OS --> SF["source_files"]
  CC["canonical_columns"] --> CA["canonical_aliases"]
  CC --> TR["canonical_transformation_rules"]
  CC --> Pair["canonical_lob_applicability"]
  LT --> Pair
  CC -.->|"default_lob_target_id points to target"| LT
  CC --> MD["mapping_decisions"]
  LT --> MD
  SH["source_headers"] --> MD
```

Example: the source file selects V1. V1 owns target `NPI`. `PROVIDER_NPI` lists `NPI` as its default and allowed target. A reviewed source header decision points to that canonical and target. The canonical/output names can differ without changing the meaning.

### Memory, search, policy and history connections

```mermaid
flowchart TD
  Decision["mapping_decisions"] --> Memory["approved_mapping_memory<br/>Tier 0–2 evidence"]
  Fingerprint["structure_fingerprints"] --> Memory
  Staging["tier3_mapping_staging<br/>pending discovery"] -->|"separate human review"| Registry["tier3_mapping_registry<br/>Tier 3 lookup"]
  Catalogue["catalogue_versions"] --> Index["semantic_index_versions"]
  Index --> Vectors["canonical_embeddings"]
  Canonical["canonical_columns"] --> Vectors
  Policy["mapping_policy_versions"] -.->|"rule results captured in evidence"| Decision
  Decision -.-> Audit["audit_events"]
  Catalogue -.-> Audit
  Setup["applied_scripts"] -.->|"records schema setup; not a UI workflow step"| Catalogue
```

This second diagram is a business flow map, not a complete foreign-key diagram. For example, promoting staging is an application operation; the resulting registry record has `approved_from_staging_id`. Policy evidence is versioned in saved JSON rather than connected through a direct policy FK on each decision.

### File, sheet, workflow and reviewed-work tables

#### `source_files`

**Purpose:** One uploaded file and its business context.

| Question | Answer |
|---|---|
| Main fields | `source_file_id`, `file_hash`, `stored_filename`, `output_schema_id` |
| Connected to | Output schema through output_schema_id. |
| Who writes it? | Upload creates it; extraction changes parse status. |
| Where do I see its effect? | Header History and Workspace cards, file preview, history and memory context. |

**Example:** F1 is ExampleCare.xlsx; its full bytes live under a generated local filename, not inside this SQL row.

#### `source_sheets`

**Purpose:** One worksheet discovered inside an upload.

| Question | Answer |
|---|---|
| Main fields | `source_sheet_id`, `source_file_id`, `sheet_name`, `current_extraction_revision` |
| Connected to | source_files through source_file_id. |
| Who writes it? | Upload discovers it; extraction updates header row and extraction revision. |
| Where do I see its effect? | Header editor, sheet cards and mapping eligibility. |

**Example:** F1 has Provider_Demographics and Instructions; each has a different sheet ID.

#### `source_headers`

**Purpose:** One physical source column for one extraction revision.

| Question | Answer |
|---|---|
| Main fields | `source_header_id`, `source_sheet_id`, `column_index`, `extraction_revision`, `active` |
| Connected to | source_sheets through source_sheet_id. |
| Who writes it? | Extract Headers, re-extraction, or confirmed-header reuse. |
| Where do I see its effect? | Header preview/details; mapping grid; memory/model input; final decisions. |

**Example:** Column A in H1 is NPI. Column A in H2 gets a fresh ID. A second NPI label in B is another record.

#### `sheet_workflows`

**Purpose:** The current header confirmation/rejection state for a sheet.

| Question | Answer |
|---|---|
| Main fields | `source_sheet_id`, `confirmed_revision`, `rejected`, `sheet_type`, `state_version` |
| Connected to | At most one row per source_sheets row, using the same sheet ID. |
| Who writes it? | Save Header, Reject, Reopen, or confirmed-header reuse. |
| Where do I see its effect? | Headers Saved / Pending / Rejected labels; server-side gate before mapping. |

**Example:** confirmed_revision=1 points to current H1; rejected=1 locks mapping. This is a pointer/state record, not the full header snapshot.

#### `header_confirmations`

**Purpose:** A fixed copy of the headers a person confirmed, or the system reused from such a confirmation.

| Question | Answer |
|---|---|
| Main fields | `confirmation_id`, `source_sheet_id`, `extraction_revision`, `snapshot_json` |
| Connected to | source_sheets through source_sheet_id; unique sheet/extraction pair. |
| Who writes it? | Save Header or confirmed-header reuse creates a snapshot. |
| Where do I see its effect? | Header reports, current confirmation checks and duplicate-file reuse. |

**Example:** C1 stores H1 row 3 and its headers. A reuse record keeps reused_from in JSON. Normal UPDATE/DELETE is blocked.

#### `sheet_mapping_runs`

**Purpose:** One mapping revision for a sheet: progress, draft choices and eventual approved result.

| Question | Answer |
|---|---|
| Main fields | `run_id`, `source_sheet_id`, `extraction_revision`, `mapping_revision`, `rows_json`, `approved_snapshot_json` |
| Connected to | source_sheets and catalogue_versions; source-header links are inside rows_json, not a separate FK per JSON item. |
| Who writes it? | Start/resume/checkpoints, Save Draft, Edit/Re-run/Retry AI, and final sheet approval. |
| Where do I see its effect? | Workspace progress, mapping grid, Mapping History, metrics and approved reports. |

**Example:** M1 may contain 16 draft rows in rows_json while mapping_decisions has no new approved rows. Approval freezes approved_snapshot_json.

#### `model_call_captures`

**Purpose:** Keep the actual bounded request and visible answer for each JEV/Qwen call made by the current sheet batch worker.

| Question | Answer |
|---|---|
| Main fields | `request_id`, `run_id`, `provider`, `attempt`, `status`, `header_ids_json`, `request_json`, `response_json`, start/end time and duration. |
| Connected to | SQL foreign key `run_id` → `sheet_mapping_runs.run_id`. The header IDs inside JSON identify the source columns in that batch; these JSON links are checked by the application. |
| Who writes it? | The worker saves `started` before calling the provider, then saves the visible response or a safe timeout/failure marker. Completed captures cannot be edited/deleted through normal SQL. |
| Where do I see it? | Mapping editor → **JEV prompts & responses** / **QWEN prompts & responses** → popup and `.txt` / `.md` downloads. Opening/downloading is read-only and makes no model call. |

**Example:** JEV call J1 includes columns A–D. One record stores the four questions. Qwen call Q1 might include only C/D. Both link to M1; they do not create approved decisions. A selective retry in M2 can show the retained M1 evidence with its original revision label.

Captures begin with migration 014 and the updated worker. Older prompts are not rebuilt from today's data. Memory-resolved columns have no new model request. Private thinking, API keys, Authorization headers and arbitrary error bodies are excluded. Unstructured Qwen output is replaced by an omission marker; supported final JSON fields are kept. Limited/masked samples can still contain sensitive text: treat downloads as business data.

#### `mapping_decisions`

**Purpose:** The official per-header mapping outcome used by the existing decision/history system.

| Question | Answer |
|---|---|
| Main fields | `mapping_decision_id`, `source_header_id`, `standardized_col_id`, `lob_target_id`, `revision_number`, `provenance_json` |
| Connected to | source_headers, canonical_columns, lob_targets and catalogue_versions. |
| Who writes it? | Current workflow: whole-sheet approval. Legacy APIs also retain their earlier governed save contract. |
| Where do I see its effect? | Approved report snapshots capture these results; legacy audit/history and memory use them. |

**Example:** HA1 is reviewed as PROVIDER_NPI → NPI. At most one current decision row exists per header ID; old changes are kept in audit/snapshots.

#### `audit_events`

**Purpose:** The change log: what happened, when, by whom and with which before/after evidence.

| Question | Answer |
|---|---|
| Main fields | `audit_event_id`, `operation_id`, `entity_type`, `entity_id`, `event_type`, `metadata_json` |
| Connected to | Catalogue version has an FK. entity_id identifies different record types; it is not one universal FK. |
| Who writes it? | Confirmation, rejection, draft saves, approvals, configuration changes, staging reviews and exports append events. |
| Where do I see its effect? | Legacy history/timelines; backend investigations. Sheet history cards are run snapshots, not a full generic audit browser. |

**Example:** mapping_sheet_approved links to a run in metadata. Several events can share an operation ID. Normal edits/deletes of audit rows are blocked.

#### `structure_fingerprints`

**Purpose:** A saved signature of a sheet header layout.

| Question | Answer |
|---|---|
| Main fields | `structure_fingerprint_id`, `source_sheet_id`, `extraction_revision`, `exact_structure_hash`, `header_multiset_json` |
| Connected to | source_sheets; unique sheet/extraction pair. |
| Who writes it? | Header extraction or reuse writes it. |
| Where do I see its effect? | Tier 0 exact-layout comparison and Tier 2 overlap. No separate fingerprint editing screen. |

**Example:** [npi, first name, zip] has one ordered signature. Moving Zip changes that signature. This is different from the whole-file byte hash.

#### `approved_mapping_memory`

**Purpose:** Reusable evidence derived from reviewed decisions.

| Question | Answer |
|---|---|
| Main fields | `memory_entry_id`, `mapping_decision_id`, `mapping_revision_number`, `source_header_id`, `structure_fingerprint_id`, `active` |
| Connected to | mapping_decisions, source_headers, structure_fingerprints, canonical_columns, lob_targets and catalogue_versions. |
| Who writes it? | Synchronized with reviewed decision changes; controlled maintenance can rebuild it. |
| Where do I see its effect? | Automatic Tier 0–2 lookup; its result appears in Tier Used and reasoning. |

**Example:** Approved HA1 supplies reusable NPI meaning. A run draft alone does not create this evidence. Obsolete entries are marked inactive rather than losing history.

#### `tier3_mapping_staging`

**Purpose:** A review queue for discovered or manually proposed reusable knowledge.

| Question | Answer |
|---|---|
| Main fields | `tier3_staging_id`, `normalized_header`, `review_status`, `output_schema_id`, `occurrence_count`, `provenance_json` |
| Connected to | Optional source header/decision/index references; canonical, target and output-schema FKs. |
| Who writes it? | Clear model discoveries may create/update pending entries before sheet approval; Settings can stage and review entries. |
| Where do I see its effect? | Tier 3 Review → Staging entries. Active approvals are available for Tier 3 lookups. |

**Example:** national prov identifier → PROVIDER_NPI is pending. Repeated identical pending discoveries can increase occurrence_count.

#### `tier3_mapping_registry`

**Purpose:** The active, separately reviewed dictionary used by Tier 3.

| Question | Answer |
|---|---|
| Main fields | `tier3_mapping_id`, `normalized_header`, `approved_from_staging_id`, `output_schema_id`, `active` |
| Connected to | tier3_mapping_staging, canonical_columns, lob_targets and output_schemas. |
| Who writes it? | Settings staging approval promotes knowledge; registry activation/deactivation changes runtime availability. |
| Where do I see its effect? | Settings registry view and future mapping jobs after Tier 0–2 miss. |

**Example:** The reviewed V1 phrase npi type 1 maps to PROVIDER_NPI in its permitted scope. Global means within that output-schema partition.

### Field and output definition tables

#### `output_schemas`

**Purpose:** The named business output definition and its version.

| Question | Answer |
|---|---|
| Main fields | `output_schema_id`, `source_lob`, `schema_name`, `version`, `active` |
| Connected to | Parent for source_files, lob_targets and scoped Tier 3 records. |
| Who writes it? | Versioned setup/configuration; no normal UI wizard creates a new schema. |
| Where do I see its effect? | Header History output selector, Settings output reference, mapping scoping. |

**Example:** MEDICAID_PROVIDER_DEMOGRAPHICS_V1 identifies the frozen 33-field output. Selecting it before upload does not yet create a source file.

#### `canonical_columns`

**Purpose:** The field dictionary: stable business meanings.

| Question | Answer |
|---|---|
| Main fields | `canonical_id`, `canonical_name`, `data_type`, `default_lob_target_id`, `field_type`, `vector_target_template` |
| Connected to | Default points to lob_targets; allowed pairs are in canonical_lob_applicability. |
| Who writes it? | Canonical Columns save/import and controlled setup. |
| Where do I see its effect? | Canonical dropdowns, Top-K definitions, rule checks and output reference. |

**Example:** PROVIDER_NPI means the provider national identifier. Its default target is NPI; Provider Identifier is only its category.

V2 also stores `PROVIDER_LANGUAGE / vector / Provider_language_*` and `PROVIDER_SPECIALTY / vector / Specialty_*`. These are physical columns in this table. A model chooses the canonical meaning; backend rules select a concrete occurrence. V1 definitions remain scalar.

#### `canonical_aliases`

**Purpose:** Other spellings and abbreviations attached to a canonical definition.

| Question | Answer |
|---|---|
| Main fields | `alias_id`, `canonical_id`, `alias_text`, `normalized_alias`, `alias_type`, `active` |
| Connected to | canonical_columns through canonical_id. |
| Who writes it? | Canonical editor/import. |
| Where do I see its effect? | Catalogue search, canonical embedding documents, and header-row scoring using active whole labels/field phrases. |

**Example:** NPI 1 and Rendering NPI enrich the NPI definition. Adding an alias alone does not approve a Tier 3 entry.

#### `lob_targets`

**Purpose:** Exact external output fields, with order, type and schema.

| Question | Answer |
|---|---|
| Main fields | `lob_target_id`, `lob_target_name`, `output_schema_id`, `ordinal_position`, `output_data_type`, `vector_canonical_id`, `vector_occurrence` |
| Connected to | output_schemas; canonical defaults, allowed pairs and decisions; concrete vector instances point back to canonical_columns. |
| Who writes it? | LOB-target management/versioned setup; vector resolution creates numbered instances when needed. |
| Where do I see its effect? | Output-target dropdown, Settings output list and mapping reports. |

**Example:** medicaid.v1.NPI names output NPI, belongs to Medicaid V1 and has a configured output order/type.

For vectors, the wildcard definition `Provider_language_*` is the default. Concrete row `Provider_language_42` points to the Language canonical through `vector_canonical_id` and stores `vector_occurrence=42`. The unique pair prevents two target records for the same canonical/slot. Creating a slot does not change the catalogue version or stale the search index. It is not a new canonical, and it does not add a physical SQL column named Provider_language_42.

#### `canonical_lob_applicability`

**Purpose:** The allowed canonical/output combinations.

Scalar alternatives are explicit rows here. Generated vector instances are validated by their owning canonical and occurrence, rather than adding an applicability row for every number.

| Question | Answer |
|---|---|
| Main fields | `canonical_id`, `lob_target_id`, `active` |
| Connected to | Bridge between canonical_columns and lob_targets. |
| Who writes it? | Canonical management/import within frozen-schema rules. |
| Where do I see its effect? | Allowed target dropdown and backend validation. |

**Example:** PROVIDER_NPI may target NPI. The explicit default is stored on canonical_columns, not as an is_default flag here.

#### `canonical_transformation_rules`

**Purpose:** The configured value-cleaning instructions associated with a canonical.

| Question | Answer |
|---|---|
| Main fields | `canonical_id`, `rule_version`, `description`, `rules_json` |
| Connected to | canonical_columns; one rules record per configured canonical. |
| Who writes it? | Versioned output setup. |
| Where do I see its effect? | Settings output descriptions and transformation helpers/tests. |

**Example:** Trim NPI text and preserve leading zeros. Storing this rule does not mean the UI already transforms and exports every provider row.

#### `catalogue_versions`

**Purpose:** Fixed snapshots of the field/alias/target configuration at meaningful changes.

| Question | Answer |
|---|---|
| Main fields | `catalogue_version_id`, `version_number`, `snapshot_json`, `snapshot_hash`, `change_summary` |
| Connected to | Referenced by runs, decisions, memory, indexes and audit. Some snapshot relationships are inside JSON. |
| Who writes it? | Catalogue saves/imports/activation changes create versions when content changes. |
| Where do I see its effect? | Canonical Columns → Version history; historical labels and evidence checks. |

**Example:** C17 records the definitions used by M1. Adding an alias creates C18; an unchanged save need not create C19.

### Search, policy and setup tables

#### `semantic_index_versions`

**Purpose:** The identity and build status of a set of search vectors.

| Question | Answer |
|---|---|
| Main fields | `semantic_index_version_id`, `catalogue_version_id`, `embedding_model_name`, `embedding_dimension`, `status` |
| Connected to | catalogue_versions; parent for canonical_embeddings. |
| Who writes it? | Settings → Rebuild Index or an explicit index maintenance operation. |
| Where do I see its effect? | Settings semantic status; backend requires a compatible ready index for retrieval. |

**Example:** I2 belongs to C18, the configured embedding model/revision and text-template versions. An old C17 index is stale for C18.

#### `canonical_embeddings`

**Purpose:** The numeric search representation of each canonical in one index.

| Question | Answer |
|---|---|
| Main fields | `canonical_embedding_id`, `semantic_index_version_id`, `canonical_id`, `embedding_vector`, `embedding_dimension` |
| Connected to | semantic_index_versions and canonical_columns; unique canonical within an index. |
| Who writes it? | Index rebuild. |
| Where do I see its effect? | Backend cosine search; the UI sees candidate ranks/scores, not a vector editor. |

**Example:** A 1024-number float32 NPI vector occupies 4096 payload bytes. This table is not one stored vector per uploaded header.

#### `mapping_policy_versions`

**Purpose:** Versioned rule and confidence-calibration settings.

| Question | Answer |
|---|---|
| Main fields | `policy_version_id`, `rule_set_version`, `policy_config_json`, `active` |
| Connected to | Standalone configuration; policy references/results are captured in provenance, audit and snapshots rather than a direct FK on every decision. |
| Who writes it? | Explicit policy setup/maintenance; current Settings shows it rather than offering a full editor. |
| Where do I see its effect? | Rule checks during review/approval; Settings policy display. |

**Example:** The policy records the 1% false-mapping validation target. An unavailable calibrated threshold stays unavailable; a raw .99 score does not create approval permission.

#### `applied_scripts`

**Purpose:** The ledger of SQL migration/seed scripts already applied.

| Question | Answer |
|---|---|
| Main fields | `kind`, `version`, `checksum`, `applied_at` |
| Connected to | Setup ledger, not a parent in the source-file hierarchy. |
| Who writes it? | Explicit migration/seed commands only. |
| Where do I see its effect? | Startup/setup diagnostics; no ordinary business editing screen. |

**Example:** Migration 012 adds sheet workflow tables once. Refreshing the UI does not reapply it or reseed business data.

### Why several tables can look like copies

| Similar-looking records | Why both exist |
|---|---|
| `source_headers` and `header_confirmations` | Source facts per extraction versus a protected copy of the confirmed interpretation. |
| `sheet_workflows` and `header_confirmations` | Current gate/pointer versus saved historical snapshots. |
| `sheet_mapping_runs.rows_json` and `mapping_decisions` | Work in progress/proposals versus official reviewed outcomes in the current sheet workflow. |
| `mapping_decisions` and `approved_snapshot_json` | Current per-header decision view versus a protected whole-sheet revision used by old exports. |
| `mapping_decisions` and `approved_mapping_memory` | Reviewed answers versus the evidence prepared for fast future matching. |
| `canonical_aliases` and `tier3_mapping_registry` | Dictionary wording for search versus separately reviewed exact-match knowledge. |
| `tier3_mapping_staging` and `tier3_mapping_registry` | Awaiting review versus permitted future reuse. |
| `audit_events` and run snapshots | Individual recorded actions versus the approved result of a particular sheet revision. |

None of these tables is a full provider master table. One upload can contain thousands of business rows while SQL has one file row, several sheet rows and a modest number of header rows with limited samples. The full source remains in local file storage.

### Actual keys versus JSON references

A foreign key lets SQL reject a link to a missing parent. JSON references are checked by application code; SQL does not automatically enforce each ID inside `rows_json` as a foreign key.

```text
SQL-enforced chain:
source_sheets.source_file_id → source_files.source_file_id
source_headers.source_sheet_id → source_sheets.source_sheet_id
mapping_decisions.source_header_id → source_headers.source_header_id
mapping_decisions.standardized_col_id → canonical_columns.canonical_id
mapping_decisions.lob_target_id → lob_targets.lob_target_id

Application/JSON connections:
sheet_mapping_runs.rows_json[*].source_header_id → source header identity
approved_snapshot_json → fixed headers, decisions, metrics and checks
snapshot_json.reused_from → earlier confirmation/file identity
provenance_json → model, memory, index and policy evidence
```

Names such as `standardized_col_id` and `canonical_id` refer to the same type of business field ID in different tables. The different names do not mean there are two canonical dictionaries.

## Reusing reviewed work

### The two kinds of reuse

| Reuse | Question | Main tables |
|---|---|---|
| Header reuse | “Do we already know which row contains labels for this identical file?” | `header_confirmations`, `sheet_workflows`, source tables. |
| Mapping memory | “Has a person already reviewed what this column means in a usable context?” | `approved_mapping_memory`, `structure_fingerprints`, `tier3_mapping_registry`. |

A saved header row is not a mapping approval. A saved draft is not reviewed memory.

### The four tiers, in order

```mermaid
flowchart TD
  T0["Tier 0<br/>same ordered header layout and position"] -->|No answer| T1["Tier 1<br/>same roster context and cleaned header"]
  T1 -->|No answer| T2["Tier 2<br/>similar header layout and same cleaned header"]
  T2 -->|No answer| T3["Tier 3<br/>reviewed header dictionary in a matching scope"]
  T3 -->|No answer| AI["Semantic candidates and model/manual review"]
  T0 -->|Agreement| Match["Draft proposal; still needs this sheet's approval"]
  T1 -->|Agreement| Match
  T2 -->|Agreement| Match
  T3 -->|Agreement| Match
  T0 -->|Conflict| Human["Stop for human investigation"]
  T1 -->|Conflict| Human
  T2 -->|Conflict| Human
  T3 -->|Conflict| Human
```

All selected trusted answers must agree on decision kind, canonical and output target. Three votes for one answer and one vote for another still mean conflict. AI does not pick a winner among conflicting approved answers.

### Tier 0: same layout and position

```text
Earlier reviewed:  A=NPI | B=First Name | C=Zip
New sheet:        A=NPI | B=First Name | C=Zip
                           ↓
Same ordered signature; reuse the reviewed outcome for each position.
```

`structure_fingerprints` stores the layout signature, including order, blank labels and duplicate counts. `approved_mapping_memory` links that layout to reviewed column outcomes.

Tier 0 can work across states/providers within the same output schema. The exact layout is strong evidence in the current design; it is not strict provider isolation.

Duplicates can be safe here: in an identical reviewed layout, `Address` in A can mean AddressLine1 and `Address` in B can mean AddressLine2.

### Tier 1: same roster context, changed layout

Filename convention:

```text
LOB_STATE_ROSTERID_PROVIDER_YYYYMMDDTHHMMSS.ext
MEDICAID_TX_R1001_ExampleCare_20261018T090000.csv
```

Tier 1 uses `MEDICAID + TX + R1001 + ExampleCare`; it ignores the timestamp so later deliveries can match.

```text
Earlier: NPI | First Name | Zip
Later:   Zip | NPI | First Name | Extra
Same context, same cleaned label npi → Tier 1 can help after Tier 0 misses.
```

The filename needs exactly five underscore-separated parts, a valid two-letter state and a valid timestamp. Missing context and extra underscores are not guessed. Selecting the Medicaid output supplies LOB context, but does not invent a valid Tier 1 roster key.

`provider_name` here is the source organization part of the filename. It is not automatically a person's name taken from the data rows.

### Tier 2: similar layouts

Tier 2 compares header counts, keeping duplicates in the count. The default minimum is `.85`.

```text
Earlier: npi ×1, address ×1, city ×1
Now:     npi ×1, address ×2, city ×1

Shared counts = min(1,1) + min(1,2) + min(1,1) = 3
Combined counts = max(1,1) + max(1,2) + max(1,1) = 4
Overlap = 3/4 = .75 → below .85 → this layout does not qualify.
```

Another example: 28 shared counts out of 29 combined counts gives `.9655`, which qualifies.

A similar layout does not invent an answer for an unknown column. The column still needs the same normalized label and usable reviewed evidence in the selected layouts. Conflicting outcomes stop reuse.

### Tier 3: the reviewed dictionary

`tier3_mapping_registry` is the runtime dictionary. A record might say:

```text
Cleaned header: npi type 1
Output schema: Medicaid Provider Demographics V1
Meaning: PROVIDER_NPI → NPI
Scope: MEDICAID / TX / ExampleCare
Active: yes
```

Matching tries the most specific applicable scope: LOB/state/provider, then LOB/state, then LOB, then global within the same output schema. A conflict at the most specific matching level does not fall back to a broader convenient answer.

**Catalogue aliases and Tier 3 are separate.** An alias enriches field definitions and semantic search. It is not automatically approved registry knowledge. A new AI discovery goes to `tier3_mapping_staging`; a person must separately approve it for registry use.

### Blank labels, negatives and stale evidence

| Situation | Behavior |
|---|---|
| Blank or repeated label without exact Tier 0 evidence | Do not guess through broader tiers/models; inspect it manually. |
| Human-approved NO_VALID_MAPPING | Can become negative memory: “leave this column unmapped in this context.” |
| Draft model suggestion | Not trusted mapping memory. It may be a pending discovery. |
| Old decision no longer usable under current definitions/source | Excluded or invalidated by the relevant checks. |
| Current header's own saved answer | Not counted as independent supporting memory for itself. |

Memory does not retrain Qwen or change its weights. It saves reviewed facts in SQL and applies comparison rules.

## Appendix: the SQL-enforced relationships

This list was checked against SQL Server schema metadata during this documentation update. It lists foreign keys, not every logical relationship inside JSON. All names belong to the `agent_mapper` schema.

| Child field | Must point to parent field |
|---|---|
| `approved_mapping_memory.canonical_id` | `canonical_columns.canonical_id` |
| `approved_mapping_memory.catalogue_version_id` | `catalogue_versions.catalogue_version_id` |
| `approved_mapping_memory.lob_target_id` | `lob_targets.lob_target_id` |
| `approved_mapping_memory.mapping_decision_id` | `mapping_decisions.mapping_decision_id` |
| `approved_mapping_memory.source_header_id` | `source_headers.source_header_id` |
| `approved_mapping_memory.structure_fingerprint_id` | `structure_fingerprints.structure_fingerprint_id` |
| `audit_events.catalogue_version_id` | `catalogue_versions.catalogue_version_id` |
| `canonical_aliases.canonical_id` | `canonical_columns.canonical_id` |
| `canonical_columns.default_lob_target_id` | `lob_targets.lob_target_id` |
| `canonical_embeddings.canonical_id` | `canonical_columns.canonical_id` |
| `canonical_embeddings.semantic_index_version_id` | `semantic_index_versions.semantic_index_version_id` |
| `canonical_lob_applicability.canonical_id` | `canonical_columns.canonical_id` |
| `canonical_lob_applicability.lob_target_id` | `lob_targets.lob_target_id` |
| `canonical_transformation_rules.canonical_id` | `canonical_columns.canonical_id` |
| `header_confirmations.source_sheet_id` | `source_sheets.source_sheet_id` |
| `lob_targets.output_schema_id` | `output_schemas.output_schema_id` |
| `lob_targets.vector_canonical_id` | `canonical_columns.canonical_id` |
| `mapping_decisions.catalogue_version_id` | `catalogue_versions.catalogue_version_id` |
| `mapping_decisions.lob_target_id` | `lob_targets.lob_target_id` |
| `mapping_decisions.source_header_id` | `source_headers.source_header_id` |
| `mapping_decisions.standardized_col_id` | `canonical_columns.canonical_id` |
| `semantic_index_versions.catalogue_version_id` | `catalogue_versions.catalogue_version_id` |
| `sheet_mapping_runs.catalogue_version_id` | `catalogue_versions.catalogue_version_id` |
| `sheet_mapping_runs.source_sheet_id` | `source_sheets.source_sheet_id` |
| `model_call_captures.run_id` | `sheet_mapping_runs.run_id` |
| `sheet_workflows.source_sheet_id` | `source_sheets.source_sheet_id` |
| `source_files.output_schema_id` | `output_schemas.output_schema_id` |
| `source_headers.source_sheet_id` | `source_sheets.source_sheet_id` |
| `source_sheets.source_file_id` | `source_files.source_file_id` |
| `structure_fingerprints.source_sheet_id` | `source_sheets.source_sheet_id` |
| `tier3_mapping_registry.approved_from_staging_id` | `tier3_mapping_staging.tier3_staging_id` |
| `tier3_mapping_registry.canonical_id` | `canonical_columns.canonical_id` |
| `tier3_mapping_registry.lob_target_id` | `lob_targets.lob_target_id` |
| `tier3_mapping_registry.output_schema_id` | `output_schemas.output_schema_id` |
| `tier3_mapping_staging.canonical_id` | `canonical_columns.canonical_id` |
| `tier3_mapping_staging.lob_target_id` | `lob_targets.lob_target_id` |
| `tier3_mapping_staging.output_schema_id` | `output_schemas.output_schema_id` |
| `tier3_mapping_staging.semantic_index_version_id` | `semantic_index_versions.semantic_index_version_id` |
| `tier3_mapping_staging.source_header_id` | `source_headers.source_header_id` |
| `tier3_mapping_staging.source_mapping_decision_id` | `mapping_decisions.mapping_decision_id` |

The complete [read-only SQL walkthrough](../AGENT-MAPPER-EXPLAINED.md#9-a-complete-example-and-sql) follows a file through these tables.

[Next: complete worked example](07-worked-example.md)

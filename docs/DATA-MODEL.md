# Agent-Mapper data model

Checked 20 October 2026 against the running SQL Server schema and current backend code.
Database: `agent_parser`. Schema: `agent_mapper`. **24 tables, 40 foreign keys.**

[Open the interactive table map](ui/data-model.html) · [Main guide](AGENT-MAPPER-EXPLAINED.md) · [All guides](guide/README.md)

Start with the flow below. The grouped diagrams explain the main relationships. The final sections contain every foreign key and every physical column, so you can look up details without reading the whole reference.

## V2 catalogue update — 27 October 2026

V2 now has 43 field definitions. TIN, PROVIDER_TYPE, Directory Print Indicator, Age Restrictions
and separate billing addresses use the same table relationships shown here. Migrations 017/018
add or update catalogue rows, aliases, allowed targets and value rules, then create a new catalogue
version. Rebuilding the local index creates matching search vectors. No new physical tables or
foreign keys are needed. Existing mapping, approved-memory and Tier-3 references keep their stable
IDs; saved historical snapshots remain unchanged.

[Field names, examples and the UI-to-table flow](V2-CATALOGUE-AMENDMENTS.md).

## Candidate search update — 25 October 2026

Hybrid search adds no table or foreign key. `canonical_columns` supplies clearer meanings; `canonical_aliases` supplies alternate words. Output/applicability tables scope both searches. `canonical_embeddings` and `semantic_index_versions` supply compatible vectors. BM25/RRF run in Python. `sheet_mapping_runs.rows_json` saves branch ranks/scores, RRF and method; `mapping_decisions.provenance_json` retains evidence on approval. Query/index identity is `v3-header-rrf10`. Migration 016 records meanings/catalogue changes; rebuild stores compatible canonical vectors.

[Examples, window 10 and table flow](guide/09-hybrid-candidate-search.md).

## What one upload becomes

```mermaid
flowchart LR
  File["1. Upload<br/>source_files + source_sheets"] --> Header["2. Extract and confirm<br/>source_headers + fingerprints<br/>workflow + confirmation"]
  Header --> Run["3. Mapping run<br/>sheet_mapping_runs<br/>saved progress and draft choices"]
  Run --> Calls["Optional AI evidence<br/>model_call_captures"]
  Run --> Review["4. Human approval<br/>mapping_decisions + fixed run snapshot"]
  Review --> Memory["5. Reviewed memory<br/>approved_mapping_memory"]
  Memory --> Next["Later file: tiers 0–2"]
  Run --> Stage["Optional discovery<br/>tier3_mapping_staging"]
  Stage --> Separate["Separate knowledge approval"]
  Separate --> Registry["tier3_mapping_registry<br/>later Tier 3 lookup"]
```

This is **business flow**, not a list of foreign keys. Approval does not create provider data rows in these tables: it saves how columns should be interpreted. Original Excel/CSV bytes remain in local file storage.

## How to read the keys and lines

| Term | Plain meaning | Example |
|---|---|---|
| PK | Identifies one exact record. | source_file_id identifies an upload. |
| FK | SQL checks that the referenced parent exists. | A sheet's source_file_id must identify an existing file. |
| One-to-many | One parent can have several children. | A file can contain several sheets. |
| One-to-zero-or-one | At most one child row for this parent. | A sheet has at most one current sheet_workflows row. |
| Nullable FK | The parent link may be empty. | NO_VALID_MAPPING can have no canonical or target. |
| JSON reference | An ID stored inside JSON; backend code manages it. | rows_json contains source_header_id values. |

In the ER diagrams, `||` means exactly one parent, `|o` means an optional parent, `o{` means zero or many children, and `o|` means zero or one child. All lines inside an ER diagram are real SQL foreign keys. The business-flow diagrams use arrows to explain actions.

An FK checks **existence**, not every business rule. The backend separately checks the selected output schema, current extraction, active definitions, compatible target, reviewer action, and optimistic version numbers.

## Table groups and their place in the app

| Group | Tables | What you see |
|---|---|---|
| Output definitions | `output_schemas`, `canonical_columns`, `lob_targets`, `canonical_aliases`, `canonical_lob_applicability`, `canonical_transformation_rules`, `catalogue_versions` | Canonical Columns and output selection |
| Incoming structure | `source_files`, `source_sheets`, `source_headers`, `sheet_workflows`, `header_confirmations`, `structure_fingerprints` | Header Detection History and row preview |
| Mapping and evidence | `sheet_mapping_runs`, `model_call_captures`, `mapping_decisions`, `audit_events` | Workspace, Mapping History, approval and AI popups |
| Reviewed knowledge | `approved_mapping_memory`, `tier3_mapping_staging`, `tier3_mapping_registry` | Future memory matching and Settings knowledge review |
| Search and rules | `semantic_index_versions`, `canonical_embeddings`, `mapping_policy_versions`, `applied_scripts` | Settings, Top-K search and deterministic guardrails |

## 1. File, sheet, header and reviewed decision

A CSV has one logical sheet; Excel can have several. Each extraction keeps one source_headers row for each physical column, including duplicates and blanks.

```mermaid
erDiagram
    source_files {
        uniqueidentifier source_file_id PK
        varchar output_schema_id FK
    }
    source_sheets {
        uniqueidentifier source_sheet_id PK
        uniqueidentifier source_file_id FK
    }
    source_headers {
        uniqueidentifier source_header_id PK
        uniqueidentifier source_sheet_id FK
    }
    sheet_workflows {
        uniqueidentifier source_sheet_id PK, FK
    }
    header_confirmations {
        uniqueidentifier confirmation_id PK
        uniqueidentifier source_sheet_id FK
    }
    structure_fingerprints {
        uniqueidentifier structure_fingerprint_id PK
        uniqueidentifier source_sheet_id FK
    }
    sheet_mapping_runs {
        uniqueidentifier run_id PK
        uniqueidentifier source_sheet_id FK
        uniqueidentifier catalogue_version_id FK
    }
    model_call_captures {
        char request_id PK
        uniqueidentifier run_id FK
    }
    mapping_decisions {
        uniqueidentifier mapping_decision_id PK
        uniqueidentifier source_header_id FK
        varchar standardized_col_id FK
        varchar lob_target_id FK
        uniqueidentifier catalogue_version_id FK
    }
    approved_mapping_memory {
        uniqueidentifier memory_entry_id PK
        uniqueidentifier mapping_decision_id FK
        uniqueidentifier source_header_id FK
        uniqueidentifier structure_fingerprint_id FK
        varchar canonical_id FK
        varchar lob_target_id FK
        uniqueidentifier catalogue_version_id FK
    }
    mapping_decisions ||--o{ approved_mapping_memory : mapping_decision_id
    source_headers ||--o{ approved_mapping_memory : source_header_id
    structure_fingerprints ||--o{ approved_mapping_memory : structure_fingerprint_id
    source_sheets ||--o{ header_confirmations : source_sheet_id
    source_headers ||--o| mapping_decisions : source_header_id
    sheet_mapping_runs ||--o{ model_call_captures : run_id
    source_sheets ||--o{ sheet_mapping_runs : source_sheet_id
    source_sheets ||--o| sheet_workflows : source_sheet_id
    source_sheets ||--o{ source_headers : source_sheet_id
    source_files ||--o{ source_sheets : source_file_id
    source_sheets ||--o{ structure_fingerprints : source_sheet_id
```

Read the hierarchy as: **upload → sheet → extraction columns → reviewed decisions → reusable memory**.

- `sheet_workflows` is the current gate: which extraction is confirmed or rejected.
- `header_confirmations` keeps fixed confirmation snapshots across extractions.
- `sheet_mapping_runs` stores drafts, progress and fixed approved reports. Multiple M revisions can share the same H extraction.
- `mapping_decisions` has no run_id column. A run connects to its reviewed results through its sheet/extraction/header IDs and its approved JSON snapshot.
- `approved_mapping_memory` can retain different decision revision evidence. A mapping decision can therefore have several memory rows over time.

## 2. Meaning, output schema, and repeating targets

```mermaid
erDiagram
    output_schemas {
        varchar output_schema_id PK
    }
    canonical_columns {
        varchar canonical_id PK
        varchar default_lob_target_id FK
    }
    lob_targets {
        varchar lob_target_id PK
        varchar output_schema_id FK
        varchar vector_canonical_id FK
    }
    canonical_aliases {
        uniqueidentifier alias_id PK
        varchar canonical_id FK
    }
    canonical_lob_applicability {
        varchar canonical_id PK, FK
        varchar lob_target_id PK, FK
    }
    canonical_transformation_rules {
        varchar canonical_id PK, FK
    }
    catalogue_versions {
        uniqueidentifier catalogue_version_id PK
    }
    canonical_columns ||--o{ canonical_aliases : canonical_id
    lob_targets |o--o{ canonical_columns : default_lob_target_id
    canonical_columns ||--o{ canonical_lob_applicability : canonical_id
    lob_targets ||--o{ canonical_lob_applicability : lob_target_id
    canonical_columns ||--o| canonical_transformation_rules : canonical_id
    output_schemas |o--o{ lob_targets : output_schema_id
    canonical_columns |o--o{ lob_targets : vector_canonical_id
```

`canonical_columns` is the business meaning; `lob_targets` is the output name. A canonical reaches an output schema through its default/allowed targets; it has no direct output_schema_id column.

The two directions between canonical_columns and lob_targets are intentional:

```text
Canonical PROVIDER_LANGUAGE
  default_lob_target_id ──> wildcard target Provider_language_*

Concrete target Provider_language_42
  vector_canonical_id ────> canonical PROVIDER_LANGUAGE
  vector_occurrence = 42
```

The wildcard definition has no vector owner/occurrence pair. Generated instances do. Scalar alternatives are explicit rows in canonical_lob_applicability; generated vector targets are checked using their owner/slot instead of adding unlimited applicability rows.

Creating slot 42 creates a **lob_targets record**, not a new physical SQL column. It creates no new canonical or embedding and does not bump the catalogue version. Positive SQL bigint and upload-width limits still apply.

## 3. Reviewed knowledge and local search

```mermaid
erDiagram
    source_headers {
        uniqueidentifier source_header_id PK
        uniqueidentifier source_sheet_id FK
    }
    mapping_decisions {
        uniqueidentifier mapping_decision_id PK
        uniqueidentifier source_header_id FK
        varchar standardized_col_id FK
        varchar lob_target_id FK
        uniqueidentifier catalogue_version_id FK
    }
    approved_mapping_memory {
        uniqueidentifier memory_entry_id PK
        uniqueidentifier mapping_decision_id FK
        uniqueidentifier source_header_id FK
        uniqueidentifier structure_fingerprint_id FK
        varchar canonical_id FK
        varchar lob_target_id FK
        uniqueidentifier catalogue_version_id FK
    }
    structure_fingerprints {
        uniqueidentifier structure_fingerprint_id PK
        uniqueidentifier source_sheet_id FK
    }
    canonical_columns {
        varchar canonical_id PK
        varchar default_lob_target_id FK
    }
    lob_targets {
        varchar lob_target_id PK
        varchar output_schema_id FK
        varchar vector_canonical_id FK
    }
    catalogue_versions {
        uniqueidentifier catalogue_version_id PK
    }
    semantic_index_versions {
        uniqueidentifier semantic_index_version_id PK
        uniqueidentifier catalogue_version_id FK
    }
    canonical_embeddings {
        uniqueidentifier canonical_embedding_id PK
        uniqueidentifier semantic_index_version_id FK
        varchar canonical_id FK
    }
    tier3_mapping_staging {
        uniqueidentifier tier3_staging_id PK
        varchar canonical_id FK
        varchar lob_target_id FK
        uniqueidentifier source_mapping_decision_id FK
        uniqueidentifier source_header_id FK
        uniqueidentifier semantic_index_version_id FK
        varchar output_schema_id FK
    }
    tier3_mapping_registry {
        uniqueidentifier tier3_mapping_id PK
        varchar canonical_id FK
        varchar lob_target_id FK
        uniqueidentifier approved_from_staging_id FK
        varchar output_schema_id FK
    }
    output_schemas {
        varchar output_schema_id PK
    }
    canonical_columns |o--o{ approved_mapping_memory : canonical_id
    catalogue_versions ||--o{ approved_mapping_memory : catalogue_version_id
    lob_targets |o--o{ approved_mapping_memory : lob_target_id
    mapping_decisions ||--o{ approved_mapping_memory : mapping_decision_id
    source_headers ||--o{ approved_mapping_memory : source_header_id
    structure_fingerprints ||--o{ approved_mapping_memory : structure_fingerprint_id
    lob_targets |o--o{ canonical_columns : default_lob_target_id
    canonical_columns ||--o{ canonical_embeddings : canonical_id
    semantic_index_versions ||--o{ canonical_embeddings : semantic_index_version_id
    output_schemas |o--o{ lob_targets : output_schema_id
    canonical_columns |o--o{ lob_targets : vector_canonical_id
    canonical_columns |o--o{ mapping_decisions : standardized_col_id
    catalogue_versions |o--o{ mapping_decisions : catalogue_version_id
    lob_targets |o--o{ mapping_decisions : lob_target_id
    source_headers ||--o| mapping_decisions : source_header_id
    catalogue_versions ||--o{ semantic_index_versions : catalogue_version_id
    tier3_mapping_staging ||--o| tier3_mapping_registry : approved_from_staging_id
    canonical_columns |o--o{ tier3_mapping_registry : canonical_id
    lob_targets |o--o{ tier3_mapping_registry : lob_target_id
    output_schemas |o--o{ tier3_mapping_registry : output_schema_id
    canonical_columns |o--o{ tier3_mapping_staging : canonical_id
    lob_targets |o--o{ tier3_mapping_staging : lob_target_id
    output_schemas |o--o{ tier3_mapping_staging : output_schema_id
    semantic_index_versions |o--o{ tier3_mapping_staging : semantic_index_version_id
    mapping_decisions |o--o{ tier3_mapping_staging : source_mapping_decision_id
    source_headers |o--o{ tier3_mapping_staging : source_header_id
```

The lines can look busy here because evidence has several independent parents. Examples:

- Memory knows which reviewed decision and source layout supported an answer.
- A staging discovery may come from a model/header without an approved mapping decision. Its optional links permit that path.
- A registry row must point to the staging row it was approved from. That staging link is unique: at most one registry row refers to a particular staging row.
- Each search index belongs to one catalogue version. Each embedding belongs to both an index and a canonical.
- Business field vectors live in canonical_columns/lob_targets. Numerical search vectors live in canonical_embeddings. They serve different purposes.

## 4. History, rules, and setup

```mermaid
erDiagram
    catalogue_versions {
        uniqueidentifier catalogue_version_id PK
    }
    audit_events {
        uniqueidentifier audit_event_id PK
        uniqueidentifier catalogue_version_id FK
    }
    mapping_policy_versions {
        uniqueidentifier policy_version_id PK
    }
    applied_scripts {
        varchar kind PK
        varchar version PK
    }
    catalogue_versions |o--o{ audit_events : catalogue_version_id
```

Two tables have **no physical foreign keys**:

| Table | How it still participates |
|---|---|
| mapping_policy_versions | Backend loads the policy and stores its identity/check evidence in run and decision JSON. |
| applied_scripts | Migration runner records installed script versions and checksums; it is not part of a provider upload hierarchy. |

Audit events have a real optional catalogue-version FK. Their generic entity_type/entity_id pair identifies the affected business object in application code; it is not a foreign key to every possible table.

## Follow Language 42 through the tables

All short IDs below are teaching labels. Real file/sheet/header/run IDs are UUIDs; target IDs are strings.

| Step | Table and teaching record | What it means |
|---|---|---|
| Select V2 | output_schemas: MEDICAID_PROVIDER_DEMOGRAPHICS_V2 | This delivery uses repeating-field output rules. |
| Upload | source_files F1 → V2; source_sheets S1 → F1 | S1 belongs to this upload. |
| Extract | source_headers H42 → S1, raw_header=Language_42 | One physical column; original spelling stays intact. |
| Identify layout | structure_fingerprints FP1 → S1/H1 | Records the extracted layout, including order/duplicates. |
| Confirm | header_confirmations C1 → S1/H1; sheet_workflows points to confirmed revision 1 | Mapping is now permitted for this extraction. |
| Create run | sheet_mapping_runs RUN1 → S1/Catalogue C17 | M1 rows_json includes H42 and progress. |
| Choose meaning | canonical_columns medicaid.v2.provider_language | field_type=vector; template=Provider_language_*. |
| Resolve number | lob_targets LT42 → the Language canonical | Name Provider_language_42; vector_occurrence=42. Existing instance is reused. |
| Save draft | RUN1.rows_json stores H42 + canonical ID + LT42 | Saved choice, still no approval. |
| Approve sheet | mapping_decisions D42 → H42 + canonical + LT42; RUN1 fixed snapshot | Human-reviewed result for this delivery. |
| Build reviewed memory | approved_mapping_memory MEM42 → D42/H42/FP1/catalogue | Future compatible files can use this reviewed fact. |
| Explain history | audit_events identifies RUN1/sheet/decision in event fields/JSON | Shows who performed the relevant operations. |

If JEV or Qwen was needed, model_call_captures links the actual batch to RUN1. Its header_ids_json list can include H42 and other headers. Memory-resolved columns have no new model call.

There is no separate Languages table and no source-provider row inserted for English/French. The current product stores column mappings and bounded context, not a transformed roster.

## Connections stored in JSON, not enforced by SQL

| Location | Connected facts | Who checks it? |
|---|---|---|
| sheet_workflows.confirmed_revision | Current source_sheets extraction and matching confirmation | Workflow service. The revision integer is not an FK. |
| header_confirmations.snapshot_json | Header IDs, row and sheet/source details | Confirmation/reuse logic. |
| sheet_mapping_runs.rows_json | source header ID, canonical, target, candidates, rule and model evidence | Save/checkpoint/approval validation. |
| sheet_mapping_runs.approved_snapshot_json | Fixed copy of the reviewed report | Approval transaction and immutable snapshot trigger. |
| sheet_mapping_runs.config_json | File, extraction, policy, model settings and inherited revision links | Run creation/revision logic. |
| model_call_captures.header_ids_json | Several source headers in one batch | Capture writer and run-scoped read APIs. |
| catalogue_versions.snapshot_json | Definitions, aliases, applicability, output configuration | Catalogue snapshot/version code. |
| mapping_decisions.provenance_json | Supporting memory, index/model and policy evidence | Deterministic rule checks and approval. |
| audit_events.entity_type/entity_id and JSON | Different kinds of affected objects | Audit writer; no universal entity FK. |

This is why a JSON ID should not be drawn as an extra SQL FK. SQL alone does not prove that a run's nested header IDs all belong to its current extraction.

## Which action reads or changes which group?

| Action | Reads | Creates or updates |
|---|---|---|
| Header preview/scoring | File bytes + source/workflow; active canonical names/aliases | No business table writes or model call. Scores/reasons are returned, not stored in a new score table. |
| Extract Headers | Local file + chosen row | Source headers/sheet extraction, fingerprint, status/audit as applicable. |
| Save Header | Current extraction | Confirmation snapshot + workflow gate + audit. |
| Start/resume mapping | Confirmed source, catalogue, tiers, index, policy | Run progress/draft; actual model captures and discoveries when applicable. |
| Resolve vector occurrence | Canonical/template/header and existing slots | Missing numbered lob_targets instance; later draft/checkpoint stores its selection. |
| Save Draft | Current source/run and valid choices | Run rows_json/edit_version + audit. No approved memory yet. |
| Approve File Mapping | Whole sheet, catalogue and current guardrails | Decisions + memory + fixed run snapshot + audit, together. |
| Approve Tier 3 discovery | Pending staging/scope/definitions | Staging review + registry + audit. Separate from sheet approval. |
| Edit catalogue | Definitions, aliases and allowed pairs | Catalogue rows + immutable version snapshot + audit; semantic index can become stale. |
| Rebuild Index | Current definitions and local embedding model | Index version + embedding bytes. |
| Inspect model popup/download | Existing run/captures | No new inference or business writes. |

## All 40 SQL joins

Read each row as **child.column → parent.column**. Required means the child must store a parent ID. The last column gives the maximum reverse cardinality allowed by an unfiltered unique key. Application rules can be stricter.

| Child FK | Parent PK/key | Parent link required? | Children per parent |
|---|---|---|---|
| `approved_mapping_memory.canonical_id` | `canonical_columns.canonical_id` | No | zero or many |
| `approved_mapping_memory.catalogue_version_id` | `catalogue_versions.catalogue_version_id` | Yes | zero or many |
| `approved_mapping_memory.lob_target_id` | `lob_targets.lob_target_id` | No | zero or many |
| `approved_mapping_memory.mapping_decision_id` | `mapping_decisions.mapping_decision_id` | Yes | zero or many |
| `approved_mapping_memory.source_header_id` | `source_headers.source_header_id` | Yes | zero or many |
| `approved_mapping_memory.structure_fingerprint_id` | `structure_fingerprints.structure_fingerprint_id` | Yes | zero or many |
| `audit_events.catalogue_version_id` | `catalogue_versions.catalogue_version_id` | No | zero or many |
| `canonical_aliases.canonical_id` | `canonical_columns.canonical_id` | Yes | zero or many |
| `canonical_columns.default_lob_target_id` | `lob_targets.lob_target_id` | No | zero or many |
| `canonical_embeddings.canonical_id` | `canonical_columns.canonical_id` | Yes | zero or many |
| `canonical_embeddings.semantic_index_version_id` | `semantic_index_versions.semantic_index_version_id` | Yes | zero or many |
| `canonical_lob_applicability.canonical_id` | `canonical_columns.canonical_id` | Yes | zero or many |
| `canonical_lob_applicability.lob_target_id` | `lob_targets.lob_target_id` | Yes | zero or many |
| `canonical_transformation_rules.canonical_id` | `canonical_columns.canonical_id` | Yes | zero or one |
| `header_confirmations.source_sheet_id` | `source_sheets.source_sheet_id` | Yes | zero or many |
| `lob_targets.output_schema_id` | `output_schemas.output_schema_id` | No | zero or many |
| `lob_targets.vector_canonical_id` | `canonical_columns.canonical_id` | No | zero or many |
| `mapping_decisions.standardized_col_id` | `canonical_columns.canonical_id` | No | zero or many |
| `mapping_decisions.catalogue_version_id` | `catalogue_versions.catalogue_version_id` | No | zero or many |
| `mapping_decisions.lob_target_id` | `lob_targets.lob_target_id` | No | zero or many |
| `mapping_decisions.source_header_id` | `source_headers.source_header_id` | Yes | zero or one |
| `model_call_captures.run_id` | `sheet_mapping_runs.run_id` | Yes | zero or many |
| `semantic_index_versions.catalogue_version_id` | `catalogue_versions.catalogue_version_id` | Yes | zero or many |
| `sheet_mapping_runs.catalogue_version_id` | `catalogue_versions.catalogue_version_id` | Yes | zero or many |
| `sheet_mapping_runs.source_sheet_id` | `source_sheets.source_sheet_id` | Yes | zero or many |
| `sheet_workflows.source_sheet_id` | `source_sheets.source_sheet_id` | Yes | zero or one |
| `source_files.output_schema_id` | `output_schemas.output_schema_id` | No | zero or many |
| `source_headers.source_sheet_id` | `source_sheets.source_sheet_id` | Yes | zero or many |
| `source_sheets.source_file_id` | `source_files.source_file_id` | Yes | zero or many |
| `structure_fingerprints.source_sheet_id` | `source_sheets.source_sheet_id` | Yes | zero or many |
| `tier3_mapping_registry.approved_from_staging_id` | `tier3_mapping_staging.tier3_staging_id` | Yes | zero or one |
| `tier3_mapping_registry.canonical_id` | `canonical_columns.canonical_id` | No | zero or many |
| `tier3_mapping_registry.lob_target_id` | `lob_targets.lob_target_id` | No | zero or many |
| `tier3_mapping_registry.output_schema_id` | `output_schemas.output_schema_id` | No | zero or many |
| `tier3_mapping_staging.canonical_id` | `canonical_columns.canonical_id` | No | zero or many |
| `tier3_mapping_staging.lob_target_id` | `lob_targets.lob_target_id` | No | zero or many |
| `tier3_mapping_staging.output_schema_id` | `output_schemas.output_schema_id` | No | zero or many |
| `tier3_mapping_staging.semantic_index_version_id` | `semantic_index_versions.semantic_index_version_id` | No | zero or many |
| `tier3_mapping_staging.source_mapping_decision_id` | `mapping_decisions.mapping_decision_id` | No | zero or many |
| `tier3_mapping_staging.source_header_id` | `source_headers.source_header_id` | No | zero or many |

All 40 current foreign keys are enabled, trusted, and use NO ACTION on delete. Deleting a parent does not automatically delete its children. Normal UI flows retain history rather than exposing blanket deletes.

## Important uniqueness and history rules

| Rule | Why it matters |
|---|---|
| One source_sheets row per file + sheet_index | Worksheet identity is stable. |
| One source_headers row per sheet + extraction_revision + column_index | Duplicate text stays separate, and old extractions remain identifiable. |
| One header confirmation per sheet + extraction_revision | Saving the same extraction does not create competing copies. |
| One mapping M number per sheet | H1/M1 and H1/M2 are separate runs. Save Draft updates M1, not a new M number. |
| One embedding per index + canonical | Each canonical has one vector within an index version. |
| One concrete target per vector_canonical_id + vector_occurrence | Two concurrent requests for Language_42 reuse one target record. |
| One target name per output schema | The same output name cannot silently represent two definitions in the same schema. |
| One pending discovery per non-null discovery_key | Repeated pending discoveries can increase occurrence_count rather than create duplicates. |

Vector target collisions are **sheet validation**, not a global SQL ban on reuse. Different files can all use Provider_language_42; two columns in one reviewed sheet must not compete for that same slot. Scalar duplicate review rules and supported overrides remain separate.

Triggers preserve audit events, catalogue snapshots, header confirmations, completed model captures, and approved run snapshots. Policy identity/configuration is protected while the controlled active flag can change. Catalogue version insertion marks older semantic indexes stale. See the source migrations for the exact trigger conditions.

## Every table: purpose, keys and physical columns

Expand only the table you need. Types/nullability/defaults below come from SQL metadata. These are definitions, not exported provider records. JSON columns remain text with SQL JSON checks; SQL does not automatically create nested foreign keys.


### Output definitions


<details>
<summary><strong>output_schemas</strong> — The output agreement</summary>

**One row:** One output version shared by many files/targets.

**Purpose:** Names the versioned destination layout chosen before upload.

**UI:** LOB Output selector and file/output identity.

**Primary key:** `output_schema_id`.

**Example meaning:** Changing the selector before upload creates no source-file record by itself.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `output_schema_id` | `varchar(80)` | PK  | No | Selected/owning output definition; nullable supports legacy/unscoped records. |
| `source_lob` | `varchar(80)` | — | No | — |
| `schema_name` | `varchar(120)` | — | No | — |
| `version` | `int` | — | No | — |
| `active` | `bit` | — | No | Default: `((1))`. |
| `is_demo` | `bit` | — | No | Default: `((0))`. |
| `source_manifest_hash` | `char(64)` | — | Yes | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>canonical_columns</strong> — The business meanings</summary>

**One row:** One canonical field shared by many files; V1 has 33 frozen canonical/target pairs.

**Purpose:** Defines standardized field meanings independently of incoming labels.

**UI:** Canonical Columns, mapping dropdowns, candidate definitions and validation.

**Primary key:** `canonical_id`.

**Example meaning:** Rendering NPI and NPI 1 may describe the same meaning. Label text need not equal canonical spelling.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `canonical_id` | `varchar(80)` | PK  | No | — |
| `canonical_name` | `nvarchar(120)` | — | No | — |
| `description` | `nvarchar(1000)` | — | No | — |
| `domain` | `nvarchar(80)` | — | No | — |
| `data_type` | `varchar(40)` | — | No | — |
| `active` | `bit` | — | No | Default: `((1))`. |
| `is_synthetic` | `bit` | — | No | Default: `((0))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `business_definition` | `nvarchar(4000)` | — | No | Default: `('')`. |
| `negative_keywords_json` | `nvarchar(max)` | — | No | Default: `('[]')`. |
| `example_values_json` | `nvarchar(max)` | — | No | Default: `('[]')`. |
| `default_lob_target_id` | `varchar(80)` | FK → lob_targets.lob_target_id | Yes | — |
| `field_type` | `varchar(6)` | — | No | scalar or vector; controls whether a meaning may repeat. Default: `('scalar')`. |
| `vector_target_template` | `nvarchar(120)` | — | Yes | Wildcard output-name template; NULL on scalar definitions. |

</details>


<details>
<summary><strong>lob_targets</strong> — The actual output fields</summary>

**One row:** One output definition or concrete numbered target; not one provider data row.

**Purpose:** Defines scalar outputs, vector wildcard definitions, and generated numbered output targets.

**UI:** LOB Target dropdown and mapping exports.

**Primary key:** `lob_target_id`.

**Example meaning:** MEDICAID describes the source business context. NPI names the actual destination column.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `lob_target_id` | `varchar(80)` | PK  | No | — |
| `lob_target_name` | `nvarchar(120)` | — | No | — |
| `lob` | `nvarchar(80)` | — | No | — |
| `entity` | `nvarchar(80)` | — | Yes | — |
| `state` | `nvarchar(80)` | — | Yes | — |
| `active` | `bit` | — | No | Default: `((1))`. |
| `is_synthetic` | `bit` | — | No | Default: `((0))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `output_schema_id` | `varchar(80)` | FK → output_schemas.output_schema_id | Yes | Selected/owning output definition; nullable supports legacy/unscoped records. |
| `ordinal_position` | `int` | — | Yes | — |
| `output_data_type` | `varchar(20)` | — | Yes | — |
| `vector_canonical_id` | `varchar(80)` | FK → canonical_columns.canonical_id | Yes | Owner canonical of a numbered target; NULL on normal/template definitions. |
| `vector_occurrence` | `bigint` | — | Yes | Positive slot number; paired with owner canonical. |

</details>


<details>
<summary><strong>canonical_aliases</strong> — Alternative wording</summary>

**One row:** One alias record for one canonical.

**Purpose:** Adds known aliases/abbreviations to a canonical definition.

**UI:** Canonical editor/import and retrieval definition documents.

**Primary key:** `alias_id`.

**Example meaning:** Improves definition/search material without authorizing a reviewed mapping.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `alias_id` | `uniqueidentifier` | PK  | No | — |
| `canonical_id` | `varchar(80)` | FK → canonical_columns.canonical_id | No | — |
| `alias_text` | `nvarchar(200)` | — | No | — |
| `normalized_alias` | `nvarchar(200)` | — | No | — |
| `alias_type` | `varchar(16)` | — | No | — |
| `active` | `bit` | — | No | Default: `((1))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>canonical_lob_applicability</strong> — The allowed meaning/output pairs</summary>

**One row:** One canonical/target pair; both IDs form its primary key.

**Purpose:** Connects business meanings to permitted output targets.

**UI:** Allowed LOB Target options and backend checks.

**Primary key:** `canonical_id`, `lob_target_id`.

**Example meaning:** The canonical record stores the default. This table stores allowed choices; it has no is_default flag.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `canonical_id` | `varchar(80)` | PK FK → canonical_columns.canonical_id | No | — |
| `lob_target_id` | `varchar(80)` | PK FK → lob_targets.lob_target_id | No | — |
| `active` | `bit` | — | No | Default: `((1))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>canonical_transformation_rules</strong> — Declared value-handling rules</summary>

**One row:** One configured rule record per canonical.

**Purpose:** Stores configured transformation rules for a canonical.

**UI:** Canonical/output metadata and transformation helper functions.

**Primary key:** `canonical_id`.

**Example meaning:** The app exports mappings. Having rules here does not mean a full transformed roster workbook is produced today.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `canonical_id` | `varchar(80)` | PK FK → canonical_columns.canonical_id | No | — |
| `rule_version` | `varchar(40)` | — | No | — |
| `description` | `nvarchar(1000)` | — | No | — |
| `rules_json` | `nvarchar(max)` | — | No | — |

</details>


<details>
<summary><strong>catalogue_versions</strong> — A frozen definition picture</summary>

**One row:** One snapshot when the catalogue content actually changes.

**Purpose:** Makes the catalogue used by a mapping reproducible.

**UI:** Catalogue history, mapping/index evidence and audit links.

**Primary key:** `catalogue_version_id`.

**Example meaning:** An alias edit can create C18 and stale the C17 vector index. Old approved reports are preserved.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `catalogue_version_id` | `uniqueidentifier` | PK  | No | — |
| `version_number` | `int` | — | No | — |
| `snapshot_json` | `nvarchar(max)` | — | No | Immutable version/confirmation snapshot. |
| `snapshot_hash` | `char(64)` | — | No | — |
| `change_summary` | `nvarchar(500)` | — | No | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


### Incoming structure


<details>
<summary><strong>source_files</strong> — The upload receipt</summary>

**One row:** One upload, not one provider or one worksheet.

**Purpose:** Identifies the uploaded workbook and its business context.

**UI:** Header History upload, Workspace cards and file details.

**Primary key:** `source_file_id`.

**Example meaning:** F1 ties the stored file, source context and sheet records to your work.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `source_file_id` | `uniqueidentifier` | PK  | No | — |
| `original_filename` | `nvarchar(255)` | — | No | — |
| `stored_filename` | `varchar(80)` | — | No | — |
| `file_hash` | `char(64)` | — | No | — |
| `file_type` | `varchar(4)` | — | No | — |
| `file_size_bytes` | `bigint` | — | No | — |
| `status` | `varchar(16)` | — | No | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `lob` | `nvarchar(80)` | — | Yes | — |
| `state` | `nvarchar(80)` | — | Yes | — |
| `roster_id` | `nvarchar(80)` | — | Yes | — |
| `provider_name` | `nvarchar(80)` | — | Yes | — |
| `source_datetime` | `datetime2(7)` | — | Yes | — |
| `filename_parse_status` | `varchar(20)` | — | No | Default: `('invalid_format')`. |
| `output_schema_id` | `varchar(80)` | FK → output_schemas.output_schema_id | Yes | Selected/owning output definition; nullable supports legacy/unscoped records. |
| `is_demo` | `bit` | — | No | Default: `((0))`. |
| `demo_suite` | `varchar(80)` | — | Yes | — |
| `archived` | `bit` | — | No | Default: `((0))`. |

</details>


<details>
<summary><strong>source_sheets</strong> — The worksheet identity</summary>

**One row:** One worksheet inside F1.

**Purpose:** Lets each worksheet have its own header review and mapping.

**UI:** Sheet cards, Header Detection and Mapping History.

**Primary key:** `source_sheet_id`.

**Example meaning:** Approving one sheet does not approve the other worksheets in its workbook.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `source_sheet_id` | `uniqueidentifier` | PK  | No | — |
| `source_file_id` | `uniqueidentifier` | FK → source_files.source_file_id | No | — |
| `sheet_name` | `nvarchar(128)` | — | No | — |
| `sheet_index` | `int` | — | No | — |
| `selected_header_row` | `int` | — | Yes | — |
| `header_detection_status` | `varchar(16)` | — | Yes | — |
| `is_selected` | `bit` | — | No | Default: `((0))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `current_extraction_revision` | `int` | — | No | Default: `((0))`. |

</details>


<details>
<summary><strong>source_headers</strong> — The physical columns</summary>

**One row:** One physical column in one extraction revision. Four columns create four records even with 10,000 provider rows.

**Purpose:** Keeps the identity and observed context of each extracted column.

**UI:** Raw Col, Details, samples and Header History.

**Primary key:** `source_header_id`.

**Example meaning:** Duplicate labels in A/B still have separate identities and separate decisions.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `source_header_id` | `uniqueidentifier` | PK  | No | — |
| `source_sheet_id` | `uniqueidentifier` | FK → source_sheets.source_sheet_id | No | — |
| `column_index` | `int` | — | No | — |
| `column_letter` | `varchar(8)` | — | No | — |
| `raw_header` | `nvarchar(max)` | — | No | — |
| `normalized_header` | `nvarchar(max)` | — | No | — |
| `inferred_data_type` | `varchar(16)` | — | No | — |
| `sample_values_json` | `nvarchar(max)` | — | No | — |
| `neighbor_headers_json` | `nvarchar(max)` | — | No | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `extraction_revision` | `int` | — | No | Default: `((1))`. |
| `active` | `bit` | — | No | Default: `((1))`. |
| `superseded_at` | `datetime2(7)` | — | Yes | — |

</details>


<details>
<summary><strong>sheet_workflows</strong> — The current permission gate</summary>

**One row:** At most one current state record per worksheet, keyed by S1 itself.

**Purpose:** Says whether the current headers are confirmed or the sheet is rejected.

**UI:** Headers Saved / Rejected badges; whether Start Mapping is enabled.

**Primary key:** `source_sheet_id`.

**Example meaning:** Detecting a likely header row does not mean a person accepted it.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `source_sheet_id` | `uniqueidentifier` | PK FK → source_sheets.source_sheet_id | No | — |
| `confirmed_revision` | `int` | — | Yes | Application-managed pointer to the confirmed extraction. |
| `rejected` | `bit` | — | No | Default: `((0))`. |
| `rejection_reason` | `nvarchar(500)` | — | Yes | — |
| `sheet_type` | `nvarchar(80)` | — | Yes | — |
| `state_version` | `int` | — | No | Default: `((1))`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>header_confirmations</strong> — The saved header agreement</summary>

**One row:** One protected snapshot per sheet/H pair.

**Purpose:** Preserves exactly which header interpretation was accepted.

**UI:** Headers Excel/JSON export, confirmation history and identical-file reuse.

**Primary key:** `confirmation_id`.

**Example meaning:** Identical-file reuse can reuse this agreement without copying a mapping approval.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `confirmation_id` | `uniqueidentifier` | PK  | No | — |
| `source_sheet_id` | `uniqueidentifier` | FK → source_sheets.source_sheet_id | No | — |
| `extraction_revision` | `int` | — | No | — |
| `header_row` | `int` | — | No | — |
| `snapshot_json` | `nvarchar(max)` | — | No | Immutable version/confirmation snapshot. |
| `confirmed_by` | `nvarchar(120)` | — | No | — |
| `confirmed_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>structure_fingerprints</strong> — The layout signature</summary>

**One row:** One structure signature per sheet/H pair.

**Purpose:** Summarizes the ordered labels and their overlap for memory lookup.

**UI:** No editing screen; shows its effect through Tier 0 and Tier 2 evidence.

**Primary key:** `structure_fingerprint_id`.

**Example meaning:** Recognizes a familiar layout. A layout match does not itself approve a new file.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `structure_fingerprint_id` | `uniqueidentifier` | PK  | No | — |
| `source_sheet_id` | `uniqueidentifier` | FK → source_sheets.source_sheet_id | No | — |
| `extraction_revision` | `int` | — | No | — |
| `exact_structure_hash` | `char(64)` | — | No | — |
| `ordered_headers_json` | `nvarchar(max)` | — | No | — |
| `header_multiset_json` | `nvarchar(max)` | — | No | — |
| `header_count` | `int` | — | No | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


### Mapping and evidence


<details>
<summary><strong>sheet_mapping_runs</strong> — The draft and approved snapshot</summary>

**One row:** One M revision containing four nested row choices, not four SQL run records.

**Purpose:** Stores progress, saved choices and eventual whole-sheet approval.

**UI:** Workspace progress, Manual Mapping, Mapping History and metrics.

**Primary key:** `run_id`.

**Example meaning:** A full draft can exist while this file has no mapping_decisions yet.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `run_id` | `uniqueidentifier` | PK  | No | — |
| `source_sheet_id` | `uniqueidentifier` | FK → source_sheets.source_sheet_id | No | — |
| `extraction_revision` | `int` | — | No | — |
| `mapping_revision` | `int` | — | No | — |
| `catalogue_version_id` | `uniqueidentifier` | FK → catalogue_versions.catalogue_version_id | No | — |
| `status` | `varchar(30)` | — | No | — |
| `edit_version` | `int` | — | No | Default: `((1))`. |
| `rows_json` | `nvarchar(max)` | — | No | Saved draft/progress rows; one list per mapping run. |
| `config_json` | `nvarchar(max)` | — | No | — |
| `approved_snapshot_json` | `nvarchar(max)` | — | Yes | Fixed reviewed report; later corrections use another run. |
| `approved_by` | `nvarchar(120)` | — | Yes | — |
| `approved_at` | `datetime2(7)` | — | Yes | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>model_call_captures</strong> — The actual model-call evidence</summary>

**One row:** One request. J1 covers B/C/D; Q1 covers C/D. A three-column request is still one capture.

**Purpose:** Keeps the request and supported visible response for each physical provider call.

**UI:** JEV / QWEN prompts & responses popups and .txt/.md downloads.

**Primary key:** `request_id`.

**Example meaning:** Shared calls explain several row recommendations without inventing separate paid calls per column.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `request_id` | `char(64)` | PK  | No | — |
| `run_id` | `uniqueidentifier` | FK → sheet_mapping_runs.run_id | No | — |
| `provider` | `varchar(8)` | — | No | — |
| `attempt` | `int` | — | No | — |
| `status` | `varchar(32)` | — | No | — |
| `header_ids_json` | `nvarchar(max)` | — | No | All source-header IDs in this actual provider batch. |
| `request_json` | `nvarchar(max)` | — | No | Actual bounded model request without credentials/private thinking. |
| `response_json` | `nvarchar(max)` | — | Yes | Saved supported visible response fields or outcome marker. |
| `timeout_seconds` | `float` | — | No | — |
| `latency_ms` | `float` | — | Yes | — |
| `started_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `completed_at` | `datetime2(7)` | — | Yes | — |

</details>


<details>
<summary><strong>mapping_decisions</strong> — The official per-column outcome</summary>

**One row:** One current decision per source-header ID; its decision revision changes after a later reviewed correction.

**Purpose:** Holds the current reviewed outcome for a source header.

**UI:** Approved mapping reports and legacy decision history/audit.

**Primary key:** `mapping_decision_id`.

**Example meaning:** This record represents the reviewed outcome. A draft model suggestion is not approved knowledge.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `mapping_decision_id` | `uniqueidentifier` | PK  | No | — |
| `source_header_id` | `uniqueidentifier` | FK → source_headers.source_header_id | No | — |
| `standardized_col_id` | `varchar(80)` | FK → canonical_columns.canonical_id | Yes | — |
| `lob_target_id` | `varchar(80)` | FK → lob_targets.lob_target_id | Yes | — |
| `tier_used` | `varchar(16)` | — | No | — |
| `reasoning_summary` | `nvarchar(1000)` | — | No | — |
| `status` | `varchar(16)` | — | No | — |
| `confidence` | `float` | — | Yes | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `reviewed_at` | `datetime2(7)` | — | Yes | — |
| `catalogue_version_id` | `uniqueidentifier` | FK → catalogue_versions.catalogue_version_id | Yes | — |
| `revision_number` | `int` | — | No | Reviewed decision revision, distinct from run mapping_revision. Default: `((1))`. |
| `provenance_json` | `nvarchar(max)` | — | Yes | Evidence/versions behind a choice; nested IDs are logical references. |

</details>


<details>
<summary><strong>audit_events</strong> — The explanation of changes</summary>

**One row:** One event. One approval can append many related events.

**Purpose:** Records who changed what, before/after evidence and the operation that grouped it.

**UI:** Legacy audit timeline and investigations; run-history cards are a different view.

**Primary key:** `audit_event_id`.

**Example meaning:** Explains which review/configuration action led to a different report or memory entry.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `audit_event_id` | `uniqueidentifier` | PK  | No | — |
| `operation_id` | `uniqueidentifier` | — | No | — |
| `entity_type` | `varchar(40)` | — | No | — |
| `entity_id` | `varchar(200)` | — | No | — |
| `event_type` | `varchar(60)` | — | No | — |
| `actor_type` | `varchar(12)` | — | No | — |
| `actor_id` | `nvarchar(120)` | — | Yes | — |
| `before_state_json` | `nvarchar(max)` | — | Yes | — |
| `after_state_json` | `nvarchar(max)` | — | Yes | — |
| `metadata_json` | `nvarchar(max)` | — | No | — |
| `catalogue_version_id` | `uniqueidentifier` | FK → catalogue_versions.catalogue_version_id | Yes | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


### Reviewed knowledge


<details>
<summary><strong>approved_mapping_memory</strong> — Reusable reviewed evidence</summary>

**One row:** One entry per eligible decision revision, including reviewed no-mapping outcomes.

**Purpose:** Projects reviewed decisions into scoped memory for Tiers 0–2.

**UI:** Tier labels, memory provenance and later files avoiding AI calls.

**Primary key:** `memory_entry_id`.

**Example meaning:** A later file can avoid inference because a person already reviewed a compatible case. A normal draft does not create this evidence.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `memory_entry_id` | `uniqueidentifier` | PK  | No | — |
| `mapping_decision_id` | `uniqueidentifier` | FK → mapping_decisions.mapping_decision_id | No | — |
| `mapping_revision_number` | `int` | — | No | — |
| `source_header_id` | `uniqueidentifier` | FK → source_headers.source_header_id | No | — |
| `structure_fingerprint_id` | `uniqueidentifier` | FK → structure_fingerprints.structure_fingerprint_id | No | — |
| `normalized_header` | `nvarchar(max)` | — | No | — |
| `header_hash` | `char(64)` | — | No | — |
| `canonical_id` | `varchar(80)` | FK → canonical_columns.canonical_id | Yes | — |
| `lob_target_id` | `varchar(80)` | FK → lob_targets.lob_target_id | Yes | — |
| `decision_kind` | `varchar(16)` | — | No | — |
| `lob` | `nvarchar(80)` | — | Yes | — |
| `state` | `nvarchar(80)` | — | Yes | — |
| `roster_id` | `nvarchar(80)` | — | Yes | — |
| `provider_name` | `nvarchar(80)` | — | Yes | — |
| `catalogue_version_id` | `uniqueidentifier` | FK → catalogue_versions.catalogue_version_id | No | — |
| `active` | `bit` | — | No | Default: `((1))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `invalidated_at` | `datetime2(7)` | — | Yes | — |

</details>


<details>
<summary><strong>tier3_mapping_staging</strong> — The discovery inbox</summary>

**One row:** One pending header meaning in a scope, possibly with repeated supporting occurrences.

**Purpose:** Holds model/manual discoveries waiting for a separate knowledge review.

**UI:** Tier 3 Review → Staging entries.

**Primary key:** `tier3_staging_id`.

**Example meaning:** A model may suggest a reusable meaning, but cannot silently publish it into trusted registry knowledge.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `tier3_staging_id` | `uniqueidentifier` | PK  | No | — |
| `normalized_header` | `nvarchar(max)` | — | No | — |
| `canonical_id` | `varchar(80)` | FK → canonical_columns.canonical_id | Yes | — |
| `lob_target_id` | `varchar(80)` | FK → lob_targets.lob_target_id | Yes | — |
| `decision_kind` | `varchar(16)` | — | No | — |
| `lob` | `nvarchar(80)` | — | Yes | — |
| `state` | `nvarchar(80)` | — | Yes | — |
| `provider_name` | `nvarchar(80)` | — | Yes | — |
| `source_mapping_decision_id` | `uniqueidentifier` | FK → mapping_decisions.mapping_decision_id | Yes | — |
| `source_header_id` | `uniqueidentifier` | FK → source_headers.source_header_id | Yes | — |
| `discovered_by` | `varchar(20)` | — | No | Default: `('manual')`. |
| `model_name` | `nvarchar(120)` | — | Yes | — |
| `model_version` | `nvarchar(120)` | — | Yes | — |
| `model_confidence` | `float` | — | Yes | — |
| `reasoning_summary` | `nvarchar(500)` | — | No | — |
| `review_status` | `varchar(16)` | — | No | Default: `('pending')`. |
| `reviewed_at` | `datetime2(7)` | — | Yes | — |
| `reviewed_by` | `nvarchar(120)` | — | Yes | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `decision_source` | `varchar(8)` | — | Yes | — |
| `semantic_index_version_id` | `uniqueidentifier` | FK → semantic_index_versions.semantic_index_version_id | Yes | — |
| `candidate_rank` | `int` | — | Yes | — |
| `jev_model` | `nvarchar(120)` | — | Yes | — |
| `jev_probability` | `float` | — | Yes | — |
| `jev_runner_up_probability` | `float` | — | Yes | — |
| `prompt_version` | `varchar(20)` | — | Yes | — |
| `input_hash` | `char(64)` | — | Yes | — |
| `discovery_key` | `char(64)` | — | Yes | — |
| `occurrence_count` | `int` | — | No | Default: `((1))`. |
| `first_seen_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `last_seen_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `provenance_json` | `nvarchar(max)` | — | Yes | Evidence/versions behind a choice; nested IDs are logical references. |
| `output_schema_id` | `varchar(80)` | FK → output_schemas.output_schema_id | Yes | Selected/owning output definition; nullable supports legacy/unscoped records. |
| `demo_suite` | `varchar(80)` | — | Yes | — |
| `archived` | `bit` | — | No | Default: `((0))`. |

</details>


<details>
<summary><strong>tier3_mapping_registry</strong> — The approved meaning dictionary</summary>

**One row:** One registry entry linked to the staging record that was approved.

**Purpose:** Publishes separately reviewed Tier 3 knowledge inside its allowed output/context scope.

**UI:** Tier 3 Review → Production registry and future Tier 3 matches.

**Primary key:** `tier3_mapping_id`.

**Example meaning:** Different from per-roster approved decision memory. Both can reduce later inference, but have different approval paths.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `tier3_mapping_id` | `uniqueidentifier` | PK  | No | — |
| `normalized_header` | `nvarchar(max)` | — | No | — |
| `header_hash` | `char(64)` | — | No | — |
| `canonical_id` | `varchar(80)` | FK → canonical_columns.canonical_id | Yes | — |
| `lob_target_id` | `varchar(80)` | FK → lob_targets.lob_target_id | Yes | — |
| `lob` | `nvarchar(80)` | — | Yes | — |
| `state` | `nvarchar(80)` | — | Yes | — |
| `provider_name` | `nvarchar(80)` | — | Yes | — |
| `decision_kind` | `varchar(16)` | — | No | — |
| `support_count` | `int` | — | No | Default: `((1))`. |
| `source_count` | `int` | — | No | Default: `((1))`. |
| `approved_from_staging_id` | `uniqueidentifier` | FK → tier3_mapping_staging.tier3_staging_id | No | — |
| `active` | `bit` | — | No | Default: `((1))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `updated_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `output_schema_id` | `varchar(80)` | FK → output_schemas.output_schema_id | Yes | Selected/owning output definition; nullable supports legacy/unscoped records. |
| `demo_suite` | `varchar(80)` | — | Yes | — |

</details>


### Search and rules


<details>
<summary><strong>semantic_index_versions</strong> — The vector-build manifest</summary>

**One row:** One index identity for a catalogue/model/template configuration.

**Purpose:** Identifies compatible canonical vectors and build readiness.

**UI:** Settings → Rebuild Index; ready/stale messages and retrieval evidence.

**Primary key:** `semantic_index_version_id`.

**Example meaning:** Prevents comparing a source query with vectors built from different definitions/settings.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `semantic_index_version_id` | `uniqueidentifier` | PK  | No | — |
| `catalogue_version_id` | `uniqueidentifier` | FK → catalogue_versions.catalogue_version_id | No | — |
| `embedding_model_name` | `nvarchar(200)` | — | No | — |
| `embedding_model_revision` | `nvarchar(200)` | — | No | — |
| `embedding_dimension` | `int` | — | No | — |
| `document_template_version` | `varchar(20)` | — | No | — |
| `query_instruction_version` | `varchar(20)` | — | No | — |
| `status` | `varchar(16)` | — | No | — |
| `status_detail` | `nvarchar(300)` | — | Yes | — |
| `canonical_count` | `int` | — | No | Default: `((0))`. |
| `index_hash` | `char(64)` | — | No | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |
| `completed_at` | `datetime2(7)` | — | Yes | — |

</details>


<details>
<summary><strong>canonical_embeddings</strong> — The canonical number lists</summary>

**One row:** One canonical vector per index; a V1-only index has 33 such records.

**Purpose:** Stores normalized float32 vectors in SQL Server binary fields.

**UI:** Top-K candidate scores; no vector editing page.

**Primary key:** `canonical_embedding_id`.

**Example meaning:** Source query vectors are computed for retrieval; there is no new stored vector here for every uploaded source header.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `canonical_embedding_id` | `uniqueidentifier` | PK  | No | — |
| `semantic_index_version_id` | `uniqueidentifier` | FK → semantic_index_versions.semantic_index_version_id | No | — |
| `canonical_id` | `varchar(80)` | FK → canonical_columns.canonical_id | No | — |
| `content_hash` | `char(64)` | — | No | — |
| `embedding_vector` | `varbinary(max)` | — | No | Float32 binary numbers for text similarity, not repeating-field slots. |
| `embedding_dimension` | `int` | — | No | — |
| `embedding_dtype` | `varchar(12)` | — | No | — |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>mapping_policy_versions</strong> — The versioned review rules</summary>

**One row:** One governed policy version, P1.

**Purpose:** Stores deterministic checks and confidence/calibration configuration.

**UI:** Settings policy display, validation, approval reasons and saved governance.

**Primary key:** `policy_version_id`.

**Example meaning:** Raw confidence is not calibrated accuracy. The 1% false-mapping target does not silently grant automatic bulk approval.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `policy_version_id` | `uniqueidentifier` | PK  | No | — |
| `policy_name` | `nvarchar(120)` | — | No | — |
| `rule_set_version` | `varchar(40)` | — | No | — |
| `datatype_matrix_version` | `varchar(40)` | — | No | — |
| `negative_keyword_policy_version` | `varchar(40)` | — | No | — |
| `confidence_calibration_version` | `varchar(80)` | — | Yes | — |
| `confidence_thresholds_json` | `nvarchar(max)` | — | No | — |
| `calibration_dataset_hash` | `char(64)` | — | Yes | — |
| `policy_config_json` | `nvarchar(max)` | — | No | Versioned deterministic policy configuration. |
| `active` | `bit` | — | No | Default: `((1))`. |
| `created_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


<details>
<summary><strong>applied_scripts</strong> — The setup receipt book</summary>

**One row:** One migration/seed script, not one file or one table.

**Purpose:** Records successfully applied versioned SQL scripts and checksums.

**UI:** Explicit migration/setup commands; no ordinary UI editor.

**Primary key:** `kind`, `version`.

**Example meaning:** Opening a page does not rerun migrations or reseed business records.

| Column | SQL type | Key/link | Can be NULL? | Meaning / default |
|---|---|---|---|---|
| `kind` | `varchar(16)` | PK  | No | — |
| `version` | `varchar(200)` | PK  | No | — |
| `checksum` | `char(64)` | — | No | — |
| `applied_at` | `datetime2(7)` | — | No | Default: `(sysutcdatetime())`. |

</details>


## Full physical ER diagram

This is the complete graph; use the grouped diagrams or interactive map for a smaller view. The boxes show primary/foreign keys, while the column dictionary above lists every column. Policy/setup appear without invented FK lines.

<details>
<summary>Expand the complete 24-table / 40-link diagram</summary>

```mermaid
erDiagram
    source_files {
        uniqueidentifier source_file_id PK
        varchar output_schema_id FK
    }
    source_sheets {
        uniqueidentifier source_sheet_id PK
        uniqueidentifier source_file_id FK
    }
    source_headers {
        uniqueidentifier source_header_id PK
        uniqueidentifier source_sheet_id FK
    }
    sheet_workflows {
        uniqueidentifier source_sheet_id PK, FK
    }
    header_confirmations {
        uniqueidentifier confirmation_id PK
        uniqueidentifier source_sheet_id FK
    }
    structure_fingerprints {
        uniqueidentifier structure_fingerprint_id PK
        uniqueidentifier source_sheet_id FK
    }
    sheet_mapping_runs {
        uniqueidentifier run_id PK
        uniqueidentifier source_sheet_id FK
        uniqueidentifier catalogue_version_id FK
    }
    model_call_captures {
        char request_id PK
        uniqueidentifier run_id FK
    }
    mapping_decisions {
        uniqueidentifier mapping_decision_id PK
        uniqueidentifier source_header_id FK
        varchar standardized_col_id FK
        varchar lob_target_id FK
        uniqueidentifier catalogue_version_id FK
    }
    approved_mapping_memory {
        uniqueidentifier memory_entry_id PK
        uniqueidentifier mapping_decision_id FK
        uniqueidentifier source_header_id FK
        uniqueidentifier structure_fingerprint_id FK
        varchar canonical_id FK
        varchar lob_target_id FK
        uniqueidentifier catalogue_version_id FK
    }
    audit_events {
        uniqueidentifier audit_event_id PK
        uniqueidentifier catalogue_version_id FK
    }
    tier3_mapping_staging {
        uniqueidentifier tier3_staging_id PK
        varchar canonical_id FK
        varchar lob_target_id FK
        uniqueidentifier source_mapping_decision_id FK
        uniqueidentifier source_header_id FK
        uniqueidentifier semantic_index_version_id FK
        varchar output_schema_id FK
    }
    tier3_mapping_registry {
        uniqueidentifier tier3_mapping_id PK
        varchar canonical_id FK
        varchar lob_target_id FK
        uniqueidentifier approved_from_staging_id FK
        varchar output_schema_id FK
    }
    output_schemas {
        varchar output_schema_id PK
    }
    canonical_columns {
        varchar canonical_id PK
        varchar default_lob_target_id FK
    }
    lob_targets {
        varchar lob_target_id PK
        varchar output_schema_id FK
        varchar vector_canonical_id FK
    }
    canonical_aliases {
        uniqueidentifier alias_id PK
        varchar canonical_id FK
    }
    canonical_lob_applicability {
        varchar canonical_id PK, FK
        varchar lob_target_id PK, FK
    }
    canonical_transformation_rules {
        varchar canonical_id PK, FK
    }
    catalogue_versions {
        uniqueidentifier catalogue_version_id PK
    }
    semantic_index_versions {
        uniqueidentifier semantic_index_version_id PK
        uniqueidentifier catalogue_version_id FK
    }
    canonical_embeddings {
        uniqueidentifier canonical_embedding_id PK
        uniqueidentifier semantic_index_version_id FK
        varchar canonical_id FK
    }
    mapping_policy_versions {
        uniqueidentifier policy_version_id PK
    }
    applied_scripts {
        varchar kind PK
        varchar version PK
    }
    canonical_columns |o--o{ approved_mapping_memory : canonical_id
    catalogue_versions ||--o{ approved_mapping_memory : catalogue_version_id
    lob_targets |o--o{ approved_mapping_memory : lob_target_id
    mapping_decisions ||--o{ approved_mapping_memory : mapping_decision_id
    source_headers ||--o{ approved_mapping_memory : source_header_id
    structure_fingerprints ||--o{ approved_mapping_memory : structure_fingerprint_id
    catalogue_versions |o--o{ audit_events : catalogue_version_id
    canonical_columns ||--o{ canonical_aliases : canonical_id
    lob_targets |o--o{ canonical_columns : default_lob_target_id
    canonical_columns ||--o{ canonical_embeddings : canonical_id
    semantic_index_versions ||--o{ canonical_embeddings : semantic_index_version_id
    canonical_columns ||--o{ canonical_lob_applicability : canonical_id
    lob_targets ||--o{ canonical_lob_applicability : lob_target_id
    canonical_columns ||--o| canonical_transformation_rules : canonical_id
    source_sheets ||--o{ header_confirmations : source_sheet_id
    output_schemas |o--o{ lob_targets : output_schema_id
    canonical_columns |o--o{ lob_targets : vector_canonical_id
    canonical_columns |o--o{ mapping_decisions : standardized_col_id
    catalogue_versions |o--o{ mapping_decisions : catalogue_version_id
    lob_targets |o--o{ mapping_decisions : lob_target_id
    source_headers ||--o| mapping_decisions : source_header_id
    sheet_mapping_runs ||--o{ model_call_captures : run_id
    catalogue_versions ||--o{ semantic_index_versions : catalogue_version_id
    catalogue_versions ||--o{ sheet_mapping_runs : catalogue_version_id
    source_sheets ||--o{ sheet_mapping_runs : source_sheet_id
    source_sheets ||--o| sheet_workflows : source_sheet_id
    output_schemas |o--o{ source_files : output_schema_id
    source_sheets ||--o{ source_headers : source_sheet_id
    source_files ||--o{ source_sheets : source_file_id
    source_sheets ||--o{ structure_fingerprints : source_sheet_id
    tier3_mapping_staging ||--o| tier3_mapping_registry : approved_from_staging_id
    canonical_columns |o--o{ tier3_mapping_registry : canonical_id
    lob_targets |o--o{ tier3_mapping_registry : lob_target_id
    output_schemas |o--o{ tier3_mapping_registry : output_schema_id
    canonical_columns |o--o{ tier3_mapping_staging : canonical_id
    lob_targets |o--o{ tier3_mapping_staging : lob_target_id
    output_schemas |o--o{ tier3_mapping_staging : output_schema_id
    semantic_index_versions |o--o{ tier3_mapping_staging : semantic_index_version_id
    mapping_decisions |o--o{ tier3_mapping_staging : source_mapping_decision_id
    source_headers |o--o{ tier3_mapping_staging : source_header_id
```

</details>

## Read-only SQL to trace a real file

Replace @file_id with a real file UUID. These queries read existing data and create no test rows.

```sql
DECLARE @file_id uniqueidentifier = NULL; -- replace NULL with a real file UUID

SELECT f.original_filename, s.sheet_name, h.extraction_revision,
       h.column_letter, h.raw_header,
       d.status, d.revision_number, c.canonical_name,
       c.field_type, t.lob_target_name, t.vector_occurrence
FROM agent_mapper.source_files AS f
JOIN agent_mapper.source_sheets AS s ON s.source_file_id=f.source_file_id
JOIN agent_mapper.source_headers AS h ON h.source_sheet_id=s.source_sheet_id
LEFT JOIN agent_mapper.mapping_decisions AS d ON d.source_header_id=h.source_header_id
LEFT JOIN agent_mapper.canonical_columns AS c ON c.canonical_id=d.standardized_col_id
LEFT JOIN agent_mapper.lob_targets AS t ON t.lob_target_id=d.lob_target_id
WHERE f.source_file_id=@file_id
ORDER BY s.sheet_index,h.extraction_revision,h.column_index;

-- Draft choices live inside a run; they need not have a reviewed decision yet.
SELECT r.run_id,r.mapping_revision,r.status,x.source_header_id,
       x.standardized_col_id,x.lob_target_id
FROM agent_mapper.sheet_mapping_runs AS r
JOIN agent_mapper.source_sheets AS s ON s.source_sheet_id=r.source_sheet_id
CROSS APPLY OPENJSON(r.rows_json) WITH (
  source_header_id uniqueidentifier '$.source_header_id',
  standardized_col_id varchar(80) '$.standardized_col_id',
  lob_target_id varchar(80) '$.lob_target_id'
) AS x
WHERE s.source_file_id=@file_id
ORDER BY r.mapping_revision;
```

The first query shows reviewed decisions for every retained extraction. It is not an exact historical M report. Read approved_snapshot_json/export for a fixed approved mapping revision.

## Source and verification

The table/column/key metadata was read from SQL Server sys.tables, sys.columns, sys.indexes, sys.foreign_keys and sys.triggers on 20 October 2026. No provider records were copied into this model. The current migration set ends at [015_vector_fields.sql](../backend/migrations/015_vector_fields.sql).

Behavior was cross-checked with [header scoring](../backend/app/extraction/header_row.py), [vector resolution](../backend/app/services/vector_fields.py), [sheet workflow](../backend/app/services/sheet_workflow.py), [mapping lifecycle](../backend/app/services/bulk_mapping.py), [batch checkpoints](../backend/app/services/batch_workflow.py), and [reviewed memory](../backend/app/db/memory.py).

For prompts, timeouts, retries and approval blockers, use the [main guide](AGENT-MAPPER-EXPLAINED.md). For scalar/vector examples, use [the focused guide](guide/08-scalar-vector-fields.md).

# 6. Terms, database and the four memory tiers

[Guide index](README.md) · [AI after memory](05-ai-usage.md)


## Find a topic

- [6.1 Understand the names using one column](#61-understand-the-names-using-one-column)
- [6.2 Three different IDs and three different version counters](#62-three-different-ids-and-three-different-version-counters)
- [6.3 Database relationships and every table's job](#63-database-relationships-and-every-tables-job)
- [6.4 Memory is a search for reviewed evidence](#64-memory-is-a-search-for-reviewed-evidence)
- [6.5 First understand the structure fingerprint](#65-first-understand-the-structure-fingerprint)
- [6.6 Tier 0 — exact structure and position](#66-tier-0--exact-structure-and-position)
- [6.7 Tier 1 — same roster context and exact normalized header](#67-tier-1--same-roster-context-and-exact-normalized-header)
- [6.8 Tier 2 — similar structure using multiset Jaccard](#68-tier-2--similar-structure-using-multiset-jaccard)
- [6.9 Duplicate/blank protection outside Tier 0](#69-duplicateblank-protection-outside-tier-0)
- [6.10 Tier 3 — reviewed registry, with scope precedence](#610-tier-3--reviewed-registry-with-scope-precedence)
- [6.11 Positive and negative memory](#611-positive-and-negative-memory)
- [6.12 Memory lifecycle and projection](#612-memory-lifecycle-and-projection)
- [6.13 End-to-end tier trace example](#613-end-to-end-tier-trace-example)
- [6.14 All 33 V1 pairs](#614-all-33-v1-pairs)
- [6.15 Transformation metadata versus an output engine](#615-transformation-metadata-versus-an-output-engine)
- [6.16 Historical data and maintenance boundaries](#616-historical-data-and-maintenance-boundaries)

## 6.1 Understand the names using one column

```text
Source file says:     NPI 1
Normalized spelling: npi 1
Internal meaning:    PROVIDER_NPI
Final output name:   NPI
Business context:    MEDICAID
Grouping category:   Provider Identifier
```

| Term | Meaning | Common misunderstanding |
|---|---|---|
| Raw Col | Exact incoming header. | It is not replaced when you choose a canonical. |
| Normalized header | Cleaned spelling used for deterministic matching/query context. | It is not the canonical meaning. |
| Canonical / Standardized Col | Stable internal field definition. | It is not necessarily the external output name. |
| LOB Target | Exact configured output column for new V1 work. | `Demographics` is a category, not V1's NPI output. |
| Source LOB | Source business/product context. | MEDICAID is not a target column. |
| Domain/category | Metadata grouping canonical definitions. | Provider Network is not an output target just because it is a domain. |
| Output schema | Versioned set of expected output columns/pairs. | Choosing one does not run row transformation. |
| Provenance | Evidence explaining where a saved answer came from. | It is not hidden model chain-of-thought. |
| Active | Available to current use, subject to other checks. | An inactive record is not physically deleted. |
| Archived | Hidden from normal current-file views. | History can still exist and be read. |

### Normalization example

```text
" NPI_1 " → "npi 1"
"NPI-1"   → "npi 1"
"NPI1"    → "npi1"
```

The last spelling does not become `npi 1` through abbreviation expansion; those variants can still share a canonical through configured/reviewed aliases. Normalization alone does not know healthcare semantics.

## 6.2 Three different IDs and three different version counters

### IDs

```text
source_header_id       → exact physical incoming column
canonical_id           → stable internal definition
lob_target_id          → configured output column
```

Two source columns can have identical raw text but different header IDs. Two labels can refer to the same canonical ID. IDs make those situations explicit.

### Versions

| Counter | Changes when | Example |
|---|---|---|
| Extraction revision | You create a new extraction for a sheet. | Row 4 extraction replaced by row 5 extraction. |
| Mapping revision | One decision meaningfully changes. | Draft saved, then approved. |
| Catalogue version | Definitions/aliases/targets/config meaningfully change. | Add an alias to PROVIDER_NPI. |

Example:

```text
Sheet extraction revision = 2
Column A decision revision = 4
Decision saved using catalogue version = 17
```

These are independent numbers. Mapping revision 4 does not mean four files were uploaded.

## 6.3 Database relationships and every table's job

The database is `agent_parser`; application tables are under schema `agent_mapper`.

**Primary key (PK):** identifies a row. **Foreign key (FK):** points to an existing related row. **Unique rule:** prevents a duplicate identity. **Index:** speeds a lookup; it is not itself proof that a feature is connected.

```text
output_schemas ──< lob_targets <── canonical default target
                         ↑
              canonical_lob_applicability
                         ↑
                 canonical_columns ──< canonical_aliases
                         │
                         └── canonical_transformation_rules

source_files ──< source_sheets ──< source_headers ──1 mapping_decisions
                       │               │                    │
                       │               └────────────────────┤
                       └──< structure_fingerprints           │
                                      ↑                     │
                                      └── approved_mapping_memory

tier3_mapping_staging ── human promotion ──> tier3_mapping_registry
catalogue_versions ──> saved decision/evidence/index versions
semantic_index_versions ──< canonical_embeddings
mapping_policy_versions ──> policy evidence in provenance/audit
```

`──<` means one parent can have many children. The mapping decision relationship is at most one current decision per source-header ID.

### A. Definitions and output configuration

| Table | Important fields | Written/read in the app | Example record purpose |
|---|---|---|---|
| `canonical_columns` | canonical_id/name, domain, data_type, active, default_lob_target_id, definitions/JSON metadata | Catalogue Save/seed; selectors, defaults, search and rules read it. | Defines PROVIDER_NPI and its NPI default. |
| `canonical_aliases` | alias_id, canonical_id, text, normalized alias, type, active | Catalogue Save/import; catalogue search and retrieval documents read it. | `NPI 1` is an alias of PROVIDER_NPI. |
| `lob_targets` | target ID/name, lob/entity/state, schema ID, ordinal, output type, active | Catalogue/seed writes; mapping/schema/export read it. | V1 output NPI at configured order/type. |
| `canonical_lob_applicability` | canonical_id, lob_target_id, active | Catalogue writes; defaults/memory/schema/rules read it. | PROVIDER_NPI is allowed to target NPI. |
| `output_schemas` | ID, source_lob, schema_name, version, active, manifest hash | Seed/config setup writes; upload/schema/scoping reads. | MEDICAID_PROVIDER_DEMOGRAPHICS_V1. |
| `canonical_transformation_rules` | canonical_id, rule_version, description, rules_json | V1 seeding writes; schema display reads descriptions. | Trim NPI/preserve text/ten-digit rule metadata. |
| `catalogue_versions` | version ID/number, snapshot JSON/hash, summary, time | Real catalogue changes append snapshots; history/index/evidence reads. | Complete configuration at version 17. |

Aliases are not automatically Tier 3 registry records. Catalogue aliases help browsing/semantic documents. Tier 3 lookup reads separately reviewed registry knowledge. The V1 seeding workflow deliberately promotes curated aliases into that registry.

### B. Source structure and saved work

| Table | Important fields | Written/read in the app | Example record purpose |
|---|---|---|---|
| `source_files` | file ID/name/token/hash/type/size/status, parsed context, schema, demo/archive fields | Upload writes; workspace/history/memory read. | One uploaded workbook, not one provider row. |
| `source_sheets` | sheet ID/file ID/name/index, selected header row, current extraction revision | Upload/extraction writes; preview/workspace reads. | Providers sheet in that workbook. |
| `source_headers` | header ID/sheet ID/position/raw/normalized/type/samples/neighbors, extraction revision/active/superseded time | Extraction writes; UI/mapping/memory/models read context. | Column A from extraction revision 2. |
| `mapping_decisions` | decision ID/header ID, canonical/target, status/tier/reason/confidence, catalogue/revision/provenance/review time | Governed save writes; workspace/history/export/projection read. | Human-reviewed answer for column A. |
| `audit_events` | event/operation IDs, entity/event type, actor, before/after/metadata, catalogue/time | Governed operations append; History/export read. | Draft changed to Approved. |

The app does not store every provider row as a row in `source_headers`. The full source remains in local file storage. SQL stores structural context and limited samples.

Audit snapshots avoid full source rows/sample collections. An append-only SQL trigger rejects normal UPDATE/DELETE against audit events. Baseline events explicitly identify the start of authoritative audit tracking.

### C. Reusable evidence

| Table | Important fields | Runtime role | Example |
|---|---|---|---|
| `structure_fingerprints` | fingerprint ID, sheet/extraction revision, exact hash, ordered JSON, multiset JSON, header count | Tier 0 structure identity; Tier 2 overlap. | Signature for `[npi, first name, zip]`. |
| `approved_mapping_memory` | entry ID, decision/revision/header/fingerprint references, normalized header, canonical/target/kind, context, active/invalidation | Derived reviewed evidence for Tier 0–2. | Approved NPI meaning for a historical structure. |
| `tier3_mapping_staging` | staging ID/header/outcome/scope/schema, discovery/model/evidence, review state, occurrence data, archive flag | Human review queue; not direct matching evidence. | New AI-discovered alias awaiting review. |
| `tier3_mapping_registry` | registry ID/header/outcome/scope/schema, source staging ID, active/support metadata | Tier 3 runtime lookup only. | Approved global-within-V1 `npi type 1`. |

### D. Models, policy and setup

| Table | Important fields | Runtime role | Example |
|---|---|---|---|
| `semantic_index_versions` | index ID, catalogue/model/revision/dimension/templates/status/hash/count | Chooses compatible current ready search index. | Ready index with 33 canonical vectors. |
| `canonical_embeddings` | embedding/index/canonical IDs, content hash, vector bytes/dimension/dtype | Exact cosine retrieval. | 1024 normalized float32 values for PROVIDER_NPI. |
| `mapping_policy_versions` | policy/rule versions, threshold/calibration/config JSON, active/time | Rule evaluation and eligibility; one active version. | Uncalibrated policy requiring individual review. |
| `applied_scripts` | kind/version/checksum/applied time | Explicit migration/seed ledger; not automatic startup migration. | Records that migration 011 was applied. |

These groups cover all 20 application tables. Policy evaluations are in decision provenance/audit; there is no required separate `mapping_policy_evaluations` table in this implementation.

### Key integrity rules, with the problem they prevent

| Rule | Prevents |
|---|---|
| One decision per source_header_id | Two competing current records for the same physical source column. |
| Unique sheet + extraction revision + position | Duplicate position identities within one extraction. |
| Unique fingerprint per sheet/extraction revision | Repeated fingerprint creation for the same extraction. |
| Unique memory per decision/revision | Duplicate projection of one reviewed revision. |
| Canonical/target/header/catalogue FKs | References to nonexistent records. |
| Positive/negative outcome checks | No Mapping with a non-NULL target, or incomplete normal mapping. |
| Unique index/canonical embedding | Duplicate canonical vector in one index. |
| Vector byte-size/dimension/dtype checks | Inconsistent stored embedding representation. |
| Unique active policy + immutable config trigger | Multiple active policy versions or rewritten old policy definitions. |
| Unique V1 output name/order within schema | Two output columns sharing the same identity/order. |

## 6.4 Memory is a search for reviewed evidence

Memory does not mean “anything ever saved.” It means usable reviewed evidence selected under the tier's rules.

```text
Current header + current structure + file context + schema
                          ↓
                    Tier 0 → 1 → 2 → 3
                          ↓
        matched / conflict / no_match / skipped
```

| Result | Meaning | Next step |
|---|---|---|
| matched | All selected evidence agrees on one outcome. | Return suggestion; stop broader tiers. |
| conflict | Relevant trusted outcomes disagree. | Stop; do not let broader tiers/models overrule it. |
| no_match | No usable answer at this tier. | Continue where allowed. |
| skipped | Tier does not safely apply. | Continue only under the resolver's rules. |

An outcome includes **decision kind + canonical ID + target ID**. Two entries with the same canonical but different targets still disagree.

The resolver excludes the current source header's own decision as corroboration. Otherwise a row could “prove itself correct” merely by existing.

## 6.5 First understand the structure fingerprint

Example normalized ordered structure:

```json
[[0,"npi"],[1,"address"],[2,"address"],[3,""]]
```

The backend serializes that deterministically and hashes it. It preserves position, order, duplicate count, blanks and total column count.

```text
[npi, address, address, blank] → hash A
[address, npi, address, blank] → different hash
[npi, address, blank]          → different hash
```

The separate multiset counts nonblank normalized headers:

```json
{"npi":1,"address":2}
```

The uploaded file-byte hash is different. Two files with different provider values can have different byte hashes but identical header fingerprints.

## 6.6 Tier 0 — exact structure and position

Question: “Has this exact normalized ordered header structure already been reviewed?”

```text
Old approved file: NPI | First Name | Zip
New file:          NPI | First Name | Zip
                            ↓
Same fingerprint
Match column_index + normalized_header
```

Different file context can still match Tier 0 within the same output schema. That is why a Florida roster can reuse an approved Texas structure.

### Duplicate-header example

```text
Old structure: Address [position 0] | Address [position 1]
Old approved:  AddressLine1         | AddressLine2
New identical structure
 → Tier 0 can distinguish positions 0 and 1
```

It still needs unanimous usable outcomes from eligible exact histories. If two exact histories disagree about position 0, it returns a conflict. No majority vote is used.

## 6.7 Tier 1 — same roster context and exact normalized header

Filename convention:

```text
MEDICAID_TX_R1001_Aetna_20261020T090000.xlsx
  LOB   state roster provider      date/time
```

The key is:

```text
MEDICAID + TX + R1001 + Aetna
```

The timestamp is excluded so later submissions can reuse the same roster context. In this filename, provider_name is the file/context component; it is not automatically an individual person's name read from a roster row.

### Hit

```text
Earlier: same context / [NPI, First Name, Zip]
Now:     same context / [Zip, NPI, First Name, Extra]
 → Tier 0 misses because structure changed
 → Tier 1 can match the unchanged normalized header "npi"
```

### Miss

Change state, roster ID or provider component: Tier 1 does not consider it the same context.

### Skip

`provider_roster.xlsx` does not contain the strict five components. Ambiguous extra underscores and invalid timestamps are not guessed. Selecting a MEDICAID schema can supply source LOB context but does not fabricate a valid roster/state/provider key.

Tier 1 matches exact normalized spelling, not semantic synonyms. `dob` and `date of birth` are not automatically the same Tier 1 header.

## 6.8 Tier 2 — similar structure using multiset Jaccard

Tier 2 considers other approved structures with enough header overlap. The default configurable minimum is `.85`.

```text
intersection = sum of minimum count for each header
union        = sum of maximum count for each header
score        = intersection / union
```

### Small example showing duplicate counts

```text
Current:    npi ×1, address ×2, city ×1
Historical: npi ×1, address ×1, city ×1

intersection = 1 + 1 + 1 = 3
union        = 1 + 2 + 1 = 4
score        = .75 → below .85 → this structure does not qualify
```

### Official fixture pattern

```text
28 shared header counts / 29 combined counts = .965517
          ↓ exceeds .85
Consider reviewed answers for each identical normalized header
```

Structure similarity alone does not create a mapping for a new unknown header. The current header must have applicable active reviewed memory in selected qualifying structures, and all selected outcomes must agree.

The returned overlap evidence uses the minimum overlap among the selected supporting entries, not a fabricated probability. Empty multiset overlap is zero, not a perfect match.

## 6.9 Duplicate/blank protection outside Tier 0

```text
Current headers: Address | Address
Tier 0 cannot resolve by exact reviewed structure
                   ↓
Tier 1/2/3 do not guess which Address means line 1 versus line 2
                   ↓
manual review / skipped result
```

The same conservative rule applies to blank normalized headers after a Tier 0 miss. This skip is not relabelled as a normal semantic miss.

## 6.10 Tier 3 — reviewed registry, with scope precedence

Tier 3 reads **only `tier3_mapping_registry`**, not pending/rejected staging or arbitrary catalogue aliases.

Lookup is exact normalized header within the same output schema, then applicable context.

Allowed scopes:

```text
LOB + state + provider  → most specific
LOB + state
LOB
Global                  → least specific, within schema
```

### Example

```text
Header = provider id

Global-within-schema entry:            canonical A
MEDICAID + TX entry:                   canonical B
MEDICAID + TX + provider Aetna entry:  canonical C

Current context MEDICAID/TX/Aetna → choose most-specific level C
```

If two entries at that most-specific level disagree, the result is conflict. It does not fall back to a more convenient global answer.

Two agreeing entries can supply multiple supporting observations. Registry support metadata is still evidence, not model confidence.

### Why output-schema scope matters

```text
Current file schema = V1
Registry schema = NULL
       ↓
Not eligible for this V1 lookup
```

“Global” means no LOB/state/provider restrictions inside its schema partition. NULL schema is not a wildcard matching every output schema.

The current Settings manual staging form omits schema, so a V1 pair entered there can remain NULL-scoped and unusable for V1. Seeded/AI-staged V1 entries explicitly include scope. This is an implementation gap, not an intended matching trick.

## 6.11 Positive and negative memory

Positive reviewed evidence:

```text
decision_kind = mapping
canonical_id  = medicaid.v1.provider_npi
target_id     = medicaid.v1.NPI
```

Negative reviewed evidence:

```text
decision_kind = no_mapping
canonical_id  = NULL
target_id     = NULL
```

Negative example: `Internal_Load_Batch` was explicitly reviewed as not belonging to the output. Reusing that answer still creates a suggestion that the new operator confirms; it is not a silent final rejection of a new file.

## 6.12 Memory lifecycle and projection

A **projection** is a reusable view derived from authoritative records. `mapping_decisions` is the authority; approved memory is derived evidence, not a competing truth source.

```text
Save Draft revision 1
 → no approved memory

Approve + Save revision 2
 → active memory M2 tied to decision/revision 2

Edit/reopen + Save revision 3
 → M2 inactive; invalidated timestamp
 → no active reviewed memory for the draft

Approve + Save revision 4
 → active memory M4; M2 retained historically
```

Only final approved/no_mapping decisions from nonarchived files qualify. Rejected/draft/model advice alone does not.

Memory synchronization shares the mapping/audit transaction. Rebuild/backfill maintenance can reconstruct the projection from authoritative final decisions without inventing new approval history.

Re-extracting preserves historical source headers and mappings. It does not itself mean every earlier reviewed mapping is erased; a historical structure may remain trusted evidence. Saving a new proposal still requires the current source extraction/header.

## 6.13 End-to-end tier trace example

```text
Raw: Npi Type 1
Normalized: npi type 1
Schema: V1

T0: no exact structure evidence → no_match
T1: no same-context/header evidence → no_match
T2: no qualifying reviewed answer → no_match
T3: active reviewed V1 alias → matched PROVIDER_NPI / NPI

UI: suggestion only
Apply: local draft
Human Approve + Save: governed decision + audit + new approved memory
```

Different existing evidence can make a narrower tier win instead. The displayed tier is determined by actual matching evidence, not by the raw header's appearance alone.

## 6.14 All 33 V1 pairs

These are the frozen starting pairs from the authoritative [CSV](D:/Mapper/specs/medicaid-provider-demographics-v1.csv). IDs normally use `medicaid.v1.` plus the configured name convention.

| Internal canonical | Final output column | Type |
|---|---|---|
| PROVIDER_NPI | NPI | string |
| PROVIDER_MEDICAID_ID | MedicaidProviderID | string |
| PROVIDER_ENTITY_TYPE | ProviderType | string |
| PROVIDER_FIRST_NAME | FirstName | string |
| PROVIDER_MIDDLE_NAME | MiddleName | string |
| PROVIDER_LAST_NAME | LastName | string |
| PROVIDER_NAME_PREFIX | NamePrefix | string |
| PROVIDER_NAME_SUFFIX | NameSuffix | string |
| PROVIDER_CREDENTIALS | Credentials | string |
| PROVIDER_ORGANIZATION_NAME | OrganizationName | string |
| PROVIDER_LEGAL_NAME | LegalName | string |
| PROVIDER_DBA_NAME | DBAName | string |
| PROVIDER_TAX_ID | TaxID | string |
| PROVIDER_SEX | Gender | string |
| PROVIDER_DATE_OF_BIRTH | DateOfBirth | date |
| PROVIDER_TAXONOMY_CODE | TaxonomyCode | string |
| PROVIDER_SPECIALTY | Specialty | string |
| ACCEPTING_NEW_PATIENTS_INDICATOR | AcceptingNewPatients | boolean |
| PROVIDER_LOCATION_ID | LocationID | string |
| PROVIDER_ADDRESS_TYPE | AddressType | string |
| PROVIDER_ADDRESS_LINE_1 | AddressLine1 | string |
| PROVIDER_ADDRESS_LINE_2 | AddressLine2 | string |
| PROVIDER_CITY | City | string |
| PROVIDER_STATE | State | string |
| PROVIDER_ZIP_CODE | ZipCode | string |
| PROVIDER_COUNTY_CODE | CountyCode | string |
| PROVIDER_PHONE_NUMBER | Phone | string |
| PROVIDER_FAX_NUMBER | Fax | string |
| PROVIDER_EMAIL_ADDRESS | Email | string |
| PROVIDER_MEDICAID_EFFECTIVE_DATE | MedicaidEffectiveDate | date |
| PROVIDER_MEDICAID_END_DATE | MedicaidEndDate | date |
| PROVIDER_MEDICAID_ENROLLMENT_STATUS | EnrollmentStatus | string |
| PROVIDER_ENROLLMENT_APPLICATION_DATE | ApplicationDate | date |

V1 has one allowed/default target per canonical. Alternative-target architecture exists generally, but it does not add V1 alternatives. The physical default is stored as `canonical_columns.default_lob_target_id`; there is no required `is_default` column on applicability.

## 6.15 Transformation metadata versus an output engine

The configured helper can apply value rules independently in tests/certification:

| Input + configured rule | Helper result |
|---|---|
| `" 0000001000 "` + NPI | `"0000001000"`, valid. |
| `"123"` + NPI | Invalid ten-digit pattern. |
| `"00501"` + ZIP string rule | `"00501"`; leading zeros retained. |
| `"207q00000x"` + taxonomy uppercase | `"207Q00000X"`. |
| `"Y"` + configured boolean map | `true`. |
| `"maybe"` + that boolean map | Invalid unsupported code. |
| `"2025-01-02"` + date rule | ISO output date. |
| `"01/02/2025"` + ISO-only date parsing | Invalid/ambiguous format; not guessed. |

The helper dispatches by canonical rules, not by checking every raw alias. But the normal app does not yet loop over the source roster, apply final mappings/rules and generate a transformed dataset file.

Consequently, mapping approval is not proof that every source NPI value was validated by that helper. Mapping policy checks structural/type/config evidence; a full row-validation output stage remains separate work.

## 6.16 Historical data and maintenance boundaries

Inactive old categories, earlier indexes, audit and old test history can remain physically present without being current V1 choices. Archive flags hide known demo files from normal views. Unknown user files are deliberately not assumed disposable merely because a test once used a similar name.

Migration scripts are forward-only/versioned and checksum-checked. Explicit reset/certification changes known demo state, not schema/migration history. No migration or cleanup is performed by simply opening a guide or starting the normal application.

Source: [table migrations](D:/Mapper/backend/migrations), [memory persistence](D:/Mapper/backend/app/db/memory.py), [pure resolver](D:/Mapper/backend/app/memory/resolver.py), [fingerprints](D:/Mapper/backend/app/memory/fingerprints.py), [Tier 3 governance](D:/Mapper/backend/app/db/tier3.py), [value helper](D:/Mapper/backend/app/output_schema/transformations.py).

[Next: follow the full example, with corrections and failures](07-worked-example.md)

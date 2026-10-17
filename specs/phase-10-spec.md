# Phase 10 Specification — Finalized Medicaid Provider Demographics V1
## Product Alignment, Realistic Certification Data, Tier Validation, Privacy, Performance, and Operational Hardening

### Status

**Implementation-ready draft for Agent-Mapper / `agent_parser`.**

This Phase 10 specification supersedes earlier Phase 10 assumptions wherever `LOB Target` was treated as a business category/domain.

---

## 1. Mandatory Terminology Correction

The following definitions are frozen for this phase.

```text
source_lob
    = business/product context such as MEDICAID

raw_col
    = exact incoming source header

standardized_col_name
    = Agent-Mapper internal canonical name that collapses messy raw variants

lob_target
    = exact final output column name expected in the selected business output schema

domain
    = metadata/category used to organize canonicals; NOT LOB Target
```

Example:

```text
NPI
npi
NPI 1
NPI1
Npi Type 1
Provider NPI
Rendering NPI
        ↓
PROVIDER_NPI
        ↓
NPI
```

For Phase 10:

```text
source_lob = MEDICAID
output_schema = MEDICAID_PROVIDER_DEMOGRAPHICS_V1
```

`LOB Target` is therefore a final output column such as `NPI`, `FirstName`, `TaxonomyCode`, or `ZipCode`. It must never contain category values such as `Demographics`, `Provider Identifiers`, or `Provider Network`.

---

## 2. Objective

Phase 10 must certify the complete Agent-Mapper workflow using coherent, realistic, synthetic Medicaid provider data.

Primary goals:

1. correct the current LOB Target semantics
2. seed a finalized initial Medicaid provider-demographics catalogue
3. remove meaningless official demo/dump rows and replace them with traceable synthetic data
4. prove Tier 0, Tier 1, Tier 2, Tier 3, semantic retrieval, Phase 8 decision behavior, and Phase 9 governance
5. verify both UI behavior and the SQL Server records behind each path
6. produce reproducible certification reports

Real PHI/PII is prohibited.

---

## 3. Authoritative Public Reference Basis

The initial field set is intentionally grounded in public CMS provider structures, but the `lob_target` names below are **Agent-Mapper's own initial output schema**, not a claim that they are literal T-MSIS field names.

Reference concepts used:

- CMS T-MSIS PRV Provider file
- `PROV-ATTRIBUTES-MAIN`
- `PROV-LOCATION-AND-CONTACT-INFO`
- `PROV-IDENTIFIERS`
- `PROV-TAXONOMY-CLASSIFICATION`
- `PROV-MEDICAID-ENROLLMENT`
- CMS NPPES provider data elements

This keeps the Phase 10 demo realistic while allowing the final proprietary business output schema to replace the Agent-Mapper target names later through configuration.

---

# PART A — FROZEN MEDICAID PROVIDER DEMOGRAPHICS V1 CATALOGUE

## 4. Frozen Standardized Col → LOB Target Mapping

The following **33 mappings are frozen for the initial Phase 10 Medicaid provider-demographics implementation**.

| # | `standardized_col_name` | `lob_target` | Domain | Type |
|---:|---|---|---|---|
| 1 | `PROVIDER_NPI` | `NPI` | Provider Identifier | `string` |
| 2 | `PROVIDER_MEDICAID_ID` | `MedicaidProviderID` | Provider Identifier | `string` |
| 3 | `PROVIDER_ENTITY_TYPE` | `ProviderType` | Provider Demographics | `string` |
| 4 | `PROVIDER_FIRST_NAME` | `FirstName` | Provider Demographics | `string` |
| 5 | `PROVIDER_MIDDLE_NAME` | `MiddleName` | Provider Demographics | `string` |
| 6 | `PROVIDER_LAST_NAME` | `LastName` | Provider Demographics | `string` |
| 7 | `PROVIDER_NAME_PREFIX` | `NamePrefix` | Provider Demographics | `string` |
| 8 | `PROVIDER_NAME_SUFFIX` | `NameSuffix` | Provider Demographics | `string` |
| 9 | `PROVIDER_CREDENTIALS` | `Credentials` | Provider Demographics | `string` |
| 10 | `PROVIDER_ORGANIZATION_NAME` | `OrganizationName` | Provider Demographics | `string` |
| 11 | `PROVIDER_LEGAL_NAME` | `LegalName` | Provider Demographics | `string` |
| 12 | `PROVIDER_DBA_NAME` | `DBAName` | Provider Demographics | `string` |
| 13 | `PROVIDER_TAX_ID` | `TaxID` | Provider Identifier | `string` |
| 14 | `PROVIDER_SEX` | `Gender` | Provider Demographics | `string` |
| 15 | `PROVIDER_DATE_OF_BIRTH` | `DateOfBirth` | Provider Demographics | `date` |
| 16 | `PROVIDER_TAXONOMY_CODE` | `TaxonomyCode` | Provider Classification | `string` |
| 17 | `PROVIDER_SPECIALTY` | `Specialty` | Provider Classification | `string` |
| 18 | `ACCEPTING_NEW_PATIENTS_INDICATOR` | `AcceptingNewPatients` | Provider Network | `boolean` |
| 19 | `PROVIDER_LOCATION_ID` | `LocationID` | Provider Location | `string` |
| 20 | `PROVIDER_ADDRESS_TYPE` | `AddressType` | Provider Location | `string` |
| 21 | `PROVIDER_ADDRESS_LINE_1` | `AddressLine1` | Provider Location | `string` |
| 22 | `PROVIDER_ADDRESS_LINE_2` | `AddressLine2` | Provider Location | `string` |
| 23 | `PROVIDER_CITY` | `City` | Provider Location | `string` |
| 24 | `PROVIDER_STATE` | `State` | Provider Location | `string` |
| 25 | `PROVIDER_ZIP_CODE` | `ZipCode` | Provider Location | `string` |
| 26 | `PROVIDER_COUNTY_CODE` | `CountyCode` | Provider Location | `string` |
| 27 | `PROVIDER_PHONE_NUMBER` | `Phone` | Provider Contact | `string` |
| 28 | `PROVIDER_FAX_NUMBER` | `Fax` | Provider Contact | `string` |
| 29 | `PROVIDER_EMAIL_ADDRESS` | `Email` | Provider Contact | `string` |
| 30 | `PROVIDER_MEDICAID_EFFECTIVE_DATE` | `MedicaidEffectiveDate` | Medicaid Enrollment | `date` |
| 31 | `PROVIDER_MEDICAID_END_DATE` | `MedicaidEndDate` | Medicaid Enrollment | `date` |
| 32 | `PROVIDER_MEDICAID_ENROLLMENT_STATUS` | `EnrollmentStatus` | Medicaid Enrollment | `string` |
| 33 | `PROVIDER_ENROLLMENT_APPLICATION_DATE` | `ApplicationDate` | Medicaid Enrollment | `date` |

### Important invariant

For `MEDICAID_PROVIDER_DEMOGRAPHICS_V1`:

```text
each standardized_col_name
    → exactly one default lob_target
```

The application architecture may continue to support configured alternative targets in the future, but **this initial V1 seed must not invent alternative targets**.

Changing `Standardized Col` must auto-populate its configured `LOB Target`.

The AI/retrieval stack decides only the `standardized_col_name`.

It must not independently choose `lob_target`.

---

## 5. Alias and Transformation Baseline

These aliases are not exhaustive. They are the initial deterministic/semantic catalogue evidence and fixture vocabulary.

| Standardized Col | Raw alias examples | Initial transformation rule |
|---|---|---|
| `PROVIDER_NPI` | NPI, NPI 1, NPI1, NPI Type 1, Type 1 NPI, Individual NPI, Provider NPI, Rendering NPI | Trim; preserve as string; validate 10 digits when populated |
| `PROVIDER_MEDICAID_ID` | Medicaid Provider ID, Medicaid ID, State Provider ID, State Medicaid ID, MMIS Provider ID | Trim; preserve leading zeros |
| `PROVIDER_ENTITY_TYPE` | Provider Type, Entity Type, Entity Type Code, Provider Entity Type, Individual Group Facility | Normalize configured source values only; do not infer unsupported values |
| `PROVIDER_FIRST_NAME` | First Name, Provider First Name, Prov First Name, FName, Given Name | Trim whitespace; normalize casing only if configured |
| `PROVIDER_MIDDLE_NAME` | Middle Name, Provider Middle Name, Prov Middle Name, MName, Middle Initial, MI | Trim whitespace; preserve provided value |
| `PROVIDER_LAST_NAME` | Last Name, Provider Last Name, Prov Last Name, LName, Surname, Family Name | Trim whitespace; normalize casing only if configured |
| `PROVIDER_NAME_PREFIX` | Prefix, Name Prefix, Provider Prefix, Title | Trim whitespace |
| `PROVIDER_NAME_SUFFIX` | Suffix, Name Suffix, Provider Suffix, Jr Sr | Trim whitespace |
| `PROVIDER_CREDENTIALS` | Credentials, Credential, Degree, Provider Credential, Provider Credentials | Trim; preserve compound credentials |
| `PROVIDER_ORGANIZATION_NAME` | Organization Name, Provider Organization Name, Practice Name, Group Name, Facility Name | Trim whitespace |
| `PROVIDER_LEGAL_NAME` | Legal Name, Provider Legal Name, Legal Business Name, Business Legal Name | Trim whitespace |
| `PROVIDER_DBA_NAME` | DBA, DBA Name, Doing Business As, Practice DBA, Other Organization Name | Trim whitespace |
| `PROVIDER_TAX_ID` | Tax ID, TaxID, TIN, Federal Tax ID, Employer Tax ID | Trim; remove formatting only if configured; preserve leading zeros |
| `PROVIDER_SEX` | Sex, Gender, Provider Sex, Provider Gender | Normalize only through configured code mapping |
| `PROVIDER_DATE_OF_BIRTH` | DOB, Date of Birth, Birth Date, Provider DOB, Provider Birth Date | Normalize to configured output date format |
| `PROVIDER_TAXONOMY_CODE` | Taxonomy, Taxonomy Code, Provider Taxonomy, Primary Taxonomy, Healthcare Provider Taxonomy Code | Trim; uppercase when alphanumeric code |
| `PROVIDER_SPECIALTY` | Specialty, Provider Specialty, Primary Specialty, Specialty Description | Trim; use configured code/description mapping only |
| `ACCEPTING_NEW_PATIENTS_INDICATOR` | Accepting New Patients, Accept New Patients, New Patients, Accepting Patients, ANP Indicator | Normalize configured yes/no values |
| `PROVIDER_LOCATION_ID` | Location ID, Provider Location ID, Service Location ID, Practice Location ID | Trim; preserve leading zeros |
| `PROVIDER_ADDRESS_TYPE` | Address Type, Provider Address Type, Location Type, Service Address Type | Normalize configured values only |
| `PROVIDER_ADDRESS_LINE_1` | Address 1, Address Line 1, Provider Address 1, Service Address 1, Practice Address 1, Street 1 | Trim whitespace |
| `PROVIDER_ADDRESS_LINE_2` | Address 2, Address Line 2, Provider Address 2, Service Address 2, Practice Address 2, Street 2 | Trim whitespace |
| `PROVIDER_CITY` | City, Provider City, Service City, Practice City | Trim whitespace |
| `PROVIDER_STATE` | State, Provider State, Service State, Practice State, State Code | Normalize to configured state representation |
| `PROVIDER_ZIP_CODE` | Zip, ZIP Code, Postal Code, Provider Zip, Service Zip, Practice Zip | Preserve leading zeros; normalize ZIP/ZIP+4 only if configured |
| `PROVIDER_COUNTY_CODE` | County Code, Provider County, County, Service County Code | Trim; preserve leading zeros |
| `PROVIDER_PHONE_NUMBER` | Phone, Phone Number, Provider Phone, Telephone, Service Phone, Practice Phone | Normalize punctuation only if configured; preserve extension separately if unsupported |
| `PROVIDER_FAX_NUMBER` | Fax, Fax Number, Provider Fax, Service Fax, Practice Fax | Normalize punctuation only if configured |
| `PROVIDER_EMAIL_ADDRESS` | Email, Email Address, Provider Email, Service Email, Practice Email | Trim; lowercase only if configured |
| `PROVIDER_MEDICAID_EFFECTIVE_DATE` | Medicaid Effective Date, Medicaid Eff Date, Enrollment Effective Date, Provider Effective Date, Eff Date | Normalize to configured output date format |
| `PROVIDER_MEDICAID_END_DATE` | Medicaid End Date, Medicaid Term Date, Enrollment End Date, Provider Termination Date, Term Date, End Date | Normalize to configured output date format |
| `PROVIDER_MEDICAID_ENROLLMENT_STATUS` | Enrollment Status, Medicaid Enrollment Status, Provider Status, Medicaid Status | Normalize only through configured status map |
| `PROVIDER_ENROLLMENT_APPLICATION_DATE` | Application Date, Enrollment Application Date, Medicaid Application Date, Provider Application Date | Normalize to configured output date format |

Do not implement transformations by checking every raw alias individually.

Correct transformation flow:

```text
raw header
   ↓
standardized_col_name
   ↓
standardized transformation rule
   ↓
lob_target
```

Example:

```text
NPI / NPI 1 / npi / Npi Type 1
   ↓
PROVIDER_NPI
   ↓
trim + preserve as string + validate 10 digits
   ↓
NPI
```

---

## 6. V1 Domain Values

The following are metadata only:

```text
Provider Identifier
Provider Demographics
Provider Classification
Provider Network
Provider Location
Provider Contact
Medicaid Enrollment
```

These values may populate a `domain`/`category` field.

They must never be stored as `lob_target`.

---

# PART B — DATABASE ALIGNMENT

## 7. Required Semantic Separation

The implementation must clearly distinguish:

```text
source_lob
output_schema
standardized_col_name
lob_target / output_column_name
domain
```

Do not overload the word `LOB`.

Example:

```text
source_lob = MEDICAID
standardized_col_name = PROVIDER_NPI
lob_target = NPI
domain = Provider Identifier
```

---

## 8. Output Schema Configuration

Phase 10 must introduce or adapt the existing catalogue so the application can represent:

```text
output_schema_id
source_lob
schema_name
version
active
```

and configured output columns such as:

```text
output_column_id
output_schema_id
output_column_name
ordinal_position
data_type
active
```

The existing `lob_targets` table may remain physically named that way for compatibility, but its records for this V1 must represent **final output columns**, not domains/categories.

Do not destructively rename production-style tables solely for Phase 10 if a safe compatibility layer is simpler.

---

## 9. Canonical → Output Mapping

The catalogue must support deterministic lookup:

```text
standardized_col_name
    ↓
configured mapping
    ↓
lob_target
```

For this V1, every frozen standardized column above must have one active default target.

Backend lookup is authoritative.

The frontend may display the value in the existing `LOB Target` dropdown.

---

## 10. Guarded Demo Reset / Reseed

Provide a development-only command such as:

```bash
uv run python scripts/reset_demo_data.py --confirm
```

Required flow:

```text
verify development/demo environment
  -> verify DB = agent_parser
  -> report row counts
  -> clear only approved demo/test rows
  -> preserve DB/schema/migrations
  -> seed MEDICAID_PROVIDER_DEMOGRAPHICS_V1
  -> seed aliases and transformation metadata
  -> seed baseline approved history
  -> rebuild approved memory
  -> seed Tier 3 registry
  -> rebuild semantic index
  -> validate relational integrity
```

Never:

```text
DROP DATABASE agent_parser
DROP application tables
remove migration history
modify unrelated SQL Server objects
```

---

# PART C — SYNTHETIC PROVIDER DATA

## 11. Synthetic Data Rules

Official Phase 10 fixtures must be:

```text
synthetic
realistic
internally consistent
clearly documented
non-PHI
```

Do not use real provider confidential data or member PHI.

NPI-like values used in fixtures are synthetic test values and must be labelled as such.

---

## 12. Baseline Provider Roster

Create:

```text
MEDICAID_TX_R1001_Aetna_20261001T090000.xlsx
```

Recommended baseline raw headers:

```text
NPI
Medicaid Provider ID
Provider Type
Provider First Name
Provider Middle Name
Provider Last Name
Credentials
Organization Name
Tax ID
Gender
Taxonomy Code
Specialty
Accepting New Patients
Location ID
Address Type
Address Line 1
Address Line 2
City
State
Zip
County Code
Phone
Fax
Email
Medicaid Effective Date
Medicaid End Date
Enrollment Status
Application Date
```

Use approximately 40–50 synthetic provider rows.

The baseline should be manually/governedly approved by the seed workflow so that later tier fixtures have legitimate historical evidence.

---

## 13. Expected Baseline Mapping Examples

```text
NPI                       → PROVIDER_NPI                         → NPI
Medicaid Provider ID      → PROVIDER_MEDICAID_ID                 → MedicaidProviderID
Provider First Name       → PROVIDER_FIRST_NAME                  → FirstName
Provider Last Name        → PROVIDER_LAST_NAME                   → LastName
Taxonomy Code             → PROVIDER_TAXONOMY_CODE               → TaxonomyCode
Address Line 1            → PROVIDER_ADDRESS_LINE_1              → AddressLine1
Zip                       → PROVIDER_ZIP_CODE                     → ZipCode
Phone                     → PROVIDER_PHONE_NUMBER                → Phone
Medicaid Effective Date   → PROVIDER_MEDICAID_EFFECTIVE_DATE     → MedicaidEffectiveDate
Enrollment Status         → PROVIDER_MEDICAID_ENROLLMENT_STATUS  → EnrollmentStatus
```

Provide a complete machine-readable manifest from the frozen catalogue.

---

# PART D — TIER CERTIFICATION FIXTURES

## 14. Tier 0 — Exact Structure

Create:

```text
MEDICAID_FL_R9001_Molina_20261015T090000.xlsx
```

Use the same raw header structure and positions as the baseline but different synthetic values/context.

Expected:

```text
Tier 0 = match
tier_used = tier_0
```

The final target for each resolved standardized column must equal the frozen V1 target.

---

## 15. Tier 1 — Same Roster Context, Changed Structure

Create:

```text
MEDICAID_TX_R1001_Aetna_20261020T090000.xlsx
```

Preserve:

```text
source_lob = MEDICAID
state = TX
roster_id = R1001
provider_name = Aetna
```

Deliberately reorder columns and add/remove at least one header so Tier 0 misses.

Expected:

```text
Tier 0 = no_match
Tier 1 = match
tier_used = tier_1
```

---

## 16. Tier 2 — Similar Structure, Different Context

Create:

```text
MEDICAID_OH_R8001_CareSource_20261021T090000.xlsx
```

Use a different provider/state/roster but similar headers.

Construct the multiset so the overlap deterministically exceeds the configured Tier 2 threshold.

Expected:

```text
Tier 0 = no_match
Tier 1 = no_match
Tier 2 = match
```

Certification must report the actual Jaccard score.

---

## 17. Tier 3 — Global Approved Alias

Create:

```text
MEDICAID_CA_R7001_HealthNet_20261022T090000.xlsx
```

Use a materially different structure and include raw aliases such as:

```text
Npi Type 1
Prov FName
Prov LName
Primary Taxonomy
Practice Zip
```

Seed approved Tier 3 entries so at least several of these resolve globally.

Examples:

```text
Npi Type 1      → PROVIDER_NPI
Prov FName      → PROVIDER_FIRST_NAME
Prov LName      → PROVIDER_LAST_NAME
Practice Zip    → PROVIDER_ZIP_CODE
```

Expected:

```text
Tier 0-2 = no_match for target rows
Tier 3 = match
```

`lob_target` is then derived from the standardized column.

---

## 18. Semantic Fallback

Create:

```text
MEDICAID_NY_R6001_Fidelis_20261023T090000.xlsx
```

Include previously unseen but meaningful headers such as:

```text
National Prov Identifier
Servicing Provider Given Name
Provider Practice Postal
Medicaid Participation Begin Dt
```

Do not seed these exact aliases into memory.

Expected semantic truths:

```text
National Prov Identifier
    → PROVIDER_NPI

Servicing Provider Given Name
    → PROVIDER_FIRST_NAME

Provider Practice Postal
    → PROVIDER_ZIP_CODE

Medicaid Participation Begin Dt
    → PROVIDER_MEDICAID_EFFECTIVE_DATE
```

Top-K must include the expected standardized column.

Phase 8 may select among Top-K when configured.

---

## 19. NO_VALID_MAPPING Fixture

Create:

```text
MEDICAID_TX_R5001_Aetna_20261024T090000.xlsx
```

Include realistic non-business-output metadata:

```text
Vendor_Comments
Internal_Load_Batch
Source_Record_Hash
Upload_Timestamp
Source_File_Row_Number
```

These must not be force-mapped to provider demographics.

---

# PART E — TARGET / TRANSFORMATION TESTS

## 20. NPI Variant Test

At minimum test:

```text
NPI
NPI 1
npi
NPI1
Npi Type 1
Provider NPI
Rendering NPI
```

Expected standardized result:

```text
PROVIDER_NPI
```

Expected V1 LOB Target:

```text
NPI
```

Target must be auto-populated by catalogue lookup, not selected by AI.

---

## 21. Address Variant Test

Test raw variants:

```text
Address 1
Address Line 1
Provider Address 1
Service Address 1
Practice Address 1
Street 1
```

Expected:

```text
PROVIDER_ADDRESS_LINE_1
    ↓
AddressLine1
```

Similarly verify AddressLine2, City, State, ZipCode, CountyCode, Phone, Fax, and Email.

---

## 22. Name Variant Test

Test:

```text
FName
Provider First Name
Prov First Name
Given Name
```

Expected:

```text
PROVIDER_FIRST_NAME
    ↓
FirstName
```

Test equivalent last/middle/prefix/suffix/credential variants.

---

## 23. Medicaid Enrollment Date Variant Test

Test:

```text
Eff Date
Medicaid Eff Date
Provider Effective Date
Enrollment Effective Date
```

Expected:

```text
PROVIDER_MEDICAID_EFFECTIVE_DATE
    ↓
MedicaidEffectiveDate
```

And:

```text
Term Date
End Date
Medicaid Term Date
Provider Termination Date
Enrollment End Date
```

Expected:

```text
PROVIDER_MEDICAID_END_DATE
    ↓
MedicaidEndDate
```

---

# PART F — PHASE 9 / GUARDRAIL CERTIFICATION

## 24. Invalid Target Test

Attempt:

```text
PROVIDER_NPI
    ↓
DateOfBirth
```

Expected:

```text
BLOCK
```

because `DateOfBirth` is not the configured output target for `PROVIDER_NPI` in V1.

---

## 25. Correct Target Test

Expected:

```text
PROVIDER_NPI
    ↓
NPI
```

Result:

```text
PASS
```

---

## 26. Datatype Test

Examples:

```text
PROVIDER_DATE_OF_BIRTH → DateOfBirth → date
PROVIDER_ZIP_CODE      → ZipCode     → string
PROVIDER_NPI           → NPI         → string
```

NPI/ZIP/TAX ID must be stored/transformed as strings so leading zeros are not lost.

---

## 27. Duplicate Canonical Test

Example source:

```text
NPI
Provider NPI
```

both mapping to:

```text
PROVIDER_NPI
```

Expected initial Phase 9 outcome:

```text
Needs Review
```

unless the existing explicit business rule says otherwise.

---

# PART G — DATABASE VERIFICATION

## 28. Required Table Verification

For every certification fixture inspect and assert relevant records across:

```text
source_files
source_sheets
source_headers
structure_fingerprints
mapping_decisions
approved_mapping_memory
tier3_mapping_staging
tier3_mapping_registry
audit_events
semantic_index_versions
canonical_embeddings
mapping_policy_versions
mapping_policy_evaluations (if present)
```

Also verify the catalogue/output-target relationship used to derive `lob_target`.

---

## 29. Mapping Decision Contract

For a resolved row, verify at minimum:

```text
raw_col
standardized_col_id
standardized_col_name
lob_target_id / output_column_id
lob_target / output_column_name
source_lob
tier_used
reasoning_summary
status
catalogue_version
output_schema_version
provenance
```

Example:

```text
raw_col = "Npi Type 1"
standardized_col_name = "PROVIDER_NPI"
lob_target = "NPI"
source_lob = "MEDICAID"
tier_used = "tier_3"
```

---

# PART H — CERTIFICATION COMMANDS

## 30. Tier Certification

Provide:

```bash
uv run python scripts/certify_tiers.py
```

Report:

```text
Database reset/reseed        PASS
Catalogue V1                 PASS
Baseline history             PASS
Tier 0                       PASS
Tier 1                       PASS
Tier 2                       PASS
Tier 3                       PASS
Semantic fallback            PASS
Target derivation            PASS
NO_VALID_MAPPING             PASS
Phase 9 target validation    PASS
```

Values must be computed.

---

## 31. Full Certification

Provide:

```bash
uv run python scripts/certify_agent_mapper.py
```

Flow:

```text
environment checks
 -> reset/reseed
 -> validate 33 frozen catalogue mappings
 -> semantic rebuild
 -> tier certification
 -> semantic certification
 -> Phase 8 optional integration
 -> Phase 9 certification
 -> privacy checks
 -> performance checks
 -> final report
```

Reports:

```text
reports/agent_mapper_certification.json
reports/agent_mapper_certification.md
```

Optional unavailable model/provider tests must report `SKIPPED`, not false PASS.

---

# PART I — PLAYWRIGHT

## 32. Required Browser Flow

```text
reset/reseed
 -> start app
 -> upload baseline
 -> extract headers
 -> verify Standardized Col
 -> verify LOB Target auto-population
 -> approve/save
 -> Tier 0 fixture
 -> Tier 1 fixture
 -> Tier 2 fixture
 -> Tier 3 fixture
 -> semantic fixture
 -> NO_VALID_MAPPING fixture
 -> target validation/guardrail
 -> save
 -> reopen
 -> export
```

For NPI specifically verify:

```text
select/resolve PROVIDER_NPI
    ↓
LOB Target becomes NPI
```

without an AI/provider selecting `NPI`.

---

# PART J — PRIVACY / RESILIENCE / PERFORMANCE

## 33. Privacy

- synthetic data only for official certification
- no full roster rows/files sent to hosted AI
- local-only mode disables hosted calls
- logs must not expose API keys
- logs must avoid sensitive row dumps
- external provider payloads are documented/minimized

---

## 34. Resilience

Certify:

```text
JEV unavailable/401/timeout/rate-limit
Ollama unavailable
local model missing/OOM
embedding model unavailable
semantic index stale
```

Manual mapping remains functional.

---

## 35. Performance

Report p50/p95 for:

```text
upload/extraction
Tier 0
Tier 1
Tier 2
Tier 3
semantic retrieval
Phase 8 where available
Phase 9
full roster mapping
```

Use realistic synthetic provider roster sizes.

---

# PART K — ACCEPTANCE CRITERIA

## 36. Catalogue Alignment

- [x] `source_lob` and `lob_target` are semantically distinct.
- [x] `LOB Target` means final output column.
- [x] domain/category values are not stored as LOB targets.
- [x] `MEDICAID_PROVIDER_DEMOGRAPHICS_V1` exists.
- [x] all 33 frozen standardized columns exist.
- [x] all 33 frozen LOB targets exist.
- [x] every standardized column has exactly one default V1 target.
- [x] AI/retrieval selects standardized columns only.
- [x] target auto-populates by deterministic catalogue lookup.
- [x] backend validates the standardized→target relationship.

## 37. Data / Seed

- [x] official certification data is synthetic and Medicaid-provider-like.
- [x] meaningless official demo dump rows are removed.
- [x] seed is relationally coherent.
- [x] seed is reproducible.
- [x] DB/schema/migration history is preserved.
- [x] reset refuses unsafe environments.

## 38. Mapping Variants

- [x] all NPI variants resolve to `PROVIDER_NPI`.
- [x] `PROVIDER_NPI` auto-targets `NPI`.
- [x] name variants resolve correctly.
- [x] address variants resolve correctly.
- [x] enrollment date variants resolve correctly.
- [x] ZIP/NPI/ID fields preserve string semantics.

## 39. Tiers

- [x] Tier 0 fixture passes.
- [x] Tier 1 fixture passes after Tier 0 miss.
- [x] Tier 2 fixture passes after Tier 0/1 miss.
- [x] Tier 2 overlap is reported.
- [x] Tier 3 fixture passes after Tier 0-2 miss.
- [x] semantic fixture falls through all memory tiers.
- [x] expected truth appears in semantic Top-K.
- [x] NO_VALID_MAPPING fixture does not force-map unknown fields.

## 40. Governance

- [x] invalid standardized→target combination is blocked.
- [x] correct target combination passes.
- [x] duplicate canonical scenario is reviewed.
- [x] backend is authoritative.
- [x] model confidence cannot override target validation.

## 41. End-to-End / Reports

- [x] XLSX fixture workflow passes.
- [x] representative CSV workflow passes.
- [x] full browser workflow passes.
- [x] save/reopen/export works.
- [x] DB evidence is verified for each tier.
- [x] tier certification command exists.
- [x] full certification command exists.
- [x] JSON certification report exists.
- [x] Markdown certification report exists.
- [x] optional unavailable providers/models report SKIPPED.
- [x] applicable Phase 1-9 regression tests pass.

---

# PART L — REQUIRED COMPLETION REPORT

## 42. Codex Must Report

1. files/components changed
2. schema/data migrations
3. old LOB Target assumptions corrected
4. exact demo tables cleaned/reseeded
5. proof that all 33 V1 mappings were seeded
6. exact standardized→target mapping validation results
7. baseline fixture result
8. Tier 0 result
9. Tier 1 result
10. Tier 2 overlap/result
11. Tier 3 result
12. semantic result
13. NPI variant result
14. address/name/date variant results
15. no-mapping result
16. Phase 9 invalid-target result
17. DB verification evidence
18. certification command output
19. report paths
20. pytest results
21. Vitest results
22. Playwright results
23. browser walkthrough evidence
24. privacy/performance results
25. known limitations
26. PASS/FAIL for every criterion

Stop after Phase 10.

---

## 43. Frozen Phase 10 Decisions

1. `source_lob` is business context; for these fixtures it is `MEDICAID`.
2. `standardized_col_name` is the internal canonical normalization layer.
3. `lob_target` is the exact final output column name.
4. domain/category is separate metadata.
5. The initial output schema is `MEDICAID_PROVIDER_DEMOGRAPHICS_V1`.
6. The 33 standardized→target mappings in this document are frozen for V1.
7. V1 provides one default target per standardized column and does not invent alternatives.
8. AI/retrieval never independently chooses `lob_target`.
9. Target is deterministically derived after Standardized Col resolution.
10. NPI variants map to `PROVIDER_NPI`, which maps to output column `NPI`.
11. Provider demographic/location/contact/classification/Medicaid-enrollment fields form the initial V1 scope.
12. Official certification fixtures use synthetic data only.
13. Meaningless dump data does not remain in the official demo seed.
14. `agent_parser` database/schema/migrations are preserved.
15. Tier 0-3, semantic fallback, target derivation, no-mapping, and Phase 9 validation are all certified with dedicated fixtures.
16. UI/API results and SQL Server state are both verified.
17. Mandatory automated tests do not depend on paid provider APIs.
18. Optional unavailable providers/models report `SKIPPED`.
19. Phase 10 does not add a new AI model, tier, vector database, or cloud deployment.

# Scalar and vector fields

Updated 20 October 2026. [Guide index](README.md) · [Data model](../DATA-MODEL.md)

A scalar has one mapping occurrence. A vector can have many numbered mapping occurrences.
This is about repeated source columns, not the numerical embeddings used for semantic search. It does not split several languages stored inside one cell.

## Start here

In Header Detection History, select **Medicaid Provider Demographics V2 — repeating fields** before uploading a new file. V1 remains available with its original 33 fixed fields.

V2 contains 41 scalar definitions, including the [billing, directory and age additions](../V2-CATALOGUE-AMENDMENTS.md), and these two vectors:

| Standardized field | Target template | Example concrete targets |
|---|---|---|
| PROVIDER_SPECIALTY | Specialty_* | Specialty_1, Specialty_2, Specialty_42 |
| PROVIDER_LANGUAGE | Provider_language_* | Provider_language_1, Provider_language_2, Provider_language_42 |

There is no configured maximum number of slots. The application creates a concrete target only when a mapping needs it. Existing upload-width limits and SQL's positive whole-number storage limits still apply.

## What the asterisk means

```text
PROVIDER_SPECIALTY + occurrence 7
                 ↓
            Specialty_*
                 ↓
            Specialty_7
```

The model chooses the standardized meaning. The backend resolves the occurrence and target. An asterisk is never an approved output column name.

## Examples

| Source column | Standardized field | Selected LOB target |
|---|---|---|
| Primary Specialty | PROVIDER_SPECIALTY | Specialty_1 |
| Secondary Specialty | PROVIDER_SPECIALTY | Specialty_2 |
| Addl Specialty | PROVIDER_SPECIALTY | Specialty_3 |
| Additional Specialty 7 | PROVIDER_SPECIALTY | Specialty_7 |
| Language 1 | PROVIDER_LANGUAGE | Provider_language_1 |
| Language3 | PROVIDER_LANGUAGE | Provider_language_3 |
| Language_42 | PROVIDER_LANGUAGE | Provider_language_42 |

Numbers are preserved: Language 1 and Language 7 produce slots 1 and 7. The app does not shift Language 7 into slot 2 because a gap exists.

Primary/First mean 1, Secondary/Second mean 2, and Tertiary/Third mean 3. Addl/Additional without an explicit number means 3, following the agreed Specialty example. A number alongside Additional takes precedence over that fallback.

## If the header is unclear

```text
Language                 → no occurrence supplied
Primary Specialty 2      → conflicting occurrence cues
Language 1 2             → more than one number
```

The row asks for review. Enter a positive number in **Vector occurrence** beside its LOB target. Leaving that input selects nothing automatically. The concrete target appears after the field loses focus; save the draft afterward.

Selecting a vector canonical manually also tries to resolve the number from that column's header. A vector's LOB dropdown contains its concrete instances; the occurrence input lets you create another slot without creating another canonical definition.

## Duplicate rules

| Situation | Result |
|---|---|
| Primary Specialty → Specialty_1; Secondary Specialty → Specialty_2 | Valid repeating field. |
| Two source columns → Specialty_1 | Approval blocked; both affected columns are highlighted. |
| Two source columns choose the same scalar canonical | Existing scalar duplicate warning and reviewed-override rules apply. |

Different occurrences do not need a duplicate-canonical override. Vector target collisions cannot be bypassed with a scalar duplicate override.

## What is saved in SQL

```text
canonical_columns
  field_type = vector
  vector_target_template = Specialty_*
  default_lob_target_id → wildcard definition
            ↓
lob_targets
  Specialty_*              configuration definition
  Specialty_42             concrete runtime instance
    vector_canonical_id → PROVIDER_SPECIALTY's canonical ID
    vector_occurrence = 42
            ↓
sheet_mapping_runs         draft choices and target-resolution evidence
            ↓ human approval
mapping_decisions          concrete target foreign key
approved_mapping_memory    reviewed mapping reusable by later files
```

The catalogue version records field kinds and wildcard definitions. Creating slot 42 is operational work, so it does not change the catalogue version or stale the semantic index. Concrete instances are included in runtime memory checks but excluded from configuration imports/exports and version hashes. Historical decisions retain their concrete target names.

The canonical editor exposes **Field kind** and **Vector target template**. A vector needs an active default LOB target named exactly like its template. Generated instances cannot be edited as ordinary target definitions, and a vector with existing instances cannot be redefined in place.

## Installation and testing

Migration `015_vector_fields.sql` adds the metadata and installs V2 through the migration runner. It preserves V1 definitions, uploads, saved drafts, and approvals. Existing files stay attached to their original output version. Rebuild the semantic index after the new catalogue is installed, then select V2 for new repeating-field workflows.

Use the [test CSV](../examples/vector-fields/MEDICAID_TX_RVECT01_ExampleClinic_20261020T100000.csv) with V2. Suggested mappings are the examples above; review them before approval.

The [mixed scalar/vector CSV](../examples/vector-fields/MEDICAID_TX_RMIXVEC01_ExampleClinic_20261020T100000.csv) adds Rendering NPI, First Name, Last Name, City, and State alongside the three specialties and Language slots 1, 2, 3, and 42. Header detection correctly suggests row 1 with score 0.9083. This is a ranking score, not a probability. It recognizes numbered labels without changing their occurrence numbers.

The SQL/browser tests use `agent_parser_cr001_test`, fake embeddings and Qwen, and no paid JEV calls. With the guarded test database migrated, run the browser suite from `ui`:

```powershell
npm.cmd run test:e2e:vectors
```


## Check the stored table values yourself

```sql
SELECT canonical_id, canonical_name, field_type, vector_target_template
FROM agent_mapper.canonical_columns
WHERE field_type = 'vector'
ORDER BY canonical_name;
```

The two V2 rows return `PROVIDER_LANGUAGE / vector / Provider_language_*` and `PROVIDER_SPECIALTY / vector / Specialty_*`. Existing V1 rows remain scalar. Their IDs start with `medicaid.v1.`; new V2 IDs start with `medicaid.v2.`. This classification is stored in SQL and read by the backend and UI. It is not only a display label.

A catalogue extension changes the catalogue version. Existing drafts may ask for an explicit Re-run Mapping before approval; saved approvals and exports remain unchanged.

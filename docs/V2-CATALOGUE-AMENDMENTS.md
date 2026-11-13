# V2 field changes

Updated 27 October 2026. These changes apply to **Medicaid Provider Demographics V2**.
V1 keeps its original fields and names.

## What you should see

| Source column example | Standardized column | LOB target |
|---|---|---|
| Tax ID | `PROVIDER_TAX_ID` | **TIN** |
| Provider Type | **PROVIDER_TYPE** | `ProviderType` |
| DirectoryPrint Indicator | `DIRECTORY_PRINT_INDICATOR` | `DirectoryPrintIndicator` |
| Age Restrictions | `AGE_RESTRICTIONS` | `AgeRestrictions` |
| Billing Address Type | `BILLING_ADDRESS_TYPE` | `BillingAddressType` |
| Billing Address 1 | `BILLING_ADDRESS_LINE_1` | `BillingAddressLine1` |
| Billing Address 2 | `BILLING_ADDRESS_LINE_2` | `BillingAddressLine2` |
| Billing City | `BILLING_CITY` | `BillingCity` |
| Billing State | `BILLING_STATE` | `BillingState` |
| Billing ZIP | `BILLING_ZIP_CODE` | `BillingZipCode` |
| Billing County Code | `BILLING_COUNTY_CODE` | `BillingCountyCode` |

V2 now has **43 field definitions: 41 scalar and 2 vector**.
Specialty and Language remain the two repeating vector fields.

## Example: service and billing addresses stay separate

```mermaid
flowchart LR
  A["Practice Address 1: 100 Example Street"] --> B["PROVIDER_ADDRESS_LINE_1"]
  B --> C["AddressLine1"]
  D["Billing Address 1: PO Box 100"] --> E["BILLING_ADDRESS_LINE_1"]
  E --> F["BillingAddressLine1"]
```

| Incoming value | Meaning | Handling |
|---|---|---|
| DirectoryPrint Indicator = `true` | Include the provider in the printed directory | Boolean field. Configured rules also recognize Yes/No and Y/N. |
| Age Restrictions = `0-18` | Patient ages accepted by the practice | Keep the range as text. This is not the provider's birth date. |
| Billing ZIP = `07801-1234` | Billing address ZIP+4 | Keep the leading zero and ZIP+4 as text. |
| Tax ID = `001234567` | Provider tax identifier | Keep leading zeros. The output name is now TIN. |

The normal application exports **mapping decisions**. These configured value rules do not
mean that the application now produces a fully transformed roster file.

## How the linked tables work

```mermaid
flowchart TD
  Schema["output_schemas: V2"] --> Target["lob_targets: output names and types"]
  Canonical["canonical_columns: meaning, type and default target"] --> Target
  Canonical --> Alias["canonical_aliases: labels such as Billing ZIP"]
  Canonical --> Allowed["canonical_lob_applicability: allowed targets"]
  Allowed --> Target
  Canonical --> Rules["canonical_transformation_rules: configured value handling"]
  Canonical --> Version["catalogue_versions: saved catalogue snapshot"]
  Alias --> Version
  Target --> Version
  Rules --> Version
  Version --> Index["semantic_index_versions + canonical_embeddings"]
  Index --> Search["BM25 + header cosine + RRF Top-K"]
  Search --> Review["UI review: standardized column and LOB target"]
  Review --> Decision["mapping_decisions and approved mapping history"]
  Decision --> Memory["approved_mapping_memory: later Tier 0/1/2 reuse"]
```

- The migration adds nine canonical records, their targets, aliases, allowed pairs and value rules.
- It renames the current Tax ID target to **TIN**, and the entity-type field to **PROVIDER_TYPE**.
- A new catalogue version and audit event record the change. Rebuilding the local index makes
  the added names and meanings available to search and model candidate selection.
- A follow-up migration clarifies the seven V2 service-address meanings and adds labels such
  as **Practice Address 2**. These labels stay separate from billing-address aliases.
- The migration does **not** add approved mapping memory, Tier-3 knowledge or sample uploads.
  Those records must come from normal review and approval.

## Why some IDs still contain the old names

| Stable internal ID | Current displayed name |
|---|---|
| `medicaid.v2.TaxID` | `TIN` |
| `medicaid.v2.provider_entity_type` | `PROVIDER_TYPE` |

Existing decisions, approved memory and Tier-3 entries point to these IDs. Keeping the IDs
avoids breaking those links. Current dropdowns and new mapping exports use the new display
names. Old approved snapshots and captured model responses remain historical records.

## Test the changes

Use the [V2 test workbook](../outputs/v2-catalogue-amendments-20261027/MEDICAID_TX_RV2AMEND27_ExampleCare_20261027T180000.xlsx).

1. Select **V2 before uploading**. Keep the supplied filename.
2. Select **V2Amendments** and explicitly choose **header row 1**. Save Header.
3. Start mapping. The `ReadMe` sheet lists the expected result for every source column.
4. Check that practice and billing addresses use different standardized columns and targets.
5. Check **TIN**, **PROVIDER_TYPE**, the directory flag and the age range.
6. Review the suggestions. Save and approve only when you agree with them.

New fields do not automatically have approved tier memory. They can first reach the model
pipeline, or be selected manually. Repeating an approved file may then use approved memory.
The earlier workbook demonstrating all three memory tiers is a separate test.

For a more difficult preview test, use the [nested-header workbook](../outputs/complex-v2-nested-20261112/MEDICAID_TX_RHXV227B_LongformCareNested_20261112T103000.xlsx).
It keeps the 50 column names from the [original LongformCare workbook](../outputs/complex-v2-longform-20261027/MEDICAID_TX_RHXV227B_LongformCare_20261027T190000.xlsx).
Choose **Provider_Demographics** and **row 11** for the first block. Rows 25 and 39 repeat the same child headers.
Scroll through the preview to see all three blocks. Both files contain fictional records.

If you already had a mapping draft open before this catalogue update, use **Re-run Mapping**
to create a run against the new catalogue. An old saved run does not rewrite itself.

Source of truth: `backend/app/data/medicaid_v2_amendments.json`,
`backend/app/data/medicaid_v2_address_context.json`, `backend/app/output_schema/v2_amendments.py`,
and migrations `017_medicaid_v2_amendments.sql` and `018_medicaid_v2_address_context.sql`.

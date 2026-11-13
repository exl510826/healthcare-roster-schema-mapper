# Test JEV and the Qwen fallback

Use the Excel file in this folder. It has **16 columns and 4 fictional records**, with headers on **row 1**.

## Run it

1. In Mapping Workspace, select **Medicaid Provider Demographics V1**.
2. Upload the `.xlsx` file from this folder. Keep its filename and headers unchanged.
3. Choose **Provider_Demographics**, check **row 1**, then save the header selection.
4. Start mapping using the normal mapping action. JEV must be enabled, local-only mode must be off, and the semantic index must be ready. Qwen must be available locally for the fallback.
5. When processing finishes, check each column's source and the **JEV / Qwen prompt and response** buttons.

```text
16 new source headers
        |
        v
Tiers 0, 1, 2, 3: no approved match for any column
        |
        v
Semantic candidates -> JEV batches
                          |
                          +-- Confident result -> review
                          |
                          +-- Uncertain / unresolved -> Qwen batches -> review
```

**The tiers still run. They find no matches.** This file does not turn off any app logic.

**A file cannot guarantee a Qwen call.** Qwen runs only when the JEV result meets the app's fallback conditions. Columns K and O use less explicit wording to exercise that possibility. If JEV resolves everything confidently, no Qwen call is expected. These are expected meanings for your review, not model results already obtained.

## What each column means

| Excel column | Header begins with | Intended standardized column | Intended LOB target |
| --- | --- | --- | --- |
| A | National Provider Identifier | `PROVIDER_NPI` | `NPI` |
| B | Legal First Name | `PROVIDER_FIRST_NAME` | `FirstName` |
| C | Legal Last Name | `PROVIDER_LAST_NAME` | `LastName` |
| D | State Medicaid Enrollment Identifier | `PROVIDER_MEDICAID_ID` | `MedicaidProviderID` |
| E | Primary Service Location Street Address | `PROVIDER_ADDRESS_LINE_1` | `AddressLine1` |
| F | City or Municipality | `PROVIDER_CITY` | `City` |
| G | Two-Letter State | `PROVIDER_STATE` | `State` |
| H | Five-Digit Postal ZIP Code | `PROVIDER_ZIP_CODE` | `ZipCode` |
| I | Primary Healthcare Provider Taxonomy | `PROVIDER_TAXONOMY_CODE` | `TaxonomyCode` |
| J | Effective Calendar Date | `PROVIDER_MEDICAID_EFFECTIVE_DATE` | `MedicaidEffectiveDate` |
| K | Participation boundary date | Intended: `PROVIDER_MEDICAID_END_DATE`; wording is deliberately ambiguous, so review carefully | `MedicaidEndDate` if supported |
| L | Indicator Showing Whether | `ACCEPTING_NEW_PATIENTS_INDICATOR` | `AcceptingNewPatients` |
| M | Electronic Mail Contact Address | `PROVIDER_EMAIL_ADDRESS` | `Email` |
| N | Vendor transport reconciliation digest | `NO_VALID_MAPPING` | None |
| O | Provider contact endpoint | Intended: `PROVIDER_PHONE_NUMBER`; sample values give the phone clue | `Phone` if supported |
| P | Date of Birth | `PROVIDER_DATE_OF_BIRTH` | `DateOfBirth` |

Column N is an intentional rejection example: an internal delivery reference should not become a provider field. Any AI result remains a suggestion until you review it.

## Checks completed on 23 October 2026

- Read the original workbook's 16-column layout; used fictional records in the new file.
- Read the saved sample through the app's Excel reader and memory resolver, against the current V1 approved memory and registry.
- **All 16 columns returned `no_match` at every tier, 0 through 3.** No conflicts.
- Header detection selected **row 1**, score **0.8375**, status **confident**. The score is evidence strength, not a probability.
- Verified all exported values and types, including leading zeros, dates and booleans. No formulas.
- Semantic index was ready. No JEV or Qwen inference was invoked during preparation, so final AI choices and actual fallback remain for your upload to test.
- No upload or database writes were made. Before/after counts were unchanged: source files **17**, source headers **388**, approved memory entries **199**, model call captures **80**.

**Use this for a first-run test.** Once you approve its mappings, the app can remember them. Uploading the same headers later may correctly use a memory tier. Changing only the filename does not reliably avoid structure/global memory.

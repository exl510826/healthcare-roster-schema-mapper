# Three complex roster files to test hybrid mapping

Use **Medicaid Provider Demographics V2** for all three files. Everything in them is synthetic. Each workbook has one source sheet. The expected answers are here, not inside the workbook.

## Start here

1. Open **Header Detection History**, choose **V2**, then upload one file.
2. Select the sheet and confirm the real header row shown below. The app picked the correct row in all three local checks, but marked the suggestions ambiguous. A yellow warning is expected for these unfamiliar labels. Click the correct row explicitly.
3. Click **Extract Headers**, then **Save Header**. Open **Start Mapping** from the workspace or mapping history.
4. Compare the Top-K candidates, model advice and selected field with the column checklist below. Hover over a candidate to inspect BM25, cosine and RRF evidence.
5. Correct wrong/uncertain choices and use **Save Draft**. Approval publishes reusable knowledge, so leave these as drafts while experimenting.

Fresh roster IDs and different header spellings reduce reuse. Existing approved memory can still resolve a column through tiers 0–3. That is valid behavior. These files do not force JEV or Qwen calls. JEV may resolve a column without any Qwen call.

Creating/checking these files did not upload them or add database records. Uploading them yourself will create application records.

## Which file tests what?

| File | Columns / data rows | Real header row | Main challenge |
|---|---|---:|---|
| [Similar meanings](MEDICAID_TX_RHX8BAC4FA_HybridMeanings_20261025T140000.xlsx) | 35 / 6 | 5 | National NPI versus state Medicaid ID versus tax ID versus office ID; four different dates; name suffix versus credentials. |
| [Repeating fields](MEDICAID_NJ_RHX8BAC4FB_HybridRepeats_20261025T141000.xlsx) | 27 / 8 | 1 | Five specialties and six languages, including slots 7, 12 and 42. Secondary appears before Primary; Language 42 appears before Language 1. |
| [Messy vendor export](MEDICAID_CA_RHX8BAC4FC_HybridExceptions_20261025T142000.xlsx) | 27 / 6 | 7 | Preamble, group labels, misspelled NPI, two identical phone headers, one blank header, ambiguous labels and unsupported delivery fields. |

## What was checked before delivery

- Reopened the actual XLSX files with the application parser. Every source value matched the authored data, including leading-zero tax IDs and the NJ ZIP `07102`. Dates are actual Excel dates.
- Checked header selection and all eleven repeating-field occurrences. No formulas or macros are included.
- Used the current local embedding index and the production BM25 + cosine + RRF functions. No JEV or Qwen decision calls were made.
- All 24 working-table counts were unchanged. No files, mappings, memory or model-call records were inserted.

| File | Supported, non-duplicate columns checked | Expected field present in Top-5 |
|---|---:|---:|
| 1. Similar meanings | 32 | 32 |
| 2. Repeating fields | 25 | 25 |
| 3. Messy vendor export | 18 | 17 |

These are candidate-search checks, not model-decision accuracy. Unsupported, ambiguous and duplicate columns are excluded from those counts. The catalogue can change later, and model choices can differ.

**Deliberate weakness to test:** file 3, column A is `Nationl Provider Identifer`. NPI ranked **7th** in the internal RRF pool, so it was absent from the final Top-5. Use the full canonical dropdown to choose `PROVIDER_NPI` if needed. Retrying the same five model candidates cannot make an absent field available.

## Quick examples

```text
File 1 A: National Provider Identifier ... → PROVIDER_NPI → NPI
File 1 B: State Medicaid Enrollment Identifier ... → PROVIDER_MEDICAID_ID → MedicaidProviderID
File 1 J: Jr / Sr / generational numeral ... → PROVIDER_NAME_SUFFIX → NameSuffix
File 1 K: Professional qualification letters ... → PROVIDER_CREDENTIALS → Credentials

File 2 I: Secondary clinical specialty ... → PROVIDER_SPECIALTY → Specialty_2
File 2 J: Primary clinical specialty ...   → PROVIDER_SPECIALTY → Specialty_1
File 2 M: Clinical specialty 12 ...       → PROVIDER_SPECIALTY → Specialty_12
File 2 N: Patient communication language 42 ... → PROVIDER_LANGUAGE → Provider_language_42
```

In file 2, the **invoice tracking** column is not a spoken language. The **brochure print quantity** column is not a clinical specialty. Both should end as `NO_VALID_MAPPING`, even though they contain tempting words.

In file 3, columns **O and P** have the exact same phone label but different values. Unresolved duplicate labels need individual review. Decide which phone belongs in the single scalar output. Do not blindly approve both. Column **X** has no label and should be `NO_VALID_MAPPING`. Columns **U–W** lack a clear business meaning; a confident guess is not a reliable result.

## Column-by-column expected results

The intended business answer is listed below. It is the reference for your review, not a promise that the model will choose it. A rank is the observed combined search position before decision models; `7 (outside Top-5)` means it is not sent to JEV/Qwen.

### 1. Similar meanings

Sheet: `Provider_Demographics`. Header row: **5**. Filename: [MEDICAID_TX_RHX8BAC4FA_HybridMeanings_20261025T140000.xlsx](MEDICAID_TX_RHX8BAC4FA_HybridMeanings_20261025T140000.xlsx).

| Column | Expected standardized field | LOB target | Checked search rank |
|---|---|---|---|
| A | PROVIDER_NPI | NPI | 1 |
| B | PROVIDER_MEDICAID_ID | MedicaidProviderID | 1 |
| C | PROVIDER_TAX_ID | TaxID | 1 |
| D | PROVIDER_LOCATION_ID | LocationID | 1 |
| E | PROVIDER_ENTITY_TYPE | ProviderType | 1 |
| F | PROVIDER_FIRST_NAME | FirstName | 1 |
| G | PROVIDER_MIDDLE_NAME | MiddleName | 1 |
| H | PROVIDER_LAST_NAME | LastName | 1 |
| I | PROVIDER_NAME_PREFIX | NamePrefix | 1 |
| J | PROVIDER_NAME_SUFFIX | NameSuffix | 3 |
| K | PROVIDER_CREDENTIALS | Credentials | 1 |
| L | PROVIDER_ORGANIZATION_NAME | OrganizationName | 1 |
| M | PROVIDER_LEGAL_NAME | LegalName | 1 |
| N | PROVIDER_DBA_NAME | DBAName | 1 |
| O | PROVIDER_SEX | Gender | 1 |
| P | PROVIDER_DATE_OF_BIRTH | DateOfBirth | 1 |
| Q | PROVIDER_ENROLLMENT_APPLICATION_DATE | ApplicationDate | 1 |
| R | PROVIDER_MEDICAID_EFFECTIVE_DATE | MedicaidEffectiveDate | 1 |
| S | PROVIDER_MEDICAID_END_DATE | MedicaidEndDate | 1 |
| T | PROVIDER_MEDICAID_ENROLLMENT_STATUS | EnrollmentStatus | 1 |
| U | PROVIDER_ADDRESS_TYPE | AddressType | 1 |
| V | PROVIDER_ADDRESS_LINE_1 | AddressLine1 | 1 |
| W | PROVIDER_ADDRESS_LINE_2 | AddressLine2 | 1 |
| X | PROVIDER_CITY | City | 1 |
| Y | PROVIDER_STATE | State | 1 |
| Z | PROVIDER_ZIP_CODE | ZipCode | 1 |
| AA | PROVIDER_COUNTY_CODE | CountyCode | 1 |
| AB | PROVIDER_PHONE_NUMBER | Phone | 2 |
| AC | PROVIDER_FAX_NUMBER | Fax | 1 |
| AD | PROVIDER_EMAIL_ADDRESS | Email | 1 |
| AE | PROVIDER_TAXONOMY_CODE | TaxonomyCode | 1 |
| AF | ACCEPTING_NEW_PATIENTS_INDICATOR | AcceptingNewPatients | 1 |
| AG | NO_VALID_MAPPING | None | Not scored |
| AH | NO_VALID_MAPPING | None | Not scored |
| AI | NO_VALID_MAPPING | None | Not scored |

### 2. Repeating fields

Sheet: `Practice_Staff_Roster`. Header row: **1**. Filename: [MEDICAID_NJ_RHX8BAC4FB_HybridRepeats_20261025T141000.xlsx](MEDICAID_NJ_RHX8BAC4FB_HybridRepeats_20261025T141000.xlsx).

| Column | Expected standardized field | LOB target | Checked search rank |
|---|---|---|---|
| A | PROVIDER_FIRST_NAME | FirstName | 2 |
| B | PROVIDER_LAST_NAME | LastName | 1 |
| C | PROVIDER_NPI | NPI | 1 |
| D | PROVIDER_LOCATION_ID | LocationID | 2 |
| E | PROVIDER_ORGANIZATION_NAME | OrganizationName | 1 |
| F | PROVIDER_CITY | City | 1 |
| G | PROVIDER_STATE | State | 1 |
| H | PROVIDER_ZIP_CODE | ZipCode | 1 |
| I | PROVIDER_SPECIALTY | Specialty_2 | 1 |
| J | PROVIDER_SPECIALTY | Specialty_1 | 1 |
| K | PROVIDER_SPECIALTY | Specialty_3 | 1 |
| L | PROVIDER_SPECIALTY | Specialty_7 | 1 |
| M | PROVIDER_SPECIALTY | Specialty_12 | 1 |
| N | PROVIDER_LANGUAGE | Provider_language_42 | 1 |
| O | PROVIDER_LANGUAGE | Provider_language_1 | 1 |
| P | PROVIDER_LANGUAGE | Provider_language_7 | 1 |
| Q | PROVIDER_LANGUAGE | Provider_language_2 | 1 |
| R | PROVIDER_LANGUAGE | Provider_language_12 | 1 |
| S | PROVIDER_LANGUAGE | Provider_language_3 | 1 |
| T | PROVIDER_TAXONOMY_CODE | TaxonomyCode | 1 |
| U | PROVIDER_PHONE_NUMBER | Phone | 2 |
| V | PROVIDER_FAX_NUMBER | Fax | 1 |
| W | PROVIDER_EMAIL_ADDRESS | Email | 1 |
| X | ACCEPTING_NEW_PATIENTS_INDICATOR | AcceptingNewPatients | 1 |
| Y | PROVIDER_ADDRESS_LINE_1 | AddressLine1 | 1 |
| Z | NO_VALID_MAPPING | None | Not scored |
| AA | NO_VALID_MAPPING | None | Not scored |

### 3. Messy vendor export

Sheet: `Vendor_Export`. Header row: **7**. Filename: [MEDICAID_CA_RHX8BAC4FC_HybridExceptions_20261025T142000.xlsx](MEDICAID_CA_RHX8BAC4FC_HybridExceptions_20261025T142000.xlsx).

| Column | Expected standardized field | LOB target | Checked search rank |
|---|---|---|---|
| A | PROVIDER_NPI | NPI | 7 (outside Top-5) |
| B | PROVIDER_MEDICAID_ID | MedicaidProviderID | 1 |
| C | PROVIDER_TAX_ID | TaxID | 1 |
| D | PROVIDER_LAST_NAME | LastName | 1 |
| E | PROVIDER_FIRST_NAME | FirstName | 1 |
| F | PROVIDER_DATE_OF_BIRTH | DateOfBirth | 1 |
| G | PROVIDER_MEDICAID_EFFECTIVE_DATE | MedicaidEffectiveDate | 1 |
| H | PROVIDER_MEDICAID_END_DATE | MedicaidEndDate | 1 |
| I | PROVIDER_ENROLLMENT_APPLICATION_DATE | ApplicationDate | 1 |
| J | PROVIDER_ADDRESS_LINE_1 | AddressLine1 | 1 |
| K | PROVIDER_CITY | City | 1 |
| L | PROVIDER_ZIP_CODE | ZipCode | 1 |
| M | PROVIDER_STATE | State | 1 |
| N | PROVIDER_FAX_NUMBER | Fax | 1 |
| O | Review duplicate phone | Phone if retained | Not scored |
| P | Review duplicate phone | Phone if retained | Not scored |
| Q | PROVIDER_SPECIALTY | Specialty_1 | 1 |
| R | PROVIDER_LANGUAGE | Provider_language_42 | 1 |
| S | PROVIDER_TAXONOMY_CODE | TaxonomyCode | 2 |
| T | PROVIDER_CREDENTIALS | Credentials | 1 |
| U | Review: meaning is unclear | Decide after review | Not scored |
| V | Review: meaning is unclear | Decide after review | Not scored |
| W | Review: meaning is unclear | Decide after review | Not scored |
| X | NO_VALID_MAPPING | None | Not scored |
| Y | NO_VALID_MAPPING | None | Not scored |
| Z | NO_VALID_MAPPING | None | Not scored |
| AA | NO_VALID_MAPPING | None | Not scored |

## What a useful test result looks like

- **File 1:** identifiers and dates stay distinct. Delivery checksum, parking and processing-colour fields are not forced into provider fields.
- **File 2:** the same vector meaning repeats with different numbered targets. Specialty slots must be 1, 2, 3, 7 and 12; language slots must be 1, 2, 3, 7, 12 and 42. Source order must not change the slot.
- **File 3:** uncertain/duplicate/blank columns stay visible for review. Correct the typo using the full dropdown when NPI is missing from Top-5. Complete the review before approval.
- **For every file:** hybrid rank, cosine score and model advice are separate. A star is advice; it is not approval.

Checked 25 October 2026 against the current V2 catalogue, index `981d3f78-8378-49d0-9601-87a3a5b15d25`. No production code or database content was changed while creating this pack.

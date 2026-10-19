# Test Tier 1 and Tier 2 in the same file

Expected final result: **two Tier 1 columns and two Tier 2 columns**. Every row should still be a draft until you approve it.

These are fictional sample records. The `MixA7Q9` header prefix keeps this exercise separate from ordinary approved headers. Keep the filenames, prefix and column order exactly as provided.

## Files and upload order

| Step | File | Purpose |
|---|---|---|
| 1 | [First setup file](MEDICAID_TX_RMIXA7Q901_MixClinicA7Q9_20261018T090000.csv) | Approve NPI and First Name for roster RMIXA7Q901 / MixClinicA7Q9. |
| 2 | [Second setup file](MEDICAID_TX_RMIXA7Q902_OtherClinicA7Q9_20261018T100000.csv) | Approve four columns for a different roster and provider. |
| 3 | [Final mixed-tier file](MEDICAID_TX_RMIXA7Q901_MixClinicA7Q9_20261018T110000.csv) | Use the first roster's context with the second file's column names in a different order. |

Upload the CSVs directly. Opening and saving them in Excel can remove leading zeroes from identifiers. Each file has one header row followed by two sample data rows.

## Use the separate test app to keep the working database clean

In PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\Mapper\scripts\start-cr001-tests.ps1"
```

Then open **http://127.0.0.1:5181**. This existing test launcher uses `agent_parser_cr001_test`, separate upload storage and synthetic AI responses. It does not use your paid JEV account. If those ports are occupied, the launcher refuses to reuse them.

Your usual app at port 5173 uses the working database. Uploading and approving these samples there would deliberately add sample files and approved memory to that database.

I created and checked the files without uploading them or writing to either database.

## Step 1: approve the first setup file

1. Open **Header Detection History** in the test app.
2. Select **Medicaid Provider Demographics V1** as the output definition.
3. Upload the first setup file.
4. Open its header editor. Select **row 1**, extract the headers, then click **Save Header**.
5. Open **Mapping Workspace** and start mapping for that sheet.
6. Check or correct the two dropdown choices below. The output target should fill automatically.
7. Click **Save Draft** if you changed anything, then **Approve File Mapping** and confirm the whole-sheet review.

| Incoming header | Standardized column | Output target |
|---|---|---|
| MixA7Q9 NPI | PROVIDER_NPI | NPI |
| MixA7Q9 First Name | PROVIDER_FIRST_NAME | FirstName |

**What this creates:** two approved memory entries for the first roster context. Save Draft alone is insufficient. The initial setup's tier/model source is not what this exercise measures.

## Step 2: approve the second setup file

Repeat the same header and mapping steps for the second setup file. Use the **same output definition**.

Its filename deliberately changes both roster ID and provider:

```text
First setup:  MEDICAID / TX / RMIXA7Q901 / MixClinicA7Q9
Second setup: MEDICAID / TX / RMIXA7Q902 / OtherClinicA7Q9
```

Review and approve all four mappings:

| Incoming header | Standardized column | Output target |
|---|---|---|
| MixA7Q9 NPI | PROVIDER_NPI | NPI |
| MixA7Q9 First Name | PROVIDER_FIRST_NAME | FirstName |
| MixA7Q9 Last Name | PROVIDER_LAST_NAME | LastName |
| MixA7Q9 Tax ID | PROVIDER_TAX_ID | TaxID |

**What this creates:** an approved four-column layout in another roster context. Keep the choices consistent with Step 1. Conflicting approvals would make this a conflict test instead.

## Step 3: upload the final file and inspect the result

1. Upload the final mixed-tier file using the **same output definition**.
2. Extract **row 1** and click **Save Header**.
3. Start mapping from **Mapping Workspace**.
4. Inspect **Tier Used** and **Reasoning** for every column. Do not manually change the choices before inspecting the result.
5. Leave this file unapproved while checking the expected result.

| Column | Incoming header | Standardized column | Output target | Expected tier | Why |
|---|---|---|---|---|---|
| A | MixA7Q9 Last Name | PROVIDER_LAST_NAME | LastName | **Tier 2** | Step 1 has no Last Name. Step 2 approved it in another context with a sufficiently similar layout. |
| B | MixA7Q9 NPI | PROVIDER_NPI | NPI | **Tier 1** | Step 1 approved this exact normalized header in the same roster context. |
| C | MixA7Q9 Tax ID | PROVIDER_TAX_ID | TaxID | **Tier 2** | Step 1 has no Tax ID. Step 2 approved it in another context with a sufficiently similar layout. |
| D | MixA7Q9 First Name | PROVIDER_FIRST_NAME | FirstName | **Tier 1** | Step 1 approved this exact normalized header in the same roster context. |

All four should have **Draft** status. Expected metrics for this final run:

```text
Processed: 4/4
Resolved: 4
Unresolved: 0
Tier 1: 2
Tier 2: 2
JEV attempted: 0
Local model attempted: 0
```

Expected Reasoning text:

- Tier 1: `Previously approved within the same roster context.`
- Tier 2: `Previously approved in sufficiently similar roster structures.`

## Why the two tiers appear together

```mermaid
flowchart TD
  SeedA["Step 1 approved<br/>same roster context<br/>NPI + First Name"] --> T1["Final NPI + First Name<br/>Tier 1"]
  SeedB["Step 2 approved<br/>different roster context<br/>all four headers"] --> T2["Final Last Name + Tax ID<br/>Tier 2"]
  T1 --> Final["Final file<br/>2 Tier 1 + 2 Tier 2"]
  T2 --> Final
```

**Tier 0 misses:** Step 1 has only two columns. Step 2 has four, but their order differs from the final file. No setup file has the final file's exact ordered layout.

**Tier 1 wins for NPI and First Name:** their exact normalized headers were approved in Step 1 with the same LOB, state, roster ID and provider. Tier 1 does not require a minimum layout overlap.

**Tier 2 wins for Last Name and Tax ID:** they are absent from Step 1. Step 2 contains both and shares all four header names with the final file. Order is ignored for Tier 2 overlap:

```text
Shared headers = 4
All distinct headers across the two files = 4
Overlap = 4 / 4 = 100%
Configured minimum checked during creation = 85%
```

The model scores and cell values do not decide this overlap. It compares normalized header names and their occurrence counts. A high overlap still needs approved evidence for that particular header.

## If your result differs

| What you see | Check |
|---|---|
| AI/manual instead of memory | Were both setup mappings actually approved, with the correct choices and the same output definition? |
| All four use Tier 1 | Was Step 2 renamed to the first roster/provider context? Keep the supplied filenames. |
| Tier 0 appears | Was this exact final layout already approved in another upload? |
| A memory conflict | Were the same test headers approved with different canonical/output choices? |
| Different rows/headers | Did you select row 1 and keep the CSV columns unchanged? |

After approving the final file, a later upload of the same ordered layout can legitimately use **Tier 0**. To repeat the original experiment independently, replace `MixA7Q9` with a fresh unique prefix in the headers of all three files and use fresh setup/final roster contexts, preserving which contexts match.

## Verification performed

The CSV values were checked after writing and re-importing them, including leading zeroes. The generated layouts and approved-memory examples were passed to the application's actual filename parser, fingerprint builder and memory resolver entirely in memory. Result: **two Tier 1, two Tier 2, zero conflicts, zero unresolved**. No SQL writes or AI calls were used for that verification. This was a resolver check, not a claim that these files were already exercised through your UI.

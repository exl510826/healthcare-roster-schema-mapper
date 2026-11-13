# A complete example: from upload to approved report

[Guide index](README.md) · [Main guide](../AGENT-MAPPER-EXPLAINED.md)

Updated 20 October 2026. Follow one fictional file and watch which records appear. Model suggestions and scores in explanations are illustrative; the app does not receive an answer key with a normal upload.

For the repeating-field version of this journey, select **Medicaid Provider Demographics V2 — repeating fields**, then use the [mixed scalar/vector CSV](../examples/vector-fields/MEDICAID_TX_RMIXVEC01_ExampleClinic_20261020T100000.csv). Its header is row 1. First Name maps to scalar FirstName; Primary/Secondary/Addl Specialty share PROVIDER_SPECIALTY and use Specialty_1/2/3; Language_42 keeps Provider_language_42. Review the expected results in [the vector guide](08-scalar-vector-fields.md). The [data model](../DATA-MODEL.md#follow-language-42-through-the-tables) follows that column through its actual table links.

## Candidate search update — 25 October 2026

For a new label such as “National Provider Identifier for the clinician”, memory is still tried first. A true miss runs header-only cosine + BM25 (best 10 each), then RRF chooses final Top-5. Review the model advice before approval. Familiar files may reuse reviewed memory and bypass search entirely.

[Examples, window 10 and table flow](09-hybrid-candidate-search.md).

## Follow one workbook

Assume a new fictional workbook with two sheets:

```text
MEDICAID_TX_R1001_ExampleCare_20261018T090000.xlsx
  Instructions
  Provider_Demographics
```

Provider_Demographics has a title in row 1 and these headers in row 4:

| Position | Source label | Intended meaning | Output |
|---|---|---|---|
| A | Rendering NPI | PROVIDER_NPI | NPI |
| B | Given Name | PROVIDER_FIRST_NAME | FirstName |
| C | Practice Zip | PROVIDER_ZIP_CODE | ZipCode |
| D | Vendor Note | NO_VALID_MAPPING | None |

This answer table is supplied for teaching. An arbitrary new file does not arrive with correct labels already known to the app.

## What changes after each action?

| You do | What the UI shows | What SQL now contains |
|---|---|---|
| Header History: choose V1 | The selected output definition. | No new file yet; this choice is in the browser. |
| Upload | Two sheet cards. | One file row and two sheet rows; local storage keeps the workbook. |
| Reject Instructions, with a reason | That sheet is Rejected; sibling is still usable. | Its workflow rejection plus audit. |
| Provider_Demographics: preview row 4 | Suggested/selected row and source preview. | No new header extraction merely from preview. |
| Extract Headers | Four headers, with details in the internal scroll box. | H1: four header rows, fingerprint and updated parse/extraction state. |
| Save Header | Headers Saved; mapping unlocked for this sheet. | Confirmation C1, workflow pointer to H1 and audit. |
| Workspace: Start Mapping | Processing progress, then mapping draft. | Run M1, progress/results in `rows_json`, possible pending model discoveries. |
| Review/correct dropdowns | Unsaved changes. | Prior saved draft unchanged until Save Draft. |
| Save Draft | Draft saved; no approval recorded. | Run JSON updated, edit version increased and draft-save audit. |
| Approve File Mapping | Entire sheet approved. | Four reviewed decisions, eligible memory, fixed M1 snapshot and audit in one transaction. |
| Download Mapping JSON | Approved mapping report. | Export audit added; approved answers unchanged. |
| Edit Mapping | M2 draft based on M1. | New run row; M1 remains fixed. No model rerun merely from copying the approval into an editable draft. |

If the original file already has active confirmed headers or memory, earlier steps can reuse that information. Do not use an assumed empty database as a description of your current live data.

Creating an M2 draft does not itself invalidate M1's reviewed memory. The approved decision/memory view changes when a later successful approval changes the official outcomes, or when another relevant maintenance/configuration rule makes evidence unusable.

## How Workspace reflects the example

```text
After upload:
  Headers Pending → Mapping Locked → Metrics Pending

After Save Header:
  Headers Saved → Ready for Mapping → Metrics Pending

After classification:
  Headers Saved → Mapping Ready for Review → Draft Metrics Ready

After approval:
  Headers Saved → Mapping Approved → Approved Metrics / Exports
```

Summary counts describe the records on the loaded page, not an all-time company total. Discovery pages use paging by uploaded files; one workbook can produce several sheet cards.

## Walk through the clicks slowly

### Step 1: choose the business output

Open Header Detection History and choose Medicaid Provider Demographics V1.

```text
Browser selection = V1
New SQL file rows = 0
```

The output choice names the expected vocabulary. It is not a preview of a completed transformed dataset.

### Step 2: upload and separate the sheets

Upload the workbook. You see one card per sheet, while local storage has one original workbook.

```text
source_files F1
  source_sheets S1: Instructions
  source_sheets S2: Provider_Demographics
```

Reject Instructions with a reason if it is unsuitable. That creates its own workflow state/audit. S2 can still proceed.

### Step 3: choose row 4, extract and Save Header

Open S2's Header Detection. Inspect row 4; click Select row 4 or enter 4 in the row control. The API receives row index 3.

```text
Extract Headers:
  A / HA1 = Rendering NPI
  B / HB1 = Given Name
  C / HC1 = Practice Zip
  D / HD1 = Vendor Note
  H1 = current extraction

Save Header:
  C1 = fixed H1 confirmation
  sheet_workflows.confirmed_revision = 1
```

The header confirmation says “these are the correct incoming labels.” It does not approve any canonical mapping. No Manual Mapping button is needed in this phase. Open Workspace or Mapping History to continue.

### Step 4: start the mapping job

Workspace should show Headers Saved and Ready for Mapping. Click Start Mapping.

```text
New run R1, mapping revision M1
  rows_json contains one item for HA1, HB1, HC1, HD1
  status moves queued → running → draft
```

The app checks memory first. If your database already has reviewed layouts/aliases, some or all rows can resolve there. For teaching, assume C resolves through reviewed memory and the other three have usable candidate lists.

```text
C: memory → draft PROVIDER_ZIP_CODE → ZipCode
A, B, D: one JEV batch of 3 headers
A/B: clear JEV choices → draft results
D: unresolved → one Qwen batch of 1 header
D: no_valid_mapping → negative draft
```

This is one possible response path, not a promised outcome for these phrases. Real active memory, model outputs and configuration determine the route.

### Step 5: inspect the grid

| Row | Review question | Intended answer |
|---|---|---|
| A | Is it the national provider ID, not Medicaid enrollment ID? | PROVIDER_NPI → NPI |
| B | Is it the individual given name? | PROVIDER_FIRST_NAME → FirstName |
| C | Is leading-zero postal text preserved? | PROVIDER_ZIP_CODE → ZipCode |
| D | Does it belong in the supported output? | NO_VALID_MAPPING |

A star marks model advice; Tier Used identifies the proposal source. Neither tells you the sheet is approved. Use Details for source/evidence and rule messages.

The canonical/target cells are dropdowns. If a model chooses the wrong field, select the correct one. That makes the final source Manual while retaining earlier advice as evidence.

### Step 6: Save Draft

Suppose A was wrong and you correct it to PROVIDER_NPI.

```text
Before saving:
  Browser A = corrected choice, unsaved
  SQL run A = earlier saved choice

After Save Draft:
  SQL run A = corrected choice
  edit_version increases
  mapping_draft_saved audit recorded
  no reviewed approval has been created merely by this save
```

If you inspect only mapping_decisions here, you can miss the saved draft. Read sheet_mapping_runs.rows_json. The run holds this unfinished work.

### Step 7: approve the entire sheet

Review all four rows, save any local changes, resolve blockers/supported warnings, supply Reviewer, then click Approve File Mapping and confirm.

```text
One transaction:
  reviewed decisions for HA1/HB1/HC1/HD1
  eligible positive/negative memory
  fixed approved_snapshot_json for M1
  reviewer/time and audit
```

D's reviewed negative answer has null canonical and output target. It is not a fake canonical named NO_VALID_MAPPING and it does not delete column D from the workbook.

A filter showing only A does not limit approval to A. The action approves every current header in the sheet.

### Step 8: reopen and export

Open Mapping History, find M1, expand Metrics and download Mapping Excel or Mapping JSON.

```text
Export records:
Rendering NPI → PROVIDER_NPI → NPI
Given Name → PROVIDER_FIRST_NAME → FirstName
Practice Zip → PROVIDER_ZIP_CODE → ZipCode
Vendor Note → NO_VALID_MAPPING
```

The report comes from M1's fixed snapshot. Downloading adds export audit. It does not rewrite M1 or export a newly transformed set of provider rows.

## What if the same delivery returns?

### Same contents and filename

If the output and sheet identity also match a usable confirmation, the upload reuses the confirmed header interpretation. The card says Headers Saved/reused. The new file/sheet/header records have new IDs.

It does not copy mapping approval. The mapping job checks approved memory. If every column reuses an exact Tier 0 decision, the sheet is approved directly. Otherwise the normal review rules apply.

### New timestamp, name or provider values

This is not the same file-cache identity. Review/confirm the new extraction. If its ordered header layout matches reviewed history, Tier 0 can help with meanings later. Header cache and mapping memory are separate.

### Saved interpretations disagree

Two usable confirmations of the identical file disagree about the header row. The backend requires fresh review instead of silently choosing a winner.

## Common branches

| Situation | What to do / expect |
|---|---|
| Wrong header row | Re-extract H2 and Save Header again; old H1 history remains. |
| JEV/Qwen unavailable | Choose active canonical/output pairs or NO_VALID_MAPPING manually, Save Draft and review. |
| Repeated Address labels | Inspect positions/samples; exact Tier 0 layout may distinguish them, broader guessing is blocked. |
| Duplicate canonical warning | Determine whether both source columns really should share one meaning; use only a supported override with a reason. |
| Hard type/target block | Correct the source choice or proposed mapping; high model confidence cannot override it. |
| Another browser saved first | Older edit version is rejected; reload saved state and review before reapplying changes. |
| Catalogue changed during work | Current run/evidence can become stale; an explicit rerun may be needed before approval. Rebuild the semantic index for the current catalogue. |
| New model discovery appears in Settings before approval | It is pending staging, not automatically trusted registry knowledge. |

## Correct an approved answer

```mermaid
flowchart LR
  M1["M1 approved<br/>report fixed"] --> Edit["Edit Mapping"]
  Edit --> M2["M2 draft<br/>make correction and Save Draft"]
  M2 --> Approve["Approve M2"]
  M1 --> Old["Old M1 remains readable/exportable"]
```

Creating the M2 draft does not alone invalidate M1's reviewed memory. A successful later approval updates the official decisions/memory where the reviewed outcome changes. M1's historical snapshot stays fixed.

Re-run Mapping is different from Edit Mapping: it creates a fresh classification run and may call providers again. A normal refresh reuses completed results.

## Separately review future knowledge

A pending discovery such as national prov identifier → PROVIDER_NPI can appear in Settings. Inspect its output schema and scope before approval.

```text
Approve source sheet = accept these four outcomes for this delivery.
Approve Tier 3 entry = permit this meaning to help future matching in its scope.
```

Neither approval automatically implies the other. The current manual staging form lacks output-schema selection; NULL-scoped manual knowledge will not match V1, while AI-staged V1 entries carry schema context.

## End state: what lives where?

| Location | Example result |
|---|---|
| Local file storage | Original workbook. |
| source_files/source_sheets | Upload, worksheet and context identities. |
| source_headers/structure_fingerprints | H1 column facts and layout identity. |
| sheet_workflows/header_confirmations | Current confirmed gate and fixed C1 copy. |
| sheet_mapping_runs | M1 draft history/result and fixed approval; M2 if you created an edit. |
| mapping_decisions | Official per-header reviewed outcomes. |
| approved_mapping_memory | Usable reviewed positive/negative evidence. |
| audit_events | Confirmation, draft, approval, correction, export and knowledge-review events. |
| Tier 3 staging/registry | Discovered facts and only separately approved reusable entries. |
| Export download | A mapping report for the selected approved revision. |

To trace these with actual read-only queries, use the main guide's [SQL walkthrough](../AGENT-MAPPER-EXPLAINED.md#9-a-complete-example-and-sql).

[Back to guide index](README.md)

## Inspect the AI evidence before approving

Example: JEV matches A/B, but C is uncertain. Qwen times out on C. Wait for the run to finish, then open **JEV prompts & responses**: find A/B/C and the exact bounded questions. Open **QWEN prompts & responses**: find C's prompt and timeout marker. Download `.txt` or `.md` from the popup if needed. Choose C manually or explicitly retry it; approval stays blocked while C has no reviewed outcome. A different queued file keeps progressing.

An approved-memory match has no fresh prompt. An older run may predate capture. Both cases are labelled rather than presenting a made-up historical request.

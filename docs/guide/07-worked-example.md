# 7. Complete worked example — follow one roster through the app

[Guide index](README.md) · [UI reference](02-ui-working.md) · [Backend reference](03-backend-working.md)

This chapter follows a fictional operator through a synthetic file. It shows the browser state, saved state and reason for each action.

**Example assumption:** V1 definitions and curated aliases are available. Which memory tier wins depends on your existing approved data. The walkthrough does not claim these exact clicks/IDs were executed while writing it.


## Find a topic

- [7.1 The file we receive](#71-the-file-we-receive)
- [7.2 Select the output definition before uploading](#72-select-the-output-definition-before-uploading)
- [7.3 Upload the workbook](#73-upload-the-workbook)
- [7.4 Choose Providers and row 4](#74-choose-providers-and-row-4)
- [7.5 Extract Headers](#75-extract-headers)
- [7.6 Open Manual mapping](#76-open-manual-mapping)
- [7.7 Ask memory before choosing manually](#77-ask-memory-before-choosing-manually)
- [7.8 Apply the four positive suggestions](#78-apply-the-four-positive-suggestions)
- [7.9 Save the drafts first](#79-save-the-drafts-first)
- [7.10 Review the first row and approve it](#710-review-the-first-row-and-approve-it)
- [7.11 Decide that Vendor_Comments does not belong](#711-decide-that-vendor_comments-does-not-belong)
- [7.12 Inspect History](#712-inspect-history)
- [7.13 Export and inspect the result](#713-export-and-inspect-the-result)
- [7.14 What this export has not done](#714-what-this-export-has-not-done)
- [7.15 Branch: there is no memory match, so use candidates](#715-branch-there-is-no-memory-match-so-use-candidates)
- [7.16 Branch: ask AI about those candidates](#716-branch-ask-ai-about-those-candidates)
- [7.17 Branch: separately review the discovered knowledge](#717-branch-separately-review-the-discovered-knowledge)
- [7.18 Branch: manually select an invalid target](#718-branch-manually-select-an-invalid-target)
- [7.19 Branch: duplicate canonical versus duplicate raw header](#719-branch-duplicate-canonical-versus-duplicate-raw-header)
- [7.20 Branch: a hard type conflict](#720-branch-a-hard-type-conflict)
- [7.21 Branch: edit an already reviewed mapping](#721-branch-edit-an-already-reviewed-mapping)
- [7.22 Branch: another browser saved first](#722-branch-another-browser-saved-first)
- [7.23 Branch: a Save click partly succeeded](#723-branch-a-save-click-partly-succeeded)
- [7.24 Branch: choose a different header row later](#724-branch-choose-a-different-header-row-later)
- [7.25 Branch: change the catalogue](#725-branch-change-the-catalogue)
- [7.26 Branch: future files use the reviewed work](#726-branch-future-files-use-the-reviewed-work)
- [7.27 End state: what exists where?](#727-end-state-what-exists-where)

## 7.1 The file we receive

Filename:

```text
MEDICAID_TX_R1001_Aetna_20261020T090000.xlsx
```

Two sheets:

```text
Instructions
Providers
```

Providers sheet:

| Excel row | A | B | C | D | E |
|---:|---|---|---|---|---|
| 1 | Monthly provider submission | | | | |
| 2 | Synthetic demonstration data | | | | |
| 3 | | | | | |
| 4 | NPI 1 | Prov FName | Practice Zip | Medicaid Eff Date | Vendor_Comments |
| 5 | 0000001000 | Example | 00501 | 2025-01-02 | Test submission |
| 6 | 0000001001 | Sample | 00502 | 2025-02-03 | Internal note |

NPI/ZIP values are stored as text. These are fabricated example values, not real provider identifiers/people.

Our intended meanings:

| Raw header | Canonical | Final target |
|---|---|---|
| NPI 1 | PROVIDER_NPI | NPI |
| Prov FName | PROVIDER_FIRST_NAME | FirstName |
| Practice Zip | PROVIDER_ZIP_CODE | ZipCode |
| Medicaid Eff Date | PROVIDER_MEDICAID_EFFECTIVE_DATE | MedicaidEffectiveDate |
| Vendor_Comments | NO_VALID_MAPPING | None |

This answer table is supplied here for teaching. The app does not get it automatically with an arbitrary upload.

## 7.2 Select the output definition before uploading

**You do:** open Mapping Workspace and select Medicaid Provider Demographics V1.

**The app does:** keeps the choice for the next upload.

```text
Browser choice: V1
Database: no new file yet
```

**Why:** the same internal field could have different external output names in a future schema. We must know which output configuration this file uses.

## 7.3 Upload the workbook

**You do:** Choose file and select the workbook.

**The app does:** checks size/content, stores it under a generated token, inserts source file/sheet metadata and parses filename context.

```text
Original name: MEDICAID_TX_R1001_Aetna_20261020T090000.xlsx
Context:       MEDICAID / TX / R1001 / Aetna
Schema:        MEDICAID_PROVIDER_DEMOGRAPHICS_V1
Status:        uploaded
Sheets:        Instructions, Providers
```

**Saved data now:** source_files + source_sheets and the local workbook. No canonical mappings exist merely because the upload succeeded.

**If upload fails:** correct the unsupported/invalid/oversized file and choose it again. Do not assume the old file changed because a new upload failed.

## 7.4 Choose Providers and row 4

**You do:** select Providers. Inspect the preview. Set Header row to 4 or use the suggestion only after checking it.

```text
Row 1 is a title, not five meaningful headers.
Row 4 contains the actual column names.
```

Click **Preview selected row** if needed. Expanding Detection scores explains the structural suggestion; it is not an AI explanation of NPI.

**Saved data now:** still no extracted header change. Sheet/row choice in the browser waits for extraction.

## 7.5 Extract Headers

**You do:** click Extract Headers.

**The app does:** sends `header_row: 3` because API indexes start at zero, reads bounded source context and writes the new extraction/fingerprint.

Example extracted result:

| Position | Raw | Normalized | Inferred type | Limited sample |
|---|---|---|---|---|
| A / 0 | NPI 1 | npi 1 | string | 0000001000 |
| B / 1 | Prov FName | prov fname | string | Example |
| C / 2 | Practice Zip | practice zip | string | 00501 |
| D / 3 | Medicaid Eff Date | medicaid eff date | date | 2025-01-02 |
| E / 4 | Vendor_Comments | vendor comments | string | Test submission |

Neighbor example:

```text
Column C:
  left = Prov FName
  right = Medicaid Eff Date
```

**Saved data now:** five source_headers plus the structure_fingerprint and sheet extraction state. Still no saved mapping decisions.

## 7.6 Open Manual mapping

**You do:** click Manual mapping.

**The app does:** loads current headers, any saved decisions and V1 lookup choices.

```text
Raw              Canonical  Target  Status
NPI 1            empty      empty   Unmapped
Prov FName       empty      empty   Unmapped
Practice Zip     empty      empty   Unmapped
Medicaid Eff Date empty      empty   Unmapped
Vendor_Comments  empty      empty   Unmapped
```

Unmapped is the browser representation of no saved choice. It is not a fake saved canonical.

## 7.7 Ask memory before choosing manually

**You do:** click Resolve memory.

Illustrative result, assuming no narrower reviewed structure/context answers but applicable curated aliases:

```text
A: T0 miss → T1 miss → T2 miss → T3 matched PROVIDER_NPI
B: T0 miss → T1 miss → T2 miss → T3 matched PROVIDER_FIRST_NAME
C: T0 miss → T1 miss → T2 miss → T3 matched PROVIDER_ZIP_CODE
D: T0 miss → T1 miss → T2 miss → T3 matched PROVIDER_MEDICAID_EFFECTIVE_DATE
E: no applicable reviewed answer
```

**Important:** the app displays suggestions, but the mapping dropdowns have not been saved or approved.

If you already have exact/same-context approved memory, Tier 0/1 may win instead. That is expected, not a contradiction of this example.

## 7.8 Apply the four positive suggestions

**You do:** click Apply Memory Suggestions.

```text
Raw           Canonical                         Target     Status
NPI 1         PROVIDER_NPI                      NPI        Draft
Prov FName    PROVIDER_FIRST_NAME               FirstName  Draft
Practice Zip  PROVIDER_ZIP_CODE                 ZipCode    Draft
Medicaid...   PROVIDER_MEDICAID_EFFECTIVE_DATE   Medicaid...Draft
Vendor...     empty                             empty      Unmapped
```

**Browser:** four local drafts, with memory acceptance intent.

**SQL:** still no new mapping decisions for this example. Applying suggestions is not Save.

If you instead choose a canonical manually, its default target also fills. The final tier is Manual rather than falsely claiming memory accepted unchanged.

## 7.9 Save the drafts first

**You do:** click Save mappings with A–D as drafts and E still untouched.

**Backend does:** reruns/verifies memory evidence, checks IDs/schema/targets/current source and writes the four drafts in the request transaction.

```text
mapping_decisions:
 A–D: Draft / revision 1 / appropriate tier provenance

audit_events:
 mapping creation events, grouped by request operation

approved_mapping_memory:
 no new entries for these drafts
```

**Why no approved memory?** The answers are saved for work continuity, but you have not yet reviewed them as final decisions.

Refresh now: the saved drafts should return. Unsaved-only edits would not survive.

## 7.10 Review the first row and approve it

**You do:** open Details A.

Check:

```text
Raw meaning: NPI 1
Canonical:   PROVIDER_NPI
Target:      NPI
Type/sample: identifier-like text preserved
Policy:      no hard block; may say Needs Review without calibration
```

Click **Approve A**, then **Save mappings**.

```text
After Approve, before Save:
  BROWSER A = Approved / unsaved
  SQL A     = Draft / revision 1

After successful Save:
  SQL A = Approved / revision 2 / review timestamp
  Audit = Draft → Approved
  Approved memory = active entry tied to decision revision 2
```

Repeat individual review for B–D. Needs Review does not mean the complete mapping cannot be approved individually; it means the normal policy has not authorized bulk confidence-based acceptance.

## 7.11 Decide that Vendor_Comments does not belong

**You do:** choose NO_VALID_MAPPING for E and click Save.

```text
E:
  standardized_col_id = NULL
  lob_target_id = NULL
  status = no_mapping
  reviewed_at = backend timestamp
```

There is no separate target to select. Manual No Mapping plus explicit Save is the review decision.

**Saved effects:** mapping negative decision + audit + eligible negative approved memory. The app has not deleted column E from the original workbook.

If E came from an applied memory/AI negative suggestion instead, it starts as an unconfirmed draft. You explicitly approve/confirm that negative proposal before treating it as final.

## 7.12 Inspect History

**You do:** open Mapping History; filter by filename; View timeline for A.

```text
Current decision:
  PROVIDER_NPI → NPI / Approved / revision 2

Timeline:
  revision 1: mapping created as Draft
  revision 2: mapping approved
```

The details also show catalogue version and source extraction. The timeline describes changes; the main row describes the current decision.

**Open current roster in workspace** returns to the current extraction. It does not restore an old event snapshot.

## 7.13 Export and inspect the result

**You do:** return to the sheet's mapping table and click Export JSON or Export CSV.

Selected fields from an illustrative JSON mapping row:

```json
{
  "raw_col": "NPI 1",
  "normalized_header": "npi 1",
  "standardized_col_id": "medicaid.v1.provider_npi",
  "standardized_col_name": "PROVIDER_NPI",
  "lob_target_id": "medicaid.v1.NPI",
  "lob_target_name": "NPI",
  "source_lob": "MEDICAID",
  "output_schema_id": "MEDICAID_PROVIDER_DEMOGRAPHICS_V1",
  "status": "approved",
  "confidence": null
}
```

Actual export also includes source IDs/position/tier/reasoning and, for V1, schema/output aliases/catalogue/provenance fields.

E exports canonical name `NO_VALID_MAPPING`, NULL canonical/target IDs and No Mapping status.

Filtering the table to NPI does not restrict this export: it includes all saved current-extraction decision rows. Unsaved edits are excluded.

## 7.14 What this export has not done

It has recorded header decisions. It has not generated a new provider dataset like:

```text
NPI,FirstName,ZipCode,MedicaidEffectiveDate
0000001000,Example,00501,2025-01-02
0000001001,Sample,00502,2025-02-03
```

That would require source-row reading under the saved mapping, value transformation, output assembly/validation and a final file writer. The normal app does not yet connect that full flow.

## 7.15 Branch: there is no memory match, so use candidates

Now imagine another file has `National Prov Identifier` and no applicable memory answer.

**You do:** Retrieve semantic candidates.

```text
Illustrative candidate list:
  #1 another identifier field
  #2 PROVIDER_NPI
  #3 ...
```

You can click PROVIDER_NPI yourself:

```text
Canonical = PROVIDER_NPI
Target = NPI
Status = Draft / unsaved
On Save: tier = manual; semantic index/rank/score kept as evidence
```

This manual candidate choice needs no JEV/Qwen decision call.

## 7.16 Branch: ask AI about those candidates

**You do:** Get AI recommendation on the unresolved row.

Two illustrative paths:

```text
Hosted mode enabled:
  JEV clear probability/margin → JEV advice
  JEV uncertain/fails → local Qwen advice

Local-only mode:
  JEV disabled → local Qwen advice
```

Suppose Qwen recommends PROVIDER_NPI:

```text
UI: star on PROVIDER_NPI + short summary
SQL mapping_decisions: still no saved choice from this advice
SQL staging: pending discovery may already be written
```

Click **Accept Qwen recommendation** → local draft canonical/default target. Review and Save. Unchanged accepted advice saves `tier_used=slm`, with signed/current evidence verified by the server.

If you choose a different canonical, the final source becomes Manual; the original advice remains historical evidence where supplied. If Qwen says Needs Review or fails, choose manually from candidates/full selector.

## 7.17 Branch: separately review the discovered knowledge

**You do:** Settings → Tier 3 staging → inspect the new pending entry.

```text
Header: national prov identifier
Proposed canonical: PROVIDER_NPI
Target: NPI
Scope/schema: from the source context
Discovery: Qwen
Review: pending
```

Approve entry only if that meaning is appropriate for its future reuse scope. Promotion writes a reviewed registry row plus audit atomically. Reject keeps the rejected staging record and creates no active registry answer.

This approval is separate from approving the original mapping. Neither implies the other automatically.

## 7.18 Branch: manually select an invalid target

**You do:** choose PROVIDER_NPI, then choose DateOfBirth as its target.

```text
Browser can display your local selection
Backend says: target is not allowed for this canonical
```

The early validator can reject the policy/save request with 422 instead of returning a structured Blocked outcome. Either way, it does not persist that invalid pair as an approved mapping. A visible dropdown option is not permission for every pairing.

Correct the target to NPI or reselect the canonical to derive its default.

## 7.19 Branch: duplicate canonical versus duplicate raw header

These are different cases.

### Different raw headers choose the same canonical

```text
NPI          → PROVIDER_NPI
Provider NPI → PROVIDER_NPI
```

Policy flags duplicate canonical as review. A legitimate supported soft-rule override can include a reason; it does not supply missing calibration or turn a hard block into a pass.

### Identical raw labels at two positions

```text
Address [A] → perhaps AddressLine1
Address [B] → perhaps AddressLine2
```

The two rows have separate IDs. Tier 0 may reuse exact reviewed positions; broader memory tiers do not guess their distinct meanings. You may need to inspect samples and choose manually.

## 7.20 Branch: a hard type conflict

Suppose a source column's values infer boolean (`true/false`), but it is proposed as a date canonical.

```text
source type boolean → canonical type date
Configured matrix says block
             ↓
Cannot approve until corrected
```

A raw model confidence of .99 cannot bypass it. Inspect whether the header row, source column or proposed canonical was wrong.

## 7.21 Branch: edit an already reviewed mapping

Suppose a human previously approved the wrong canonical and now corrects it.

```text
Old SQL: Approved / canonical X / revision 2
Choose correct canonical Y
 → browser shows a new Draft choice
Save
 → SQL Draft / canonical Y / revision 3
 → reviewed timestamp cleared
 → old active memory invalidated
Review + Approve + Save
 → SQL Approved / Y / revision 4
 → new reviewed memory created
```

Trying to carry the old approval into the changed choice does not silently preserve it. The backend enforces reopening too.

## 7.22 Branch: another browser saved first

```text
Browser A: loaded mapping revision 2
Browser B: saved a change → SQL revision 3
Browser A: tries to save expected revision 2
                      ↓
409 conflict
```

A's unsaved work remains visible for review. **Reload saved mappings** asks before replacing those browser edits. Reapply any still-valid correction against the new saved revision; do not repeatedly assume an old request can overwrite it.

## 7.23 Branch: a Save click partly succeeded

Suppose you stage a draft A and individual final decisions B/C in one UI action:

```text
PUT 1: draft A → committed
PUT 2: reviewed B → committed
PUT 3: reviewed C → error
```

The UI reports the error and keeps its prior baseline. That does not undo PUTs 1/2. Reload/inspect saved state before retrying; otherwise old expected revisions can now conflict.

The per-request backend transaction is still atomic. The limitation is that the UI click can span several separately committed requests.

## 7.24 Branch: choose a different header row later

**You do:** change row 4 to row 5 and try Re-extract.

The UI warns about unsaved edits and asks to create a new extraction when saved mappings exist.

```text
Old extraction/header IDs → superseded, retained
Old mappings → still readable in History
New extraction/header IDs → current workspace
```

Selecting row 5 in our example is probably wrong: it contains provider values, not column names. The app can help you inspect/choose, but it cannot replace that human verification. On parse/write failure, the prior saved extraction survives.

## 7.25 Branch: change the catalogue

**You do:** Canonical Columns → edit a definition → add a valid alias → Save canonical.

```text
Real change → new catalogue snapshot/version + audit
                   ↓
Previous semantic index becomes stale
                   ↓
Settings → Rebuild Index for current candidate search
```

Adding a catalogue alias improves catalogue search/embedding documents. It does not by itself promote a Tier 3 registry answer. Tier 3 knowledge uses its separate review path.

V1 structural names/types/default pairs are frozen; changing them requires a new schema version rather than editing NPI into a category.

## 7.26 Branch: future files use the reviewed work

| New file situation | Likely narrowest applicable memory route |
|---|---|
| Same normalized ordered structure and reviewed position | Tier 0. |
| Changed layout, same parsed context, same header | Tier 1. |
| Other context, sufficiently similar structure, same header | Tier 2. |
| Different structure, approved scoped alias exists | Tier 3. |
| No applicable reviewed answer | Semantic/manual fallback. |
| Trusted outcomes disagree | Conflict stop, not “ask AI to pick a winner.” |

“Likely” depends on the actual active evidence. The algorithm checks all selected outcomes for agreement and the same schema partition. It does not choose a tier simply because the filename resembles an example.

## 7.27 End state: what exists where?

| Place | What this example leaves there |
|---|---|
| Local storage | Original workbook. |
| source_files/source_sheets | File/sheet/context/schema/extraction metadata. |
| source_headers | Raw/normalized positions and limited structural samples. |
| mapping_decisions | Saved current choices/status/revision/provenance. |
| audit_events | Recorded changes and supported override reasons. |
| approved_mapping_memory | Reusable reviewed positive/negative decision revisions. |
| Tier 3 staging/registry | Only discoveries/manual candidates and separately governed promotions. |
| Export download | A mapping report, not transformed source rows. |

If you can explain why each of those records is separate, you understand the core application flow.

[Back to the detailed guide index](README.md)

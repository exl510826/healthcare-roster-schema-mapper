# UI working: what to click and what gets saved

[Guide index](README.md) · [Main guide](../AGENT-MAPPER-EXPLAINED.md) · [Table relationships](06-terms-database-memory.md)

Updated 20 October 2026. This describes the current five-page UI, header score explanations, and whole-sheet approval. Examples are fictional.

## Candidate search update — 25 October 2026

Top-K shows **Hybrid rank**, a separate **Cosine** score, BM25/cosine positions and RRF score. Hover over a candidate for more evidence. Settings shows **Window per search: 10** and **Final Top-K: 5** by default. JEV/Qwen stars still show advice; old saved runs keep their original labels.

[Examples, window 10 and table flow](09-hybrid-candidate-search.md).

## The page order

```mermaid
flowchart LR
  W["Mapping Workspace<br/>watch progress"] --> H["Header Detection History<br/>upload and confirm labels"]
  H --> M["Mapping History<br/>review and approve meanings"]
  M --> C["Canonical Columns<br/>field dictionary"]
  C --> S["Settings<br/>models, rules and knowledge"]
```

This is the sidebar order, not a rule that you must visit all five every time.

## Mapping Workspace: the overview

Use Workspace to see which stage each sheet has reached. It does not duplicate the upload/header-history page.

```text
Headers Pending → Mapping Locked → Metrics Pending
Headers Saved → Ready for Mapping → Metrics Pending
Headers Saved → Mapping Ready for Review → Draft Metrics Ready
Headers Saved → Mapping Approved → Approved Metrics / Exports
```

| Control | What it does | Does it save mappings? |
|---|---|---|
| Search processing status | Filters loaded cards by filename/sheet text. | No. |
| LOB Output filter | Loads records for that output context. | No. |
| Processing stage | Filters pending, approved or attention cases. | No. |
| Refresh status | Rereads stored progress. | No. |

If a status refresh fails, Mapping Workspace keeps the last loaded cards on screen and shows a warning. It retries automatically, or you can click **Refresh status**.
| Continue Header Review | Opens the relevant header editor. | Not by itself. |
| Start Mapping | Opens the confirmed sheet's mapping editor; first entry can start its job. | Creates/processes a draft run, not approval. |
| Continue/View Mapping | Opens its existing run. | Completed results are reused. |
| View Stage Metrics | Expands the saved resolution summary. | No. |

Visible Workspace refreshes about every 10 seconds and when it regains focus. Its summary counts describe the loaded page. Paging is based on files; a workbook with several sheets can create several cards.

**Example:** 16/16 processed and 0 unresolved means the job has proposed outcomes. A separate Mapping Approved stage tells you whether a person accepted them.

**Tables behind this page:** source files/sheets/headers, workflow state, header confirmations and latest mapping runs. The backend builds cards from these facts; there is no dedicated “workspace table.”

## Header Detection History: select an output and upload

Choose **LOB Output** before uploading. Choose Medicaid Provider Demographics V1 for the original fixed output, or **V2 — repeating fields** for repeated Specialty/Language columns. Existing uploads keep their selected version.

```text
Select V1
  Browser remembers it for the next upload.
  No new source file exists in SQL yet.

Upload File
  Original bytes stored locally under a generated name.
  SQL gets one source_files row and one source_sheets row per worksheet.
```

The selected output also filters header cards. Choosing a different output does not silently change a previously uploaded file's schema.

The app accepts `.xlsx` and UTF-8 `.csv`. Unsupported, empty, corrupt or oversized attempts show an error. A failed attempt is not presented as a successfully confirmed file. Review/Retry lets you choose the file again.

| Card label | Meaning |
|---|---|
| Headers Pending | No usable current extraction is confirmed. |
| Awaiting Save Header | Extraction exists, but the person has not confirmed it. |
| Headers Saved | The current extraction has a usable confirmation. |
| Sheet Rejected | This sheet was rejected with a reason; sibling sheets are unaffected. |

Search sheets and Header status filter the cards. Refresh files reloads the list. Previous/More files pages stored uploads.

This page contains header actions and **Headers Excel / Headers JSON**. Mapping metrics and mapping exports belong to Mapping History.

## Open Header Detection and check the row

1. Open **Header Detection** or **View / Edit Headers** on the sheet card.
2. Check the **Worksheet** selector.
3. Inspect the row preview. A highlighted suggestion is a structural guess, not an AI approval.
4. Use the suggestion or choose a visible row yourself.
5. If needed, use **Preview selected row**.
6. Click **Extract Headers**.
7. Inspect the extracted columns and their Details.
8. Click **Save Header**.

Open **Header detection scores and reasons** to see why a row was suggested. The score combines layout, known healthcare labels, active catalogue aliases, and the following records. `Language 1` and `Language_42` are valid labels. Long headers such as `Legal First Name of the Individual Healthcare Practitioner...` also count when they start with a recognizable field name. Instructions such as `Please provide NPI...` do not gain credit simply for mentioning NPI.

Example: the mixed scalar/vector sample now suggests row 1 with score **0.908**, recognizes all 12 labels, and explains the four numbered language columns. Scores rank candidates; they are not probabilities. Ambiguous results still require your explicit choice. A reused saved header shows its saved row without a new score.

The long descriptive-header workbook suggests **row 4**, with score **0.900**. Its reasons include `14 long field descriptions recognized as labels.` Long labels and in-cell line breaks are preserved when you extract them.

For a multi-sheet workbook, choose a **sheet type** when the app cannot infer one from the sheet name. Known names can already have a type.

```text
Excel/UI row 4 → backend header_row = 3
```

The extracted-header box has a maximum of five visible row slots. Scroll inside it to inspect later columns. Long labels wrap or scroll inside their own space; the page does not require every label to fit on one line.

### Example

```text
Row 1: Monthly provider submission
Row 4: NPI | First Name | Zip
Row 5: 0123456789 | Asha | 00501

You choose row 4 → Extract Headers → Save Header.
```

| Click | Main SQL effect |
|---|---|
| Preview | Reads file/state; no saved extraction. |
| Extract Headers | New source_headers + extraction revision + layout fingerprint. |
| Save Header | Fixed header_confirmations snapshot + current sheet_workflows pointer + audit. |
| Reject File | Rejection state/reason for the selected sheet + audit. |
| Reopen / Edit | Clears rejection/confirmation gate with a reason; confirm the usable extraction again. |

There is **no Manual Mapping button next to Save Header**. After saving, use Workspace or Mapping History to open mapping.

### If the identical file returns

The app can reuse current confirmed headers when file bytes, filename/type, sheet name/position and output schema match. Conflicting or rejected interpretations do not silently win.

The card says confirmed headers were reused. A new upload still has its own source/header records. Mapping approval is not copied. A changed filename or changed bytes needs fresh header review.

### If the header row was wrong

Change the row and re-extract. Old results are hidden while the new selection is unsaved. If existing mapping work would be affected, confirm creation of a new extraction.

```text
Old H1 headers and approved snapshots stay in history.
New H2 has new header IDs.
Save Header confirms H2 before mapping it.
```

A failure does not deliberately erase the earlier saved extraction.

## Mapping History: start, continue or inspect

| Card/action | Meaning |
|---|---|
| Ready for Mapping / Start Mapping | Headers are confirmed but no run exists yet. Opening it starts the saved job. |
| Continue Editing | Reopen the saved draft. |
| View / Edit Mapping | Open the approved snapshot; use Edit Mapping there to create a new draft. |
| Metrics | Expand the run's recorded resolution/call summary. |
| Mapping Excel / JSON | Download this approved revision. |

Filters include Search mapping history, Mapping status and LOB Output. Refresh history rereads saved records. Previous/More revisions pages the run list.

The **Legacy mapping history and audit** section contains older decision-level filters and event timelines. It remains available for historical detail; it is not the current whole-sheet editor.

## Mapping editor: automatic job first, then your review

The page title remains **Manual Mapping**, even though a first visit now runs the memory/search/JEV/Qwen pipeline. “Manual” means you can review and correct the result.

```text
Start/resume saved run
  → memory for every header
  → Top-K for eligible misses
  → JEV in batches up to 4
  → Qwen for unresolved columns in batches up to 3
  → saved draft
```

While queued/running, the editor shows processed/total counts and keeps choices read-only. You can leave and reopen. A completed run is not automatically rerun on refresh.

### The eight table columns

| Column | What to read/do |
|---|---|
| Select | Tracks selected rows in the current view; final approval still applies to the entire sheet. |
| Raw Col | Original label/position; Details opens source/evidence. |
| Standardized Col | Choose an active canonical or NO_VALID_MAPPING from the dropdown. |
| Top-K Candidates | Compare ranked meanings; stars show saved JEV/Qwen advice. Clicking a candidate is a manual change. |
| LOB Target | Default output field; dropdown includes configured allowed choices. |
| Tier Used | Tier 0–3, JEV, Qwen/local reasoner or Manual. |
| Reasoning | Concise evidence and any error/review message. |
| Status | Draft, Needs Review, NO_VALID_MAPPING draft, or Approved. |

Each canonical/target dropdown has keyword search over its name, ID and available definition text. **Search columns** above the table filters rows. **Review filter** narrows by source/review need. **Sort rows** uses source position or raw label. Wide tables scroll inside their box.

### Change a mapping

```text
Raw label = Rendering NPI
Select PROVIDER_NPI → output NPI fills → Unsaved changes
Save Draft → saved in sheet_mapping_runs.rows_json
```

Targets must be allowed for the selected canonical. V1 has one allowed/default target per canonical; general support for alternatives does not invent extra V1 output options.

For a V2 vector, selecting PROVIDER_LANGUAGE or PROVIDER_SPECIALTY also resolves its occurrence. `Language_42` fills `Provider_language_42`; Primary/Secondary/Addl Specialty fill slots 1/2/3. If the label is ambiguous, enter a positive **Vector occurrence** number beside the LOB selector and leave the input, then Save Draft. Two columns using the same concrete vector target block approval and are highlighted. See the [table flow](../DATA-MODEL.md#follow-language-42-through-the-tables).

Choose **NO_VALID_MAPPING** when the column does not belong in the supported output:

```text
canonical = null
output target = null; selector disabled
status = NO_VALID_MAPPING · Draft
```

It becomes a reviewed negative decision only when the whole sheet is approved. The original source column is not removed from the workbook.

### Understand the stars

```text
Top-K rank 1: a nearby meaning
Top-K rank 2: PROVIDER_NPI   ★ JEV
Selected canonical: PROVIDER_NPI
```

Search rank, model recommendation and human choice are different. A star is advice. If you choose a different answer, its final source is Manual and earlier advice remains in evidence where available.

### Details, warnings and conflict reasons

Details shows the source header and saved evidence as structured text. Policy details show which checks passed, need review or block approval.

- Correct hard blockers such as a stale source or invalid relationship.
- If a warning supports an override, enter the allowed rule and a clear reason.
- For approved-memory conflicts, investigate, choose manually and provide a conflict-resolution reason.
- Save Draft after applying local corrections/reasons.

A high model score does not bypass a rule. Not every warning has an override action.

### Understand JEV fallback and retry

Open **Why Qwen was used** in the Reasoning cell to see the saved JEV choice, probability, runner-up, routing thresholds or a request status such as HTTP 402. JEV has no written explanation field; the UI shows response facts. Older runs may not contain every score.

**Retry AI A** retries one unresolved/no-mapping column. **Retry unresolved AI** retries all such columns, including rows hidden by a display filter. Save Draft first and confirm the possible provider calls. A new mapping revision copies your other saved choices unchanged. Memory conflicts and safety checks still apply. The older revision remains in history.

Example: A is correct, B is uncertain, C was manually corrected. Retry B creates M2 with A/C kept and only B pending. An already-approved M1 must first use Edit Mapping.

### Save and approve

```mermaid
flowchart TD
  Review["Inspect every header"] --> Edit["Correct choices and supported warning reasons"]
  Edit --> Save["Save Draft"]
  Save --> Check["No unresolved rows or blockers;<br/>current validation loaded"]
  Check --> Person["Enter Reviewer and confirm whole-sheet review"]
  Person --> Approve["Approve File Mapping"]
  Approve --> Snapshot["Fixed approved snapshot and exports"]
```

**Save Draft**, **Approve File Mapping**, **Re-run Mapping** and **Retry unresolved AI** share one wrapping action bar below the table. **Save Draft** persists work without approval. **Approve File Mapping** rechecks and approves every confirmed header in one transaction. It includes rows hidden by the current filter. The 1% model-validation target does not prevent a person from explicitly reviewing the full sheet; it prevents unsupported confidence-based automatic trust.


### Why is Approve File Mapping disabled?

The **Why approval is disabled** box sits beside the action buttons on a wide screen and below them on a phone. It names the actual problem, the affected source columns and the next step. Affected rows have an amber background, a left border and an **Approval needs attention** label; colour is not the only cue.

```text
A: National Identifier → PROVIDER_MEDICAID_ID
I: Federal Identifier  → PROVIDER_MEDICAID_ID

Why approval is disabled:
  Review A: National Identifier
    PROVIDER_MEDICAID_ID is also selected for I: Federal Identifier.
  Review I: Federal Identifier
    PROVIDER_MEDICAID_ID is also selected for A: National Identifier.
```

**What to do:** correct a wrong dropdown choice. If sharing is intentional, click the column's **Review …** link, choose the supported rule in Details, explain why, apply the override and **Save Draft**. Saving reruns validation; it does not approve the sheet or call AI. Hard blockers have to be corrected and cannot be bypassed with a reason.

The summary includes affected columns even when your search/filter hides their rows. Its Review links clear those display filters and open/focus the correct column's Details. **Needs review / blocked** also includes duplicate warnings that need a reason.

| Message | Your next step |
|---|---|
| Save Draft to check your latest changes | Save first. Old saved policy messages are hidden until the edited draft is checked. |
| Column has no reviewed decision or a processing error | Choose the correct canonical or NO_VALID_MAPPING, then save. |
| Mapping queued/running | Wait for processing to finish. |
| Headers are no longer current/confirmed | Save the current headers and open their mapping. |
| Enter a reviewer name | Fill in Reviewer. |
| Checking the saved mapping | Wait for validation of this saved version. Old validation cannot enable a newer draft. |
| Validation failed or did not cover every column | Read the error and click **Retry validation**. It only reloads checks. |
| Ready for your approval | The saved draft has no approval blockers. You still decide whether to approve it. |

When every column reuses an exact approved Tier 0 decision, a green **Auto-approved (Tier 0)** notification appears in the top-right corner on any page. It names the workbook and sheet. Choose **View approved mapping** to open the result, or dismiss it. The approval remains visible in Mapping Workspace, Mapping History, and above the mapping grid. The export links are available immediately. Use **Edit Mapping** to make a new draft if you need to correct the result.

An informational warning, such as “source integer; canonical string,” does not automatically block human approval. The box lists the rules that actually prevent approval; Details still shows the other warnings for your review. “31 resolved” means 31 choices exist, not that every choice has passed the approval checks.


### Edit versus Re-run

| Action | Creates | Calls models? |
|---|---|---|
| Refresh completed run | Reopens the same M1. | No repeat of completed inference. |
| Save Draft | Updates the same draft M1. | No classification rerun. |
| Edit Mapping on approved M1 | New draft M2 based on M1. | Not merely for copying it. |
| Re-run Mapping | New mapping revision. | Can call configured providers again after memory checks. |

Earlier approved exports remain fixed. After re-extraction, an older mapping can stay viewable, but a stale link cannot approve new work for the changed header revision.

## Canonical Columns: manage the dictionary

Tabs: **Canonical definitions**, **LOB targets**, **Version history**.

The mapping dropdown searches and the catalogue page search serve separate purposes; both remain available.

| Field | Plain meaning | Example |
|---|---|---|
| Canonical ID | Stable key; existing IDs are not renamed. | medicaid.v1.provider_npi |
| Canonical Name | Internal field name. | PROVIDER_NPI |
| Domain | Category used to explain/group fields. | Provider Identifier |
| Data Type | Expected business type. | string for an identifier |
| Description / Business Definition | Short meaning and fuller explanation. | NPI rather than state enrollment ID |
| Alias / abbreviation | Other source wording. | Rendering NPI / NPI |
| Negative keywords | Words that suggest a conflicting meaning. | A provider field may conflict with member wording. |
| Example values | Synthetic definition examples. | Fictional identifiers only |
| Allowed targets / Default target | Permitted output relationship and its default. | NPI |
| Field kind | Whether the meaning is Scalar or Vector. | PROVIDER_LANGUAGE is Vector in V2. |
| Vector target template | Wildcard pattern used for numbered output records. | Provider_language_* |
| Active | Whether available for current choices. | Retired definitions can stay in history. |

Save canonical, target management, activation and imports commit configuration immediately. They are separate from Save Draft on a mapping.

V1 names/types/default/allowed pairs are fixed. Metadata edits must stay within validation. A structural output change needs a new output version; there is no normal new-schema authoring wizard.

### Import, export and version history

Catalogue import accepts UTF-8 JSON/CSV, up to 5 MiB and 1–5000 canonical records. CSV list fields use `|`; JSON uses arrays. It merges by canonical ID; omitted records are not silently deleted. The entire validated import succeeds or fails together.

Catalogue export is editable field/target configuration, not a full database backup or transformed roster. Version history shows saved snapshots/hashes. A meaningful change creates a version; a no-op save need not create another one. There is no normal restore-old-version button.

Catalogue changes can make the current semantic index stale. Settings → Rebuild Index prepares current search vectors. Adding an alias does not by itself approve Tier 3 knowledge.

Creating a numbered vector instance is operational work, so it does not create another catalogue version. Generated instances are not ordinary editable target definitions. Once a vector has instances, its kind/template cannot be redefined in place. V1 structural definitions remain frozen.

## Settings: reference, models, rules and Tier 3 review

| Section | What it shows | Actions/effects |
|---|---|---|
| Runtime overview | Local app/database arrangement. | Reference. |
| Output schema | V1 fields, outputs, types and value-rule descriptions. | Reference; not transformed provider rows. |
| Tier 3 staging | Pending/approved/rejected discoveries. | Review filters; approve/reject entries. |
| Production registry | Reviewed reusable knowledge and scope. | Activate/deactivate; inspect entries. |
| Semantic retrieval | Model/revision/dimension/index state/Top-K. | Refresh semantic status and Rebuild Index. |
| AI recommendations | Local-only mode, JEV key/enabled state, Qwen/routing configuration. | Backend-controlled configuration, not an in-browser secret editor. |
| Governance policy | Rule/calibration versions and 1% target. | Reference/retry on read failure. |
| LOB targets | Current target reference. | Management is on Canonical Columns. |

Tier 3 filters narrow entries by header/context/status/date/meaning. Approving a staging entry immediately promotes valid knowledge and writes audit; it does not approve the original source sheet.

The **Stage a manual registry candidate** form creates a pending entry, not an active answer. Current limitation: it omits output-schema selection, so a NULL-schema record does not become V1 knowledge. Do not treat the form's presence as proof that every V1 scope can be entered there.

Refreshing semantic status can call the local embedding model. Rebuild Index writes index/vector data. Neither operation requires paid JEV. A configured JEV key is not proof that a live remote request currently succeeds.

## Which actions save immediately?

| Action | Effect |
|---|---|
| Change dropdown/candidate/override reason | Browser edit; Save Draft needed. |
| Save Draft | Saves the run draft, not reviewed decisions. |
| Approve File Mapping | Saves reviewed decisions, snapshot, audit and eligible memory together. |
| Upload / Extract / Save Header / Reject / Reopen | Saves that source/header workflow step immediately. |
| Catalogue Save/import/activation | Saves configuration/version/audit immediately. |
| Clear model discovery during a run | Can write pending staging before sheet approval. |
| Tier 3 create/review/activation | Saves knowledge workflow immediately. |
| Rebuild Index | Saves search data. |
| Open history/filters/metrics | Read display state. |
| Current header/mapping download | Reads snapshot and adds export audit. |

[Next: backend working](03-backend-working.md) · [Follow a complete example](07-worked-example.md)

## See the actual JEV/Qwen prompts and answers

Once all columns finish, open **JEV prompts & responses** or **QWEN prompts & responses**, beside **Retry unresolved AI** in the mapping action bar. These inspection buttons are also available for an approved mapping.

```text
Mapping finishes → JEV / QWEN button → popup
  ├─ header/mapping revision, e.g. H1 / M2
  ├─ choose All columns or one column
  ├─ each actual batch: columns, attempt, time, status, request and visible response
  ├─ all-column explanation: called, skipped by memory, or no recorded capture
  └─ Download .txt / Download .md → the saved calls, no additional AI bill
```

**Example:** A–D went to JEV. A/B were strong matches; C/D went to Qwen. The JEV popup shows the four-question request and choice probabilities. The Qwen popup shows the C/D system/user messages, candidate schema, generation settings and final structured answer. JEV does not provide a written explanation; the screen does not invent one.

| What happened? | What the popup shows |
|---|---|
| A batch returned | The request and supported visible answer fields. “Returned” means a response arrived; the mapping result still shows whether it passed validation. |
| Qwen timed out | The request, timeout status and a marker that no complete answer arrived. |
| Invalid structured Qwen answer | Supported final answer fields; invalid JSON/unstructured output is omitted to keep private thinking out. |
| Memory already knew the answer | No new model call. The column list says why. |
| Selective retry copied earlier advice | Saved original calls can be shown with **Kept from earlier M…**. They are not billed again by inspection. |
| Old mapping predates captures | No recorded capture. The backend never recreates a supposedly historical prompt. |

The backend saves requests before invocation in `model_call_captures`. Keys, auth headers and private thinking are excluded. These are request payloads and final visible fields, not raw network traces. Masking is limited, so store exported files with the same care as other roster evidence. Captures do not approve a mapping or train a model.

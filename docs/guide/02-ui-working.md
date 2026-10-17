# 2. UI working — screen by screen

[Guide index](README.md) · [Follow a complete roster example](07-worked-example.md)


## Find a topic

- [2.1 Understand the page layout](#21-understand-the-page-layout)
- [2.2 Mapping Workspace: choose an output schema](#22-mapping-workspace-choose-an-output-schema)
- [2.3 Upload a file](#23-upload-a-file)
- [2.4 Reopen a file instead of uploading again](#24-reopen-a-file-instead-of-uploading-again)
- [2.5 Pick the sheet and actual header row](#25-pick-the-sheet-and-actual-header-row)
- [2.6 Extract, inspect and re-extract](#26-extract-inspect-and-re-extract)
- [2.7 Read the mapping table](#27-read-the-mapping-table)
- [2.8 Choose a canonical manually](#28-choose-a-canonical-manually)
- [2.9 Change the target, or choose No Mapping](#29-change-the-target-or-choose-no-mapping)
- [2.10 Resolve and apply memory](#210-resolve-and-apply-memory)
- [2.11 Retrieve candidates and ask for AI advice](#211-retrieve-candidates-and-ask-for-ai-advice)
- [2.12 Understand Draft, Needs Review and Blocked](#212-understand-draft-needs-review-and-blocked)
- [2.13 Details and supported overrides](#213-details-and-supported-overrides)
- [2.14 Approve, reject and save](#214-approve-reject-and-save)
- [2.15 Filters, sorting, exports and navigation](#215-filters-sorting-exports-and-navigation)
- [2.16 Canonical Columns: browse and understand definitions](#216-canonical-columns-browse-and-understand-definitions)
- [2.17 Catalogue import, export and versions](#217-catalogue-import-export-and-versions)
- [2.18 Mapping History](#218-mapping-history)
- [2.19 Settings: output schema and Tier 3 knowledge](#219-settings-output-schema-and-tier-3-knowledge)
- [2.20 Settings: models and policy](#220-settings-models-and-policy)
- [2.21 Immediate write versus local draft: quick reference](#221-immediate-write-versus-local-draft-quick-reference)

## 2.1 Understand the page layout

```text
LEFT SIDEBAR                    MAIN AREA
Mapping Workspace              The selected screen
Canonical Columns              Loading messages / errors / results
Mapping History
Settings

Database connection status
```

The brand link returns to Workspace. Browser Back/Forward follows the page's hash address, such as `#history`. A workspace URL can also contain the uploaded file ID so refresh can reopen it.

**Database connected** means the health request could execute `SELECT 1`. It does not prove the catalogue is complete or a model is running. **Retry** repeats the health check.

**Skip to content** moves keyboard focus past navigation to the main page.

## 2.2 Mapping Workspace: choose an output schema

The **Output schema** dropdown is beside the file upload.

```text
Choose Medicaid Provider Demographics V1
              ↓
The next upload is associated with that output definition
              ↓
Mapping choices/targets are scoped to that definition
```

The V1 schema has 33 fixed canonical-to-output pairs. `Legacy catalogue (no output schema)` means the upload has no selected schema; it does not mean “use V1 automatically.”

Changing this dropdown does not move an already opened file into another schema. It applies to the next upload. If the schema-list request fails, Workspace currently catches that failure without showing a dedicated schema error, so do not assume the legacy choice means V1 was loaded.

### Example

```text
Upload 1: schema V1 selected → file stored with V1
Change dropdown to Legacy
Upload 1 remains V1
Upload 2: now stored without a schema
```

## 2.3 Upload a file

Use **Choose file**, or drag/drop one file into the upload area.

| State | What you see | What it means |
|---|---|---|
| Uploading | Percentage/progress indicator | File bytes are being sent. |
| Validating and parsing | Busy message | Server is checking content and finding sheets. |
| Success | File summary and sheet controls | File/sheet records are already saved. |
| Failure | Error banner | Unsupported, empty, oversized, invalid content, storage or server problem. |

Supported: `.xlsx` and UTF-8 `.csv`. An `.xls` or macro-enabled workbook is not supported. Renaming a bad file to `.xlsx` does not make its content valid.

Example:

```text
Choose roster.xlsx
 → upload succeeds
 → summary shows filename, size, source context and schema
 → worksheet preview loads
```

**Dismiss** hides the error message; it does not retry the upload. Choose/drop the corrected file again to retry.

## 2.4 Reopen a file instead of uploading again

```text
Open stored roster
 → choose a recent upload
 → Open roster
 → its saved file/sheet/extraction information loads
```

The chooser lists up to 50 recent nonarchived uploads. It is not a search over all historical files. History provides another route to an older saved mapping's current roster.

Opening a file is a read operation. It does not create another upload record.

## 2.5 Pick the sheet and actual header row

Example workbook:

```text
Row 1: Monthly provider submission
Row 2: Synthetic example data
Row 3: [blank]
Row 4: NPI 1 | Prov FName | Practice Zip
Row 5: 0000001000 | Example | 00501
```

**Worksheet** chooses the sheet to inspect. **Header row** should be `4` in this example. The UI starts row numbers at 1; the API stores the equivalent row index as 3.

| Control | Exact purpose |
|---|---|
| Header row number | Changes the local row choice. |
| Preview selected row | Loads a bounded preview centered around that choice. |
| Use suggested row | Copies the app's suggested row number into the choice. |
| Click a preview row number | Selects that row as the candidate header. |
| Detection scores | Expands the structural scoring results. |

The detector compares density, text-like cells, uniqueness and differences from the following row. It does not ask AI what the headers mean.

If detection is ambiguous, the app requires a deliberate row choice. Even a confident suggestion is not saved as extracted headers until you click **Extract Headers**.

## 2.6 Extract, inspect and re-extract

**Extract Headers** saves the chosen row's column structure.

```text
Column A
  raw = "NPI 1"
  normalized = "npi 1"
  position = 0
  limited samples / inferred type / immediate neighbors
```

**Inspect source** shows those fields. Samples are source values, so they should be treated as sensitive even though official test fixtures are synthetic.

**Manual mapping** opens the mapping editor for the current extracted headers.

### If the header-row choice changes

The old extracted results are hidden as stale until you re-extract. A local row-number change alone does not replace the stored extraction.

```text
Previously extracted row 4
Change selector to row 5
 → old results hidden
Click Re-extract headers
 → parse succeeds → new extraction revision saved
```

If mappings already exist, the app asks for confirmation. Old source headers and their mappings remain in History; they are not deleted. A failed extraction leaves the previous saved extraction intact.

Current limitation: mapping saves reject archived demo files, but the extraction write path does not enforce the same archive check. Do not interpret an archived file as having every edit control protected.

## 2.7 Read the mapping table

```text
Select | Raw Col | Standardized Col | Top-K Candidates | LOB Target | Tier | Reasoning | Status
```

| Field | What you see | What you can change |
|---|---|---|
| Raw Col | Exact header, e.g. `NPI 1`; position A | Nothing. |
| Standardized Col | Internal meaning, e.g. `PROVIDER_NPI` | Search/select or choose No Mapping. |
| Top-K Candidates | Ranked selectable possible meanings | Click a candidate or request/accept advice. |
| LOB Target | Configured output field, e.g. `NPI` | Choose a permitted explicit override. |
| Tier Used | Manual, Tier 0–3, JEV or local-model source | Not directly editable. |
| Reasoning | Source evidence and policy explanation | Not free-form editing. |
| Status | Current mapping state and review actions | Approve/Reject or change the choice. |

The table is wide and horizontally scrollable. Reasoning/Status can be outside the initial visible portion.

Duplicate raw names are separate rows because each physical source column has its own ID. A blank raw header appears as a label such as `[Blank column D]`; that label does not overwrite its empty stored value.

## 2.8 Choose a canonical manually

Each canonical control has a search field plus a native dropdown. Search matches the canonical's **name or ID**. Metadata below it explains domain/type/description.

```text
Before:
  Raw = NPI 1; Canonical = empty; Target = empty

You search "PROVIDER_NPI" and select it

After:
  Canonical = PROVIDER_NPI
  Target = NPI, filled from backend configuration
  Status = Draft
  Save state = unsaved
```

The target may fill first from the loaded lookup and then refresh through the backend default endpoint. A missing default produces a warning instead of asking AI to choose one.

Inactive saved definitions can appear as historical selections, but are not offered as new active choices.

## 2.9 Change the target, or choose No Mapping

### Target override

The target control also searches by name/ID. It shows targets in the workspace's schema, not necessarily only the chosen canonical's allowed targets.

```text
Choose PROVIDER_NPI → default NPI
Then choose DateOfBirth in target dropdown
 → local choice changes
 → server rejects the invalid relationship during validation/save
```

An option being visible does not make every canonical/target combination valid. V1 has one allowed/default output per canonical; it does not invent alternatives.

### No Mapping

Choose **NO_VALID_MAPPING** in the canonical dropdown or candidate area:

```text
Canonical = NULL
Target = NULL; target control disabled
Status = No Mapping
```

Here `NULL` means no ID is stored. There is no fake canonical named NO_VALID_MAPPING. Explicit Save confirms the human negative decision; a separate Approve click is unnecessary for a manually chosen No Mapping.

## 2.10 Resolve and apply memory

**Resolve memory** reads approved historical evidence and the active reviewed registry. It shows counts by tier, conflicts and unresolved rows.

```text
Resolve memory
 → A: Tier 3 matched PROVIDER_NPI
 → B: no match
 → C: conflict
```

At this point the mapping choices have not been copied into the editor or saved.

Click **Apply Memory Suggestions**:

```text
A was Unmapped → draft PROVIDER_NPI / NPI filled
B remains Unmapped
C remains unresolved
```

Only matched suggestions apply, and only to rows currently Unmapped. Existing drafts/approved rows are not overwritten by this action.

A negative memory suggestion is applied as an unconfirmed draft. You explicitly approve that negative proposal to turn it into No Mapping, then Save. Applying it alone does not treat the old decision as your new review.

Support count and overlap are evidence. They are not model confidence.

## 2.11 Retrieve candidates and ask for AI advice

**Retrieve semantic candidates** reruns memory gates and locally searches only true Tier 3 misses.

```text
Memory matched/conflicted → candidate cell shows —
True unresolved header   → candidate chips appear
```

Click a chip to populate the canonical/default target. The selected chip has a checkmark/selected state. This remains an unsaved human choice.

**Get AI recommendation** appears for a row with retrieved candidates. It processes one header. While reasoning runs, the AI actions share a busy state.

```text
AI recommendation: ★ QWEN · PROVIDER_NPI
                  short explanation
                  raw confidence labelled uncalibrated
```

The star marks advice, not approval. **Accept JEV/Qwen recommendation** copies a valid proposal into the editable row. A Needs Review response has no mapping to accept; you may still choose manually.

Clear advice can create/update pending Tier 3 staging immediately. It does not save a mapping decision or approve a registry entry.

## 2.12 Understand Draft, Needs Review and Blocked

There are two separate questions:

| Question | Example answer |
|---|---|
| What is the saved/editable mapping state? | Draft or Approved. |
| What does current policy say about approving this proposal? | Needs Review or Blocked. |

A row can therefore be **Draft + Needs Review**. This is not a contradiction.

The UI requests a policy dry-run after a complete proposal changes, with a short 300 ms delay to avoid evaluating every keystroke. It also evaluates loaded complete rows. A successful dry-run does not save mapping changes.

| Policy result | Individual approval | Bulk selection |
|---|---|---|
| Eligible | Allowed, still human | Allowed if otherwise complete. |
| Needs Review | Allowed after individual human review | Not allowed. |
| Blocked | Disabled/refused until corrected | Not allowed. |
| Missing/failed current evaluation | Wait/retry evaluation | Not allowed. |

Current unvalidated calibration means the normal policy does not grant confidence-based eligibility. That explains disabled row-selection checkboxes and **Approve selected**.

## 2.13 Details and supported overrides

Click **Details A** to inspect column A. **Close details** closes the panel.

The panel includes raw/normalized text, position, samples, inferred type, neighbors, current choices, saved revision, catalogue version and policy results.

Example soft rule:

```text
NPI and Provider NPI both map to PROVIDER_NPI
              ↓
duplicate_canonical = REVIEW
```

If policy permits that rule to be overridden, choose it in **Override rule**, enter a nonblank **Override reason**, then click **Apply rule override**.

Example reason: `Both source columns intentionally carry the same identifier; retain both mappings for review.`

The override is staged locally, rules rerun, and Save records the reason in audit history. It does not establish calibrated confidence. Missing canonical, unallowed target, stale source and memory conflict are hard problems; their bypass is not offered.

## 2.14 Approve, reject and save

### Approve

```text
Click Approve A
 → browser status becomes Approved
 → message says review action is staged
 → click Save mappings to persist
```

The row must be complete and have current nonblocked policy evidence.

### Reject

Reject keeps the selected canonical/target so the rejected answer remains understandable. An incomplete or negative proposal is not a normal positive mapping to reject with this button.

### Approve selected

Only eligible rows can be selected for bulk approval. The backend validates them again; the browser cannot authorize bulk approval merely by setting a flag.

### Save mappings

Save sends changed rows, not every visible row. The server derives system-owned provenance and review timestamps.

If you edit a previously approved/rejected mapping's critical choices, the saved changed mapping reopens as Draft. Save that changed draft and then review/approve the new answer. The old approval does not silently transfer to a different meaning.

### Current partial-save behavior

```text
One click contains: draft A, approved B, No Mapping C
 → request 1 saves draft A
 → request 2 saves approved B
 → request 3 saves No Mapping C
```

Each request is transactional, but the complete click can span several transactions. If request 3 fails, A/B can already be saved. The UI keeps its prior baseline on failure, so a retry can produce revision conflicts. Reload saved mappings carefully before assuming that nothing saved.

## 2.15 Filters, sorting, exports and navigation

| Control | What it changes | Example |
|---|---|---|
| Search raw header | Browser row visibility | `npi` shows raw names containing npi. |
| Mapped state | Unmapped versus decided states | A draft counts as decided, even before approval. |
| Status filter | Mapping status or current policy outcome | Needs Review, Approved or No Mapping. |
| Standardized column filter | Chosen canonical | Show PROVIDER_NPI rows. |
| LOB target filter | Chosen output target | Show NPI target rows. |
| Sort rows | Position/raw/canonical/target/status order | Source position is default. |
| Ascending/Descending | Sort direction | Does not change saved data. |

Filters/sorting retain local edits. Mapping export ignores these display filters and includes all saved decision rows in the current extraction.

**Export CSV / Export JSON** downloads saved mappings only. Unsaved changes and source headers with no saved decision are excluded. CSV makes formula-like text safe for spreadsheets. Source samples are not exported.

Navigating away, changing file/sheet/header choice or reloading prompts about dirty mapping edits where the browser supports it. **Reload saved mappings** after a conflict asks before discarding the browser draft. Retry controls repeat their own failed request; dismissing an error does not retry.

## 2.16 Canonical Columns: browse and understand definitions

Three tabs: **Canonical definitions**, **LOB targets**, **Version history**.

Search catalogue matches ID/name/alias/description/domain. The mapping-row dropdown's narrower name/ID search is a different control.

Filters include active state, domain, data type and target applicability. Active/inactive entries are both shown by default. Sorting is local. Changing a catalogue filter reloads its server-filtered definitions; it does not alter mappings.

### Edit a canonical: every field

| Field/control | Purpose | Example |
|---|---|---|
| Canonical ID | Stable identifier; read-only for an existing record | `medicaid.v1.provider_npi` |
| Canonical Name | Internal field name | `PROVIDER_NPI` |
| Domain | Grouping metadata | `Provider Identifier` |
| Data Type | Expected field type | string for NPI/ZIP identifiers |
| Description | Short practical explanation | Provider national identifier. |
| Business Definition | More complete meaning | Clarifies NPI versus state Medicaid ID. |
| Negative keywords | One per line; later deterministic conflict checks | Example configuration: `member` on a provider-specific field. |
| Synthetic examples | One per line; representative catalogue examples | A fictional identifier, not real healthcare data. |
| Add alias or abbreviation | Adds another spelling/type row | Alias `NPI 1`; abbreviation `NPI`. |
| Alias active | Soft-disables an alias while retaining it | Uncheck an obsolete spelling. |
| Remove empty alias | Removes an unfilled form row | Does not hard-delete a saved populated alias. |
| Valid LOB Targets | Allowed output targets | V1 NPI canonical allows NPI. |
| Default LOB Target | Which allowed target auto-fills | NPI. |
| Canonical active | Whether new choices may use it | Deactivate obsolete definition. |

**Save canonical** commits configuration/version/audit immediately. **Cancel editor** discards form edits. Unlike mapping edits, catalogue form changes do not have the same unsaved-navigation protection; changing tabs can close the editor.

V1 canonical name/type/default/allowed target are frozen. Its metadata can be managed within validation, but structural changes require a new schema version; the UI does not offer a new-schema authoring wizard.

### LOB-target editor

Fields: immutable existing target ID, target name, LOB, optional entity/state and active flag.

```text
Target name = NPI
LOB         = MEDICAID
```

Here LOB is context; target name is the output column. **Save LOB target** commits immediately. **Deactivate/Reactivate** changes an active flag, creates a new version for real changes and preserves historical references.

A generic target can be deactivated while a canonical still references it. Lookup then warns and approval checks refuse unusable defaults. The catalogue does not enforce every default invariant at edit time.

## 2.17 Catalogue import, export and versions

### Import

```text
Select JSON/CSV format → choose catalogue file → Import catalogue
 → validate all records
 → merge by canonical ID
 → commit whole import or reject it
```

Limits: UTF-8, 5 MiB, 1–5000 canonical records. CSV list values use `|`; JSON lists use arrays. Duplicate IDs/invalid fields are reported. Omitted records stay unchanged.

Example:

```text
Import contains existing canonical A and new canonical B
 → A updated; B inserted; unrelated C unchanged

B has invalid data type
 → entire import rejected; A is not partly updated
```

### Export

The tab's CSV/JSON export includes editable active and inactive configuration, not only displayed filters. This is not a full V1 backup: output-schema/order/type metadata and transformation rules are outside that catalogue bundle.

### Version history

Real configuration changes create a snapshot/hash and version. No-op saves keep the version. Click **Version N** to inspect its JSON snapshot. There is no restore/rollback action.

Catalogue changes make the prior semantic index stale. Rebuild it before expecting current semantic candidates.

## 2.18 Mapping History

History lists saved decisions, newest decision activity first. It is not a list of unsaved browser work.

Filters: raw header, filename, sheet, status, canonical ID, target ID, catalogue version, updated-from/through dates and **Include archived demo history**. **Clear history filters** restores defaults.

These filters/pagination run on the server. Page sizes are 10/25/50/100/200. **Previous/Next history page** changes the decision page.

Click **View timeline**:

```text
Current decision: PROVIDER_NPI → NPI / Approved / revision 2

Oldest-first timeline:
  Mapping created: Draft / revision 1
  Mapping approved: Draft → Approved / revision 2
```

**Earlier/Later events** pages timeline events. **Close history details** closes the panel. **Open current roster in workspace** opens the file's current extraction, not a restoration of the selected old event.

Superseded source-header decisions remain readable. A baseline event means “state when auditing began,” not an invented original creation history.

**Export history CSV/JSON** exports audit events for decisions matching the history filters. It differs from current-sheet mapping export. Loading/error/retry states are separate for the list, details and timeline.

## 2.19 Settings: output schema and Tier 3 knowledge

The output-schema section shows V1 source LOB, version and all 33 canonical/target/type/domain/transformation descriptions. It is reference information, not a transformed-file preview.

Tier 3 has **Staging entries** and **Production registry** views.

| Control | Behavior |
|---|---|
| Review-status filter | Pending/approved/rejected; staging only. |
| Header/LOB/state/provider/canonical/date filters | Narrow the server-side list; reset page. |
| Previous/Next memory page | Pages 20 records at a time. |
| Approve entry | Immediately validates and promotes pending knowledge, with audit. |
| Reject entry | Immediately records rejection; no registry promotion. |
| Activate/Deactivate entry | Immediately changes whether a registry row can resolve future mappings. |
| Retry memory list | Repeats the list request. |

**Stage a manual registry candidate** expands a form with header, decision kind, canonical/target, optional LOB/state/provider scope and required explanation. No Mapping clears canonical/target. Scope must progress from global to LOB to state to provider.

**Create staging entry** saves pending knowledge immediately; it is not active runtime knowledge until separate approval.

The normal list hides archived staging. The backend review-by-ID path does not separately reject an archived pending staging record, so list visibility should not be confused with complete archive write protection.

Current limitation: this manual form omits `output_schema_id` and does not auto-derive its target. A manually staged NULL-schema entry is filtered out of V1 resolution. AI-staged and seeded V1 entries use a schema. The form's existence is not proof that manual V1 knowledge reuse is complete.

## 2.20 Settings: models and policy

| Section | Read-only values | Available actions |
|---|---|---|
| Semantic retrieval | Model/revision/dimension/current and indexed catalogue/Top-K/status | Rebuild Index; Refresh semantic status. |
| AI recommendations | Local-only mode, JEV configuration, escalation threshold/margin, Qwen tag/prompt | No provider/model-edit controls. |
| Governance policy | Active policy/rule/calibration versions, threshold, false-mapping target/status | Retry policy on read failure; no policy editor. |
| LOB targets | Active target list and context | Management is on Canonical Columns. |

**Refresh semantic status** performs a local embedding health call. It is not just a cached label. **Rebuild Index** writes a new/reused current index and vectors; failure does not delete mapping decisions.

Model settings come from backend configuration. Secret keys are not shown. A configured JEV key is not a paid availability test.

## 2.21 Immediate write versus local draft: quick reference

| Action | Saves immediately? |
|---|---|
| Change mapping, target, approval/rejection, soft-rule override | No; Mapping Save required. |
| Apply memory, click candidate, Accept AI recommendation | No mapping save. |
| Resolve memory / retrieve candidates / policy dry-run | No persistent mapping write. |
| Get clear AI advice | Can write pending staging/audit immediately. |
| Upload / extract | Yes. |
| Catalogue Save/import/activation | Yes. |
| Tier 3 creation/review/activation | Yes. |
| Rebuild Index | Yes, index data only. |
| History, filters, details and exports | Read/download operations. |

Main source components: [Workspace](D:/Mapper/ui/src/MappingWorkspace.tsx), [Mapping table](D:/Mapper/ui/src/ManualMapping.tsx), [Catalogue](D:/Mapper/ui/src/CatalogueManagement.tsx), [History](D:/Mapper/ui/src/MappingHistory.tsx), [Registry](D:/Mapper/ui/src/MemoryRegistry.tsx).

[Next: backend requests, functions and transactions](03-backend-working.md)

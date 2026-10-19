# Agent-Mapper — Post-Deployment Change Specification
## CR-002 + CR-003 + CR-004: Sheet-Centric Workflow, Editable Histories, Bulk Mapping, and File-Level Approval

**Status:** FINAL PRODUCT REQUIREMENTS — implementation subject to mandatory repo/DB preflight  
**Implementation baseline:** Deployed **Phases 1–10 + implemented CR-001**  
**Scope type:** Post-deployment amendment, **not** a phase rebuild  
**Proposed repository path:** `specs/changes/CR-002-004-sheet-workflow-bulk-mapping.md`  
**Companion UI reference:** `agent-mapper-amendment-ui-wireframes.html` (illustrative only)  
**Last prepared:** 2026-10-18

> **Instructions to Codex:** This is a single coordinated change specification covering three related amendments. Audit the currently deployed behavior and submit an implementation impact plan **before coding**. Preserve all unrelated working behavior. Never treat illustrative route, SQL field, or component names below as proof they already exist.

---

## 0. Governing principles

1. **CR-001 has already been implemented.** Do not reimplement or replace its Header Detection / Manual Mapping screen separation.
2. Uploaded workbook sheets are **independent processing units**: every sheet has its own visible file card, header-review lifecycle, mapping run, mapping review, rejection and approval.
3. **Reject File applies only to the selected sheet card**, never automatically to its parent workbook or sibling sheets.
4. `Extract Headers` extracts a **draft preview**. `Save Header` explicitly confirms/persists the current extraction and returns to the card dashboard. Only then is `Manual Mapping` enabled.
5. `Manual Mapping` begins/resumes **bulk classification of all confirmed headers for that sheet**. Unresolved headers flow through Tier 0–3 → semantic Top-K → optional JEV → local Qwen/reasoner, with deterministic guardrails.
6. Reviewer **inspects and corrects mappings** but approves **once for the entire sheet**, not one column at a time. Maintain per-header decisions and audit evidence.
7. **Header Detection History** and **Mapping History** are separate sidebar sections, with **editable individual cards**. An approved result is never silently overwritten; edits create revisions.
8. Dashboard shows milestones (Headers Saved → Mapping Reviewed/Approved → Metrics/Exports) with truthful data-backed states.
9. Do not invent endpoints, silently change the DB architecture, wipe memory, enable hidden AI calls, or turn a mapping export into a claim that source rosters are transformed.
10. Implement in thin, testable slices, with explicit acceptance evidence.

### Explicit supersession

This CR intentionally supersedes the following *behavioral* details from older specs/CR-001:
- CR-001's “successful extraction immediately enables Manual Mapping”: now **`Save Header` confirmation** is additionally required.
- CR-001's “Manual Mapping opens a mapping grid with no implicit AI”: **first entry for a confirmed, unmapped sheet initiates/resumes a bulk classification job**; return visits to an existing job do not rerun it.
- Old **per-header final approval workflow**: replaced for the sheet's current revision with **one atomic sheet-level approval**, while each header still has independently editable proposed decisions.
- Phase 8's “one header per AI request” is retained as the **safe initial inference unit**, but multiple independently validated requests may be executed as a bounded-concurrency batch. **Multi-header inference prompts** require benchmark-based, separately approved activation.

Everything not explicitly superseded (Tier semantics, canonical constraints, privacy, provider routing, audit, LOB Target output semantics, stable header identities, version guards) remains in force.

---

# 1. Mandatory preflight BEFORE source changes

Codex must inspect **actual** implementation (repo not supplied with this document):

- `AGENTS.md`, Phase 1–10 specs, CR-001, current UI/backend/tests.
- Current SQL Server `agent_parser` **read-only**: file/sheet/header/extraction/mapping/version/audit/memory schema, indexes, counts, actual relationships.
- Actual status persistence, route/deep-link behavior, current file selectors, workbook metadata, existing exports, and current model availability.
- Whether CR-001 implemented separate screens as routes, panels, or component state.
- Whether `lob_target` currently represents a category (legacy mismatch) or a final business output column. **Do not silently fix that in this CR.**
- List current non-destructive test and rollback commands.
- Freeze Git baseline tag/commit; take/verify backup plan for `agent_parser`.
- List external/manual prerequisites: existing SQL Server, ODBC Driver 17, uv, Node, Playwright, Ollama/embedding model, local reasoner, optional JEV credentials. **Do not install/activate paid providers without approval.**

**Deliverable P0:** a concise table: `Required behavior | Existing code/API/table | Reuse / Add / Change | Risk`, plus plan and prerequisites. **Stop for approval before DB migration, bulk historical backfill, destructive actions, or meaningfully changed inference contracts.**

---

# 2. Shared vocabulary and status boundaries

| Name | Meaning |
|---|---|
| Parent workbook | The one uploaded XLSX file (physical file stored once). |
| Sheet work item / logical file | One worksheet's independent identity, lifecycle, card, history and mapping. CSV creates one logical sheet item. |
| Sheet display filename | `<LOB>_<STATE>_<ROSTER_ID>_<PROVIDER>_<SHEETTYPE>_<DATETIME>.xlsx` (logical display/export name; physical duplication not required). |
| `source_lob` | Filename/product context e.g. MEDICAID; **not** `lob_target`. |
| LOB Output selection | Existing output selection on dashboard; reuse semantics, do not silently redefine. |
| Extraction draft | Backend-produced candidate headers and chosen row, not yet reviewer-confirmed. |
| Saved/Confirmed Headers | User has pressed **Save Header** for the active sheet/extraction revision; enables mapping. |
| Mapping job | One idempotent run over all headers of one confirmed extraction snapshot. |
| Mapping draft | Persisted, editable proposals for one sheet mapping revision (not approved truth). |
| File-level approval | One reviewer action validates and approves the entire **sheet mapping revision** atomically. |
| Source resolution | Final mapping source: tier_0/1/2/3, jev, slm, manual, or no mapping; semantic retrieval is candidate generation unless a separately defined manual selection occurs. |
| Stage metrics | Actual numbers derived from persisted stage/provenance; never invented. |

### Independent state dimensions

```text
PARENT WORKBOOK (uploaded/stored once)
   └─ SHEET WORK ITEM(s)
        ├─ header_status  {pending, extracting, extracted_unconfirmed,
        │                  headers_saved, rejected, error_retryable}
        ├─ mapping_status {not_started, queued, running, draft,
        │                  needs_review, ready_for_approval, approved, failed}
        ├─ active_extraction_revision
        └─ active_mapping_revision
```

A header's `mapping_decisions.status = rejected` must **not** mark the sheet rejected. `Reject File` in Header Detection is a sheet-level rejection.

**Color:** yellow = pending/processing; green = successfully saved/approved milestone; red = sheet rejected or failed phase; labels and icons must always supplement color.

---

# 3. End-to-end user journey

```text
UPLOAD XLSX / CSV
      │
      ▼
READ WORKBOOK & DISCOVER SHEETS  ← first step after upload is opened
      │
      ├── one-sheet file ───────────────┐
      │                                 │
      └── multi-sheet workbook          │
                │                       │
          create logical card           │
          for EACH worksheet            │
                └───────────┬───────────┘
                            ▼
                   MAPPING WORKSPACE
            LOB OUTPUT + SHEET FILE CARDS
                            │
               ┌────────────┴────────────┐
               │                         │
             REJECT                 HEADER DETECTION
         selected sheet only             │
               │                    suggest row
               ▼                         │
         rejection history           make suggestion
                                     unmistakably bold
                                          │
                                    EXTRACT HEADERS
                                          │
                                   show scrollable max
                                   five visible headers
                                          │
                                    SAVE HEADER
                                          │
                              persist confirmed revision
                                          │
                              back to main file cards
                                          │
                               MANUAL MAPPING enabled
                                          │
                                  click FIRST time
                                          │
                            BULK MAPPING JOB for this sheet
                                          │
                   Tier 0→1→2→3; semantic→JEV→Qwen as needed
                                          │
                                guardrails/provenance
                                          │
                              ALL columns in review grid
                                          │
                              edit/resolve exceptions
                                          │
                            [APPROVE FILE MAPPING]
                                          │
                               atomic sheet approval
                                          │
                              Mapping History / Metrics
                                          │
                             Mapping Excel/JSON exports
```

**Reentry:** If a run or draft already exists for the confirmed extraction revision, `Manual Mapping` resumes/views it. Never silently run models again when reopening or refreshing. Explicit `Re-run Mapping` requires confirmation, new run identity and retained history.

---

# 4. REQUIRED UI WIREFRAMES (implementation contract)

**These are screens Codex must reproduce as UX behavior, not necessarily pixel-exact.** Keep the existing design system, colors/spacing patterns and navigation architecture. Each card is **sheet-scoped**, with an explicit `Edit` or `Continue` control.

## Screen A — Mapping Workspace / processing dashboard

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ Agent-Mapper                                                                          │
│ [Mapping Workspace] [Header Detection History] [Mapping History] [Canonical] [Settings]│
├──────────────────────────────────────────────────────────────────────────────────────┤
│ Mapping Workspace                                                                    │
│ LOB Output [ MEDICAID ▼ ]                                           [Upload Workbook] │
│ Search [filename / provider / roster / sheet]  Filter [All statuses ▼]               │
│                                                                                      │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ MEDICAID_TX_R1001_Aetna_DEMOGRAPHICS_20261018T090000.xlsx                        │ │
│ │ Parent workbook: MEDICAID_TX_R1001_Aetna_20261018T090000.xlsx                    │ │
│ │ Sheet: Provider_Demographics  •  30 headers                                      │ │
│ │ [✓ Headers Saved] ─── [● Mapping Pending] ─── [○ Metrics Not Ready]             │ │
│ │ [Edit Headers]   [Manual Mapping →]   [Headers Excel] [Headers JSON]            │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ MEDICAID_TX_R1001_Aetna_ENROLLMENT_20261018T090000.xlsx                         │ │
│ │ Sheet: Provider_Enrollment                                                      │ │
│ │ [● Headers Pending] ─── [○ Mapping Locked] ─── [○ Metrics Not Ready]            │ │
│ │ [Header Detection →]  [Manual Mapping DISABLED]                                 │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ MEDICAID_TX_R1001_Aetna_LOCATIONS_20261018T090000.xlsx                          │ │
│ │ Sheet: Service_Locations                                                        │ │
│ │ [✕ Sheet Rejected]  Reason: Wrong sheet for this workflow                        │ │
│ │ [View Rejection] [Reopen / Edit]  [Manual Mapping DISABLED]                      │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Key:** header Excel/JSON only after `Save Header`; mapping exports after mapping approval; metrics may be viewed after a mapping run finishes but final-approved metrics/export must distinguish draft vs approved. A rejected sheet must not affect siblings.

## Screen B — Header Detection (before extraction)

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ ← Back to Mapping Workspace                              HEADER DETECTION            │
├──────────────────────────────────────────────────────────────────────────────────────┤
│ Sheet file: MEDICAID_TX_R1001_Aetna_DEMOGRAPHICS_20261018T090000.xlsx                │
│ Parent workbook: ...  | Source sheet: Provider_Demographics                           │
│                                                                                      │
│ [Reject File]   (visible and usable BEFORE extraction; rejection reason required)    │
│                                                                                      │
│ Sheet: [Provider_Demographics ▼]  Suggested header: Row 5  •  User choice [5 ▼]        │
│                                                                                      │
│ HEADER-ROW CANDIDATES / PREVIEW                                                      │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ Row 3  metadata / title / notes                                                  │ │
│ │ Row 4  blanks / surrounding values                                              │ │
│ │ ███████████████  ★ SUGGESTED ROW 5  ← BOLD, STRONG BACKGROUND █████████████████│ │
│ │ [ SELECTED ✓ ]  NPI | Provider First Name | Medicaid ID | ...                   │ │
│ │ Row 6  synthetic values ...                                                      │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                      │
│ [Extract Headers]                                                                    │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

The suggested row must use **high contrast + bold weight + label + distinct selected indicator**. A suggestion is **not** automatically confirmed; user may override.

## Screen C — Header Detection (after Extract, before Save Header)

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ ← Back to Mapping Workspace                              HEADER DETECTION            │
├──────────────────────────────────────────────────────────────────────────────────────┤
│ Sheet: Provider_Demographics  | Suggested row: 5 | Selected row: 5                    │
│ [Extracted — awaiting confirmation]   30 column headers                             │
│                                                                                      │
│ EXTRACTED HEADERS PREVIEW  (SCROLL INSIDE THE BOX; FIVE ROWS VISIBLE)                 │
│ ┌────────────────────────────────────────────────────────────────────────────────┐ ▲ │
│ │ 01  National Provider Identifier                                             │ █ │
│ │ 02  Provider First Name                                                      │ █ │
│ │ 03  Provider Last Name                                                       │ █ │
│ │ 04  Provider Taxonomy Code                                                   │ ▒ │
│ │ 05  Medicaid Enrollment Effective Date                                       │ ▒ │
│ │      (scroll to see headers 06–30)                                           │ ▼ │
│ └────────────────────────────────────────────────────────────────────────────────┘   │
│ 5 / 30 currently visible; full text accessible by wrap/expand/tooltip                 │
│                                                                                      │
│ [Reject File]  [Change Header Row / Re-extract]                  [SAVE HEADER ✓]     │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Hard requirement:** the extracted-header viewport is scrollable **inside itself**; show at most **5 full row slots** (height derived from design tokens); outer page must not grow to 30+ rows. Very long headers may wrap/expand within a row without truncating stored text. For accessibility, allow keyboard scrolling.

`Save Header`:
1. validate current active sheet/selected header row/revision;
2. persist the confirmed header set and confirmation/audit event;
3. navigate back to Screen A;
4. update card `Headers Saved` (green);
5. enable that card's `Manual Mapping` button.

Never let an auto-selected suggested row bypass this explicit action. If the user has changed row selection but not re-extracted, disable Save and show why.

## Screen D — Manual Mapping / bulk mapping job + file-level review

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ ← Mapping Workspace                                   MANUAL MAPPING                 │
├──────────────────────────────────────────────────────────────────────────────────────┤
│ File: MEDICAID_TX_R1001_Aetna_DEMOGRAPHICS_20261018T090000.xlsx                      │
│ Header Revision: H3 | Mapping Revision: M1 | 30 confirmed columns                     │
│                                                                                      │
│ Mapping Run: [Running 23/30]  [Cancel if safe]  (otherwise resume existing draft)      │
│                                                                                      │
│ AFTER RUN:  [30 processed] [18 memory] [6 JEV] [4 Qwen] [2 Manual/Review]            │
│            [3 need review] [0 blocked]                                              │
│                                                                                      │
│ [Filter Needs Review] [Search Columns] [Save Draft]  [View Metrics]                  │
│                                                                                      │
│ Select │ Raw Col     │ Standardized Col │ Top-K Candidates │ LOB Target │ Tier Used  │
│        │ Reasoning / evidence (existing column)              │ Status                │
│ ───────┼──────────────────────────────────────────────────────────────────────────────│
│  □     │ NPI         │ PROVIDER_NPI     │ [Tier3 / candidates] │ NPI      │ Tier 3    │
│  □     │ Part Dt     │ PROVIDER_...     │ [★ JEV]             │ ...      │ JEV       │
│  □     │ Provider ID │ -- (ambiguous)   │ [★ Qwen review]     │ --       │ SLM       │
│  □     │ Vendor Note │ NO_VALID_MAPPING │ [No match]          │ --       │ SLM       │
│                                                                                      │
│ Every row editable/selectable for correction.  No per-row 'Approve' requirement.     │
│                                                                                      │
│ [Re-run Mapping (confirm)]                            [APPROVE FILE MAPPING]         │
│                                        (disabled until blockers resolved + validation)│
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Actual full grid must retain the frozen EIGHT columns, in order:**
`Select | Raw Col | Standardized Col | Top-K Candidates | LOB Target | Tier Used | Reasoning | Status`.

- `Raw Col` immutable. Existing Top-K chips, ranking, reasoning, filters, and provenance survive.
- All confirmed headers from the sheet appear; **no partial successful approval**.
- Model labels: `Tier 0`, `Tier 1`, `Tier 2`, `Tier 3`, `JEV`, `Qwen / Local Reasoner`, `Manual`, `No Mapping`; `Semantic` is a retrieval stage, not a final automatic mapper on its own.
- Example of an escalated row: final label **Qwen**, with JEV attempt visible in details/provenance; do not double-count it as two final resolutions.
- Show **mapping progress and failures** (memory conflicts, unavailable semantic index, timeout, invalid model response). Failed rows stay reviewable, not silently approved.
- `Save Draft` is optional persistence of current edits, **not approval**.
- One `APPROVE FILE MAPPING` action initiates full-sheet backend validation and commits approval for the exact current revision atomically. Reviewer does not click Approve on 30 separate rows.
- On manual override, final `tier_used = manual`, while AI recommendation and original source remain in audit/provenance.
- Manual mapping is available if optional models unavailable.
- Recommendation source is not auto-saved/auto-approved by a model.

## Screen E — Header Detection History (all cards independently editable)

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ HEADER DETECTION HISTORY                                                             │
│ Search [filename/sheet/roster]  Status [All ▼]    LOB Output [MEDICAID ▼]             │
│ [2 Headers Saved]  [1 Rejected]  [1 Draft/Needs Confirmation]                        │
│                                                                                      │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ MEDICAID_TX_R1001_Aetna_DEMOGRAPHICS_20261018T090000.xlsx                        │ │
│ │ [✓ HEADERS SAVED]  Sheet: Provider_Demographics | Row 5 | 30 headers | Rev H3     │ │
│ │ Saved: 18 Oct 2026                                                               │ │
│ │ [View Headers] [EDIT HEADERS ✎] [Headers Excel] [Headers JSON]                   │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ MEDICAID_TX_R1001_Aetna_LOCATIONS_20261018T090000.xlsx                          │ │
│ │ [✕ SHEET REJECTED]  Rejection: unsuitable worksheet | 18 Oct 2026               │ │
│ │ [Rejection Details] [REOPEN / EDIT ↻]                                           │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Edit Headers** opens the correct sheet/revision in Screen B/C; allow change of selected header row, re-extraction, and a new `Save Header`. If a mapping references an older header revision, warn before committing a different active extraction; never orphan/delete historical mappings. Same re-extracted structure may permit reuse, but only after backend identity/version checks.

**Reopen rejected sheet** requires explicit reviewer action, reason and audit. It affects **only** that sheet; reopen should return to pending/draft detection, not automatically restore approved mappings.

History cards are navigational summaries. **Do not inline-edit ID, immutable filename, audit timestamps, or past approved versions.** The phase editor creates a **new active revision**.

## Screen F — Mapping History (all cards independently editable)

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ MAPPING HISTORY                                                                      │
│ Search [filename/sheet/roster]  Status [All ▼]   LOB Output [MEDICAID ▼]              │
│ [1 Approved]  [1 Under Review]  [0 Failed]                                           │
│                                                                                      │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ MEDICAID_TX_R1001_Aetna_DEMOGRAPHICS_20261018T090000.xlsx                        │ │
│ │ [✓ MAPPING APPROVED]  Sheet: Demographics | 30 cols | Rev M2 | 18 Oct 2026      │ │
│ │ Resolution: Tier0 8 | Tier1 3 | Tier2 5 | Tier3 4 | JEV 6 | Qwen 3 | Manual 1 │ │
│ │ [View Mapping] [EDIT MAPPING ✎] [Metrics] [Mapping Excel] [Mapping JSON]          │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ MEDICAID_TX_R1001_Aetna_ENROLLMENT_20261018T090000.xlsx                         │ │
│ │ [● UNDER REVIEW]  18 cols | 15 resolved | 3 need review | Rev M1               │ │
│ │ [CONTINUE EDITING →] [View Run Details] [Draft Metrics]                         │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Edit Mapping on approved card:** copy/branch approved state into **new draft revision**, keep old approved snapshot and exports immutable, update via normal review workflow, approve entire **new sheet revision** to supersede current one. Do not silently mutate approval timestamps, history or Tier-3 approved truth.

**Continue Editing on draft:** reopen same mapping run/revision with optimistic concurrency; do not re-trigger AI automatically.

Rejected-before-mapping sheets **do not appear as mapping runs** in Mapping History. They remain visible in Header Detection History.

## Screen G — Mapping Metrics and phase-specific exports

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ MAPPING METRICS    Demographics / M2 / Approved                                     │
│ Processed: 30   Resolved: 30   No Mapping: 2   Needs Review: 0   Blocked: 0         │
│                                                                                      │
│ Final Resolution Source                         Model calls / escalations          │
│ Tier 0  ████████ 8                              JEV called: 9                     │
│ Tier 1  ███      3                              JEV final: 6                      │
│ Tier 2  █████    5                              Escalated to local model: 3      │
│ Tier 3  ████     4                              Local model final: 3              │
│ JEV     ██████   6                              Timeouts / errors: actual        │
│ Qwen    ███      3                              Durations: p50/p95 when available│
│ Manual  █        1                                                                │
│                                                                                      │
│ Header Exports: [Excel] [JSON]    Mapping Exports: [Excel] [JSON]                    │
│ Review record: who approved / timestamp / revision / policy versions                │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

Metrics must distinguish: **final source of recommendation**, **all model calls attempted**, and **human overrides**. No double-counting in final distribution; e.g. `sum(final resolution categories)=mapped/no-map outcomes` where defined, and unresolved/blocked shown separately.

**No invented latency, model accuracy, confidence calibration or unsupported export content.**

---

# 5. Button, status, and persistence contract

| View | Control | Enabled when | Backend result / persistence | Navigation / display |
|---|---|---|---|---|
| Workspace | Upload Workbook | Valid file/context | Existing upload; discover sheets, create stable sheet work items (idempotent) | New card per sheet |
| Workspace | Header Detection | Sheet pending/reopened/needs edit | Read-only navigation | Screen B |
| Workspace | Manual Mapping | **Current sheet header revision explicitly SAVED**; sheet not rejected | Find/create idempotent mapping job, resume if exists | Screen D |
| Header Detection | Reject File | Before extraction, or before final save; authorized sheet | Persist *sheet-level* rejection reason, actor, time + audit | Back to cards; red card |
| Header Detection | Suggested row selection | Preview ready | UI choice only | Bold highlighted row; override allowed |
| Header Detection | Extract Headers | Valid sheet/row; no concurrent run | Save/return extraction **draft**; do not confirm | Screen C; five-row viewport |
| Header Detection | Save Header | Extraction draft is current, non-empty, valid, unchanged | Commit confirmed revision and event | Back to cards; green; enable mapping |
| Header Detection History | Edit Headers | Sheet exists and editable | Create/reopen header edit revision; preserve prior | Screen B/C |
| Header Detection History | Reopen/Edit rejected | Explicit action + reason; eligible | Audit reopened sheet, leave siblings unchanged | Screen B |
| Header Detection History | View / Headers Excel / JSON | Existing saved revision | Read/export **confirmed headers only** | Preview/download |
| Mapping Review | Save Draft | Any valid draft with changes | Persist edits with revision checks; no approval | Stay |
| Mapping Review | Re-run Mapping | User confirmed; safe current header revision | New run/revision, preserve earlier evidence | Show progress |
| Mapping Review | Approve File Mapping | All headers resolved or explicitly no-map; no hard blockers; human confirmation | Single atomic transaction for sheet mapping approval | Approved card/history |
| Mapping History | Continue Editing | In-progress draft | Reopen current draft; no implicit AI | Screen D |
| Mapping History | Edit Mapping | Already approved | New **draft revision** derived from approved snapshot | Screen D; old approved remains |
| Mapping History | Metrics | Run has results | Real provenance aggregation | Screen G |
| Mapping History | Mapping Excel / JSON | Revision **approved** | Export exact approved snapshot | Download |

Button requests must give loading/disabled/error feedback. Prevent double-clicks and duplicate jobs/approvals. Backend guards are authoritative even when called via direct API.

### Export freeze

| Export | Eligible event | Content |
|---|---|---|
| Headers Excel | `Save Header` committed | Confirmed raw headers, sheet identity, position, revision, optionally selected parent/child representation only if supported |
| Headers JSON | Same | Machine-readable equivalent |
| Mapping Excel | **Approve File Mapping** committed | Approved raw→canonical→LOB Target mapping, final tier, reasoning summary, status, revision |
| Mapping JSON | Same | Machine-readable equivalent |
| Metrics | Mapping run completed | Draft clearly labelled; approved snapshot frozen on approval |

If the deployed app only provides CSV mapping export, Codex must implement the requested Excel/JSON outputs **additively** and preserve existing CSV/export routes and callers. Do not claim final roster transformation is implemented merely because mapping Excel is generated.

---

# 6. Multi-sheet upload/discovery contract

### User-required filename format

`LOB_STATE_ROSTERID_ProviderName_SHEETTYPE_DATETIME.extension`

Examples:
```text
Original:  MEDICAID_TX_R1001_Aetna_20261018T090000.xlsx

Child A:   MEDICAID_TX_R1001_Aetna_DEMOGRAPHICS_20261018T090000.xlsx
Child B:   MEDICAID_TX_R1001_Aetna_ENROLLMENT_20261018T090000.xlsx
Child C:   MEDICAID_TX_R1001_Aetna_LOCATIONS_20261018T090000.xlsx
```

Rules:
1. **Very first workflow action** after a valid workbook is uploaded/opened = sheet discovery; create one independent sheet work item/card for every relevant worksheet **before starting header detection**.
2. Physical workbook is stored **once**. Child `filename` is a **logical display/export name** unless a later explicitly approved requirement needs independent physical XLSX copies. All cards retain `parent_file_id`, `source_sheet_id`, source sheet name/order and stable logical-sheet identity.
3. `SHEETTYPE` uses a **configured deterministic sheet-type assignment** when known; otherwise expose reviewer selection with status `SHEETTYPE_REQUIRED`. Never invent unknown sheet types or falsely imply a guess is confirmed.
4. Sheet names may contain spaces/slashes/duplicates/Unicode. Sanitize only display/export filename components; keep original sheet name exactly. Stable sheet identity must come from IDs (not display filename), avoiding collisions.
5. Repeated opening/refreshing/updating sheet discovery **must not create duplicate cards**.
6. Rejected sheets remain visible in header history and parent workbook relationships.
7. One sheet can be approved while another is pending or rejected; no parent-level approval is implied.
8. Single-sheet XLSX and CSV still supported. For one-sheet inputs preserve current filename convention unless existing behavior explicitly requires a sheet-type suffix.
9. Workbooks with large sheet counts require bounded discovery/pagination/virtualization if performance warrants; no silent skipped tabs.
10. Formula-only, empty, hidden or malformed sheets need an explicit supported-scope policy reported in preflight, not guessed by the model. Invalid sheet must not reject valid sibling sheets.
11. Filename-derived `source_lob` is distinct from selected `LOB Output`; preserve existing business-context logic and do not rewrite mapping target semantics as part of naming.

### Workbook/sheet status example

```text
Parent workbook ID: F100
  ├── Sheet work item S101  DEMOGRAPHICS  [Headers Saved] [Mapping Approved]
  ├── Sheet work item S102  ENROLLMENT    [Headers Saved] [Under Review]
  └── Sheet work item S103  LOCATIONS     [Sheet Rejected]

Reject S103 → ONLY S103 changes; F100, S101, S102 remain intact.
```

---

# 7. Bulk mapping engine requirements (CR-002)

### Concept

**"Run in bulk" means one coordinated sheet job for all confirmed headers, not "send all headers into one uncontrolled prompt".**

```text
CONFIRMED SHEET REVISION (N headers)
            │
            ▼
     Job idempotence / snapshot
            │
            ▼
     Tier 0 / Tier 1 / Tier 2 / Tier 3
       - file-level probes where applicable
       - indexed/bulk retrieval
       - per-header provenance and conflicts
            │
            ├── resolved → guardrails / draft
            │
            ▼ unresolved only
     Semantic embeddings (batched when supported)
            │
     Top-K candidates per header
            │
            ▼
     JEV decision per unresolved header
     (bounded concurrency, if enabled/available)
            │
        ┌───┴──────────┐
       clear         uncertain/error
        │                │
        │                ▼
        │        Local reasoner (LangChain→Ollama)
        │        per-header structured output, bounded concurrency
        └────────┬───────┘
                 ▼
         Phase 9 deterministic governance
                 ▼
         one mapping-draft result set
                 ▼
         reviewer edit / resolve
                 ▼
         ONE ATOMIC SHEET APPROVAL
```

### Required behavior

- Resolve Tier 0–3 in frozen priority; **memory conflict stops automatic inference for affected rows** and requires review, not JEV/Qwen fallback.
- Do **not** call JEV/Qwen on memory hits, unavailable semantic index, or empty Top-K.
- Exact business canonical decision constrained to Top-K or `NO_VALID_MAPPING`/`NEEDS_REVIEW`.
- JEV optional hosted bounded-choice layer, privacy-minimized; Qwen local via **FastAPI→LangChain→Ollama**. If installed local model differs from the original `Qwen3-8B`, audit actual configured tag and report it—do not invent availability.
- Original initial JEV→local escalation defaults: top probability `<0.80` or top-vs-runner-up margin `<0.10`, plus JEV disabled/unavailable/invalid/needs-review. These are routing defaults, **not** file-approval permissions.
- Start with **one header per decision**, orchestrated across the file with configured queue/concurrency/backpressure. JEV service batching only if provider API explicitly supports it and preserves independent choices. A Qwen 5–10-header microbatch is **not** authorized until evaluated against per-header baseline for omissions, false maps, latency, memory and prompt contamination; introduce feature flag/benchmark if later approved.
- Embedding requests may be batched; exact cosine/NumPy retrieval and SQL storage remain unless independently approved.
- Server stores/reports each row's model source, candidate IDs/ranks, version, routing/fallback reason, attempts, latency where observed, and compact evidence. Do not persist model chain-of-thought.
- A single malformed model output must not poison other headers; one validated retry where specified then `needs_review`.
- Job should report `total, processed, resolved, unresolved, failed, stage counts`; progress survives reload where persisted. For concurrency use stable request/job idempotency keys, timeouts, no duplicate provider calls on accidental second click.
- Row proposals are **draft** until reviewer approves the whole sheet; manual corrections allowed for any row.
- Backend deterministically derives final `LOB Target` from canonical + configured output schema; AI must **never independently choose the target**. If actual deployed DB still implements old semantics, report as separate CR dependency and block claims that the new target behavior is implemented.
- Do not trigger inference when showing file cards/history/metrics or when merely viewing confirmed headers.
- **Actual review is manual**, not an AI auto-approval threshold. One approve action is a human attestation of the reviewed sheet snapshot.

### Example trace (illustrative)

```text
Confirmed headers = 50
Tier0–3 resolved   = 28
Unresolved         = 22
Semantic Top-K     = 22
JEV final          = 14
Qwen escalated     =  8
Qwen mapped        =  6
Needs Review       =  2
              ↓
Reviewer fixes those two + inspects other 48
              ↓
Approve File Mapping (single click)
              ↓
50 header decisions approved atomically for sheet revision
```

Numbers are **illustrative**, not performance predictions.

---

# 8. File-level approval and edit rules

### Approval eligibility

For the sheet's **same active confirmed extraction revision**:

- All current headers have one final selected decision: valid canonical + valid target OR explicit `NO_VALID_MAPPING`.
- `needs_review`, stale catalogue/index provenance, memory conflicts, invalid target, hard guardrail block, missing header, and unhandled processing failures are not silently approved.
- The reviewer can inspect every header; **do not require an `Approve` click per row**.
- Before final approval show confirmation with filename/sheet/revision, header count, no-map count, manual overrides, unresolved count, and applicable warning/soft-rule overrides.
- Server revalidates snapshot, revision and active catalogue rules and records reviewer identity, timestamp, audit, decision versions and immutable approved snapshot.
- Approval is **all-or-nothing**: no 29/30-row partial approvals.
- If another session edited the draft, return a conflict and require refresh/review—not last-write-wins.
- After approval, memory/registry learning follows the **existing human-governed staging/approval process**; do not automatically put model suggestions into global Tier 3 registry.

### Edit/revision transitions

```text
Saved Headers H1 ── Edit Headers ──> H2 draft ── Save Header ──> H2 confirmed
      │                                                       │
      └─ previous mapping M1 remains in history               │
                                                              ▼
                                                   new mapping job/review M2

Approved Mapping M2 ── Edit Mapping ──> M3 draft ── Approve Sheet ──> M3 approved
         │                               │
         └─ remains available            └─ not silently approved while being edited
```

For edit of already-approved mapping, **never mutate the historical approved revision**. If relevant reusable memory references former approved mapping, preserve compatibility and use existing supersession/version policy. Reject/Reopen only selected sheet.

### Required audit events (logical, adapt to actual schema)

`sheet_discovered`, `sheet_rejected`, `sheet_reopened`, `header_row_selected`, `headers_extracted_draft`, `headers_saved`, `headers_revised`, `mapping_run_started`, `mapping_run_completed`, `mapping_row_edited`, `mapping_draft_saved`, `mapping_sheet_approved`, `mapping_approval_superseded`, `mapping_rerun_requested`, `export_generated`.

Event payloads must be privacy-safe and version-linked.

---

# 9. Database and indexing strategy (SQL Server)

**Do not assume these logical tables physically exist.** Start with a READ-ONLY audit of `agent_parser`, reuse existing names where possible, and propose only strictly needed additive changes.

### Existing records to retain/reuse where possible

```text
source_files
    │ 1:N
    ▼
source_sheets  (or equivalent stable logical work-item identity)
    │ 1:N extraction revisions
    ▼
source_headers (one row / extracted position / revision; duplicate names allowed)
    │ 1:N mapping revision decisions, if revision model requires
    ▼
mapping_decisions + audit_events

Memory / catalogue / embeddings / approved history remain intact.
```

### Logical additions to consider ONLY IF missing

| Need | Logical persistence option |
|---|---|
| Stable per-sheet work item | Existing `source_sheets` ID + status; additive sheet-work-item table only if unavoidable |
| Header confirmation | `confirmed_at/by`, active extraction revision pointer, or audit-backed state projection |
| Sheet rejection | status/reason/actor/time per sheet, with immutable event |
| Per-sheet mapping job | job id, sheet ID, extraction revision, status, progress, model config/version and timestamps |
| Mapping sheet approval | approved sheet mapping revision ID, approved_by/at, row count/snapshot hash, state |
| Logical filename/sheet type | deterministic metadata derived from existing filename + sheet type; persist user confirmed type |
| Metrics | derive from immutable results/provenance; optional cached summary if performance warrants |

**Default:** don't create duplicate header rows on every page load, retry or repeated click. Preserve past extraction revisions where audit references them; DB size should scale approximately with `(files × sheets × headers × legitimate revisions)`, not uncontrolled retries.

### Index candidate investigation (not automatic DDL)

| Query/use | SQL Server approach |
|---|---|
| List sheet cards by source/context/status/recent | Nonclustered composite covering indexes based on actual WHERE/ORDER BY |
| Active headers for sheet/revision | Composite index on sheet/extraction revision/column position |
| Sheet mapping draft/revision | Index on sheet work item + mapping revision |
| Tier 0 fingerprint | B-tree index on versioned fingerprint and context |
| Tier 1 context | Composite index on LOB/state/roster/provider (actual lookup key) |
| Tier 2 overlap | Prefilter fingerprints + indexed normalized-header tokens if benchmarked |
| Tier 3 approved header | Composite normalized-header + scope/approval/version key |
| Long descriptive alias search | SQL Server **Full-Text Search** only if useful after workload testing |
| Semantic Top-K | Preserve embeddings + NumPy exact cosine baseline unless benchmark justifies new index |

**PostgreSQL GIN is not a SQL Server index type.** SQL Server Full-Text Search supports inverted text indexes; it does not replace exact lookup/composite indexes or vector similarity. Measure actual query plans, lookup selectivity, row counts, read/write cost and performance before adding an index.

### SQL migration controls

- no DROP/TRUNCATE/DB recreation/reset/reseed of `agent_parser`;
- schema additions versioned/idempotent/reversible where practical;
- preserve existing foreign keys, historical mapping decisions, memory and audit;
- backfill statuses from **verifiable** existing facts, never infer a false approval;
- no automatic eager backfill of all historical sheets/jobs without approval;
- rollback path/backup before migrations;
- versioned uniqueness for work items (parent upload + stable source sheet identity), extraction revision, mapping job idempotency, and approval revision;
- performance tests over reasonably large synthetic file counts;
- schema/migration approval separate from UI approval.

---

# 10. Existing UI/routes/API integration requirements

Codex must discover exact names and document:

```text
UI file card → existing upload / discovery endpoint → parent file + sheet records
Header Detection → existing preview/extraction endpoint → extraction draft
SAVE HEADER → confirm saved extraction endpoint (reuse/create)
Manual Mapping → ensure job / get result endpoint (reuse/create)
File Review → save draft + approve entire sheet endpoint (reuse/create)
Header History / Mapping History → version-filtered query endpoints
Exports → phase-specific XLSX/JSON (retain legacy CSV)
```

Any proposed new endpoints must:
- be additive or versioned; preserve existing callers;
- use stable IDs rather than filename as PK;
- enforce server-side sheet/active-extraction/mapping revision guards;
- be retry/idempotency safe;
- never allow cross-sheet rejection, approval, or data leakage;
- validate `lob_target` under the active configured output schema (do not infer through JEV/Qwen);
- provide error codes that drive precise UI messages.

React implementation remains strictly functional: module-level composable functions, functional components/hooks, pure derived state, no custom service/repository/provider/manager classes. Reuse CR-001 components and existing handlers before creating new ones.

---

# 11. Error/edge-case matrix

| Scenario | Expected behavior |
|---|---|
| Rejected sheet among 3 sheets | Only selected sheet red; other 2 remain active |
| Reject before extraction | Reason required; immediate auditable sheet rejection |
| Attempt to map after Extract but before Save Header | Disabled in UI; denied by backend |
| Header row changed after Extract | Save blocked until re-extraction of selected row |
| 30+ headers | Header preview shows 5-row internal scroll area |
| 250-character header | Complete raw string preserved; UI may wrap/expand |
| Reopen Header History edit | New/superseding extraction revision; old mapping history preserved |
| Reopen approved mapping edit | New mapping draft revision; old approved snapshot remains |
| Multisheet duplicate names/collisions | Stable sheet IDs + safe unique logical display names |
| Refresh during mapping run | Read status from persisted job, do not spawn duplicate |
| Two users/tabs approve same revision | Conflict/idempotent safe handling; one approval event |
| JEV unavailable/disabled | Local reasoning if available; otherwise human Top-K/manual |
| Qwen unavailable | Human review; no fake inferred answer |
| Memory conflict | Row BLOCK/Needs Review based on guardrails; no unsafe fallthrough |
| No valid canonical | Explicit `NO_VALID_MAPPING`, confirmed in whole-sheet review |
| Backend rejects stale header revision | Show actionable refresh/restart; no partial writes |
| Historical exports | Export exact revision, not latest mutable draft |
| Empty/invalid sheet | Sheet-level rejection/retry; never reject valid siblings |
| Unknown SHEETTYPE | Require deterministic selection/confirmation before final logical name |
| Sheets with parent/child headers | Do not assert multi-row parsing works unless independently implemented/tested |
| File with single worksheet / CSV | Existing support preserved; one work item |
| Mapping run partway failed | Persist progress; show retry/review with no duplicate successful rows |

---

# 12. Test and acceptance matrix

Use synthetic healthcare-like fixtures only. Tests must prove actual UI→API→DB wiring, not just isolated functions.

| ID | Acceptance criterion | Test type |
|---|---|---|
| AC-01 | Existing CR-001 navigation still works; new sidebar has Header Detection History and Mapping History without duplicate old menu | RTL + Playwright |
| AC-02 | Multi-sheet upload yields one independent card per worksheet at first open, no duplicate physical workbook storage/cards | pytest + Playwright |
| AC-03 | Display filenames follow `<LOB>_<STATE>_<ROSTERID>_<Provider>_<SHEETTYPE>_<DATETIME>` and source sheet identity preserved | pytest |
| AC-04 | Reject File visible before extraction; captures reason; rejects **only selected sheet**, not parent/siblings | pytest + Playwright |
| AC-05 | Suggested header row has bold, unmistakable background and explicit selection indication; user can override | RTL + Playwright |
| AC-06 | Extract shows internally scrollable viewport of **at most 5 header rows**; rest reachable without scrolling whole page | RTL + Playwright |
| AC-07 | Long headers and duplicate source headers remain unmodified in persistence/export | pytest + Playwright |
| AC-08 | Extract yields unconfirmed draft; Manual Mapping remains disabled | pytest + Playwright |
| AC-09 | Save Header persists confirmed active revision, returns to file cards, displays green, enables Manual Mapping | pytest + Playwright |
| AC-10 | File card lifecycle/progress and phase export buttons reflect persisted milestones after reload/restart | pytest + Playwright |
| AC-11 | Enter Manual Mapping on first confirmed sheet launches/resumes a **single** coordinated bulk job processing all headers | pytest + Playwright |
| AC-12 | Tier 0–3 hits bypass unnecessary models; misses enter semantic Top-K/JEV/Qwen routing correctly | pytest integration |
| AC-13 | Models decide only canonical IDs/abstentions; deterministic target resolution and Phase 9 guardrails still enforced | pytest |
| AC-14 | JEV/Qwen/Tier/manual labels and attempt-vs-final metrics are accurate and auditable | pytest + RTL |
| AC-15 | Reviewer can edit every proposed header mapping, save draft, and approve the **entire sheet once**; no per-row Approve required | pytest + Playwright |
| AC-16 | Any unresolved, blocked, stale or conflicted current row prevents whole-sheet approval with actionable errors; no partial commit | pytest + Playwright |
| AC-17 | Header Detection History uses editable sheet cards with correct view/edit/reopen rejection actions | RTL + Playwright |
| AC-18 | Mapping History uses editable sheet cards; continuing a draft does not rerun model; editing approved creates new draft revision | pytest + Playwright |
| AC-19 | Previous approved exports/decisions remain immutable; supersession/history/audit valid after edit | pytest integration |
| AC-20 | Header Excel/JSON only after Save Header; mapping Excel/JSON only after sheet approval; content refers to correct sheet/revision | pytest + Playwright |
| AC-21 | Metrics show actual Tier0–3, JEV, Qwen, Manual, no-map, attempted/escalated counts and errors without double counting | pytest + RTL |
| AC-22 | Refresh, Back, duplicate clicks, concurrent approval and stale deep-link guards are correct | pytest + Playwright |
| AC-23 | SQL Server index recommendations justified by actual query plans; no unsupported GIN DDL | explain/benchmark report |
| AC-24 | App retains current catalogue, memory, existing APIs/data, functional programming and privacy requirements | regression + audit |
| AC-25 | Tests report true PASS/PARTIAL/FAIL/SKIPPED, never mock-only features claimed as working | implementation evidence |
| AC-26 | Sheet-level status/edit/approval persists and never unintentionally mutates sibling sheet state | pytest + Playwright |

### Required browser test journeys

**Journey J1: Saved headers**
Upload synthetic multi-sheet → sheet discovery → select Demographics → suggested row highlighted → Extract → scroll 5-header panel → Save Header → dashboard green → Manual Mapping enabled.

**Journey J2: Sheet rejection**
Open Locations → Reject before Extract → reason → red sheet card → sibling Demographics unaffected → Header Detection History shows rejection → Reopen/Edit restores only Locations to pending.

**Journey J3: Bulk mapping/approval**
Manual Mapping first entry → actual Tier/semantic/JEV/local model (when configured) → progress/status → all headers shown → edit one ambiguous mapping → `NO_VALID_MAPPING` for vendor metadata → Save Draft → Approve entire sheet once → approved card/history/exports/metrics.

**Journey J4: Editable approved history**
Mapping History → approved card Edit Mapping → new draft M(n+1) → old approved snapshot still available → edit → approve new revision → verify audit and export versioning.

**Journey J5: Header revision invalidation**
Header Detection History → Edit Headers → change header row → new extract → Save Header → stale prior mapping not offered as current without validity check → historical approved data preserved.

**Journey J6: System recovery**
Reload during job; reopen same run; test JEV unavailable and local model unavailable; manual decision remains possible and no fake provider label appears.

### Tests by layer
- **pytest:** sheet identity/state, idempotence, statuses, extraction/mapping revision ownership, transaction rollback, history, indexes/schema constraints, metrics, model routing, fallback, provenance, exports.
- **Vitest + RTL:** card status colors+text, five-row scroll box, selected suggestion emphasis, disabled/enabled controls, visible error/loading/empty states, back/unsaved edits, edit histories.
- **Playwright:** all six journeys in safe isolated test DB/fixtures. **Never** run destructive seed/reset/E2E commands against business DB.

---

# 13. Implementation order and delivery controls

```text
P0  READ/VERIFY deployed code + DB + CR-001
    → approved impact report, rollback and setup prerequisites
        │
P1  stable sheet work items / discovery + filename identity
        │
P2  Header Detection UX / Reject File / 5-row scroll /
    suggested-row emphasis / Save Header & confirmation
        │
P3  editable Header Detection History / sheet revision management
        │
P4  persisted bulk mapping job + progress / safe batching /
    semantic-JEV-local routing + per-header drafts
        │
P5  one atomic sheet-level mapping approval + revisions
        │
P6  editable Mapping History / phase-specific exports / metrics
        │
P7  end-to-end regression and performance/DB index evaluation
```

**Cross-cutting:** maintain CR-001 screen separation, source LOB vs final LOB Target semantics, privacy, history and functional-programming constraints.

**Do NOT**:
- re-run Phase 1–10 implementation;
- recreate `agent_parser`;
- drop tables or remove historical decisions;
- hardcode model decisions or demo metrics;
- send full healthcare roster rows or PHI/PII to hosted JEV;
- write global Tier 3 registry directly from a model;
- force physical XLSX splitting unless separately required;
- silently change any older code to a different output schema;
- put all unresolved headers into one unbounded LLM prompt;
- auto-approve a file without an explicit human click.

## Final deliverables Codex must provide

1. P0 impact report and exact actual file/route/table inventory.
2. List of changed/added files, and approved additive SQL migrations if needed.
3. Screenshots for Screens A–G at relevant statuses, plus before/after behavior.
4. Real browser evidence of J1–J6 and per-sheet reject/edit/approve logic.
5. pytest, Vitest/RTL, Playwright results, including skipped prerequisites.
6. Database lifecycle + index query plans where applicable.
7. Actual tier/JEV/Qwen provenance and metrics demonstration (mock explicitly marked).
8. Audit and version-preservation evidence for approved history.
9. AC-01 through AC-26 PASS/PARTIAL/FAIL with code and test references.
10. Confirmation no unrelated code, schema, seed or old business records were changed.

**Stop for user approval** before risky DB schema alterations, destructive operations, or any unresolved product semantics. Implementation may proceed in approved slices only after preflight.

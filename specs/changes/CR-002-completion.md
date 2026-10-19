# CR-002 completion and verification

Implemented on 18 October 2026 from baseline `11463f7`. The supplied archive contains one coordinated CR-002–004 contract. This implementation delivers CR-002 bulk processing with the sheet confirmation, review, history and export boundaries it depends on. CR-001 screen separation remains in place.

## Use it

Open http://127.0.0.1:5173 and refresh the browser.

```text
Header Detection History: workbook upload → one card per sheet
  → Header Detection → Extract Headers (draft)
  → Save Header → Header Detection History
  → Mapping Workspace: observe completed stages / open Mapping History
  → Manual Mapping (one persisted bulk job)
  → correct exceptions → Save Draft
  → Approve File Mapping (one whole-sheet human approval)
  → Mapping History / metrics / approved Excel or JSON
```

Existing uploads require **Save Header** once. Migration does not pretend that an old extraction was reviewer-confirmed. Reject/reopen affects only the chosen sheet. Editing an approved mapping creates a new draft revision; the old approved snapshot/export stays unchanged.

## Implementation inventory

| Area | Actual files / persistence |
|---|---|
| Header confirmation and sheet lifecycle | `backend/app/services/sheet_workflow.py`; existing `source_files`, `source_sheets`, `source_headers` |
| Persistent bulk orchestration | `backend/app/services/bulk_mapping.py`; existing memory, semantic retrieval and bounded reasoning functions |
| New API | `backend/app/api/sheet_workflow.py`; registration in `app/main.py` |
| Atomic approval | existing `db/mapping_decisions.py`, policy checks, audit and approved-memory projection; one transaction owned by the sheet approver |
| Additive migration | `backend/migrations/012_sheet_mapping_workflow.sql` |
| UI | existing Workspace/HeaderDetection/navigation; new `BulkMappingReview.tsx`, `SheetMappingHistory.tsx`, `sheetWorkflowApi.ts` |
| Tests | `test_cr002_sql.py`, `BulkMappingReview.test.tsx`, `e2e/cr002.spec.ts`, synthetic `fixtures/cr002-workflow.xlsx`; superseded assertions updated in existing tests |
| Existing behavior retained | Eight grid columns; canonical/allowed-target dropdown controls without per-cell search; Top-K chips; details/provenance; filtering; legacy history/audit and CSV APIs |

### New tables

| Table | Stores |
|---|---|
| `sheet_workflows` | Confirmed revision, rejection/reopen reason, confirmed sheet type, optimistic state version |
| `header_confirmations` | Immutable confirmed header snapshots per sheet/extraction revision |
| `sheet_mapping_runs` | Mapping revision, progress/checkpoints, proposals, model config without keys, approved immutable snapshot |

There is no historical backfill, reset, reseed, catalogue rewrite, vector rebuild or business-record cleanup on the working DB. The existing single selected-sheet flag remains legacy selection metadata; workflow validity is now checked independently for each sheet.

### Actual API inventory

All routes below start with `/api`.

| Method/path | Purpose |
|---|---|
| `GET /sheet-cards` | Output-filtered, paged workbook discovery projected into sheet cards |
| `GET /files/{file}/sheets/{sheet}/workflow` | Authoritative sheet milestones/revision |
| `POST .../workflow/confirm`, `/reject`, `/reopen` | Explicit confirmation/rejection/reopening with version checks |
| `GET .../workflow/confirmations` | Saved header revision metadata |
| `GET .../workflow/headers-export?revision=N&format=json\|xlsx` | Confirmed header export; no source samples |
| `POST .../workflow/runs` | Idempotent ensure/resume; explicit edit or rerun creates a new revision |
| `GET /sheet-runs` | Mapping revision history |
| `GET /sheet-runs/{run}` | Persisted results/progress and real metrics |
| `GET /sheet-runs/{run}/validation` | Current deterministic guardrails or frozen approved validation |
| `PUT /sheet-runs/{run}` | Optimistic draft edits; never approval |
| `POST /sheet-runs/{run}/approve` | Human-attested atomic full-sheet approval |
| `GET /sheet-runs/{run}/export?format=json\|xlsx` | Exact approved revision export |

Existing upload, preview, extract, memory, semantic, reasoning, catalogue, policy and legacy history routes remain. Legacy per-row writes cannot bypass approval on a managed sheet that has a mapping run.

## Inference and recovery

- One sheet job, **bounded multi-header requests** (JEV up to 4 independent questions; Qwen up to 3 unresolved headers), one active worker across server instances, queue capped at 20 pending/running jobs.
- Memory Tier 0–3 remains first. Hits skip models; conflicts require manual resolution. Only true unresolved rows with a usable Top-K enter the existing JEV→selective local Qwen route.
- Existing privacy-minimized prompts, routing thresholds, model schemas and final target semantics remain. Targets come from catalogue/output configuration; optional human alternatives must be allowed.
- Batched local query embeddings; independent cosine Top-K per eligible header.
- A validated local output gets at most the existing one retry. Actual invocation attempts are counted separately from final source distribution.
- Results/checkpoints survive reload. A row left in-flight by process failure is marked as an unknown outcome and requires review; the app does not silently repeat a potentially charged call. Remaining pending rows can resume.
- Approved metrics/exports are frozen. Manual corrections retain earlier advice as provenance. Models never approve mappings or write directly into the global registry; discoveries retain the existing pending Tier-3 staging path.
- Installed tags checked read-only: `qwen3:8b`, `qwen3-embedding:0.6b`. JEV remains configured/enabled on the working app. No paid model calls were made for implementation/testing; browser and SQL provider responses are explicitly synthetic, not live quality certification.

## Validation evidence

Final counts are recorded below after execution. Full logs and screenshots stay local under ignored `.local/cr002-tests/`; they contain synthetic test inputs.

| Check | Result/evidence |
|---|---|
| Full backend + SQL regressions | **401 passed**; `backend-all.log` and `backend-all.xml` |
| Targeted real SQL/API workflow tests | **10 checks** in `backend-final.log`; confirmation, independent sheets, atomic approval, immutable exports, stale edits, model outage, memory bypass |
| UI components/unit tests | **90 passed**, `ui-final.log` |
| Playwright journeys J1–J6 | **6 passed**, `browser-final.log` / `browser.json` |
| TypeScript + production UI build | **PASS**, `build.log` |
| Ruff and whitespace | **PASS**, `lint.log`; `git diff --check` |
| Working app smoke / data preservation | `working-db-verification.json` |

The full suite also exercises original routing/schema/privacy/governance behavior.

Browser screenshots: [A dashboard](../../.local/cr002-tests/A-sheet-dashboard.png), [B row suggestion](../../.local/cr002-tests/B-suggested-row.png), [C draft preview](../../.local/cr002-tests/C-draft-header-preview.png), [D mapping review](../../.local/cr002-tests/D-bulk-review.png), [E header history](../../.local/cr002-tests/E-header-history.png), [F mapping history](../../.local/cr002-tests/F-mapping-history.png), [G approved metrics](../../.local/cr002-tests/G-approved-metrics.png). These links resolve locally; screenshots are intentionally not committed.

### Acceptance trace

| Criteria | Status | Evidence |
|---|---|---|
| AC-01 | PASS | Navigation/component tests; all six browser journeys retain separated screens |
| AC-02–04 | PASS | SQL discovery/unknown type/sibling rejection tests; J1/J2 |
| AC-05–09 | PASS | HeaderDetection component tests; J1 measures internal five-slot viewport, explicitly overrides the suggestion, confirms saved state after reload |
| AC-10–11 | PASS | Persisted SQL job/idempotency tests; J3/J6 |
| AC-12–14 | PASS | Real SQL bulk retrieval with synthetic bounded model responses; memory hits bypass models; existing routing/privacy/schema regressions |
| AC-15–16 | PASS | SQL complete-sheet rollback and stale checks; J3; no per-row approval controls |
| AC-17–19 | PASS | Rejection/reopen and immutable snapshot SQL tests; J2/J4/J5 |
| AC-20 | PASS | SQL XLSX/JSON gates/content; J1/J3/J4; samples omitted from JSON and formula-like text never executed by XLSX export |
| AC-21 | PASS | Metrics component tests, source/attempt accounting, measured per-row durations, SQL provenance and frozen snapshot tests |
| AC-22 | PASS | SQL stale drafts/idempotent approval, original concurrent-editor regressions, dedicated concurrent sheet approval and interrupted checkpoint recovery; J5/J6 |
| AC-23 | PASS | Actual query plan and synthetic card-page benchmark below |
| AC-24–26 | PASS | Full regression suite, functional code, per-sheet SQL tests, before/after working-table fingerprints, explicit mock/live distinction |

### SQL plan and measured scale

The isolated database had **633 files, 870 sheets and 85 runs** when measured. Listing 50 workbooks returned 76 sheet cards in **189 / 111 / 115 ms** over three local runs. This is a local synthetic workload, not a production SLA.

Actual SQL execution plan used `IX_sheet_runs_extraction` for the latest sheet/extraction mapping-run lookup. `performance.json` and `sheet-run-actual-plan.xml` contain evidence. Existing active-header/fingerprint/context indexes are retained. No speculative full-text/vector/GIN indexes were added.

## Working database safety

A verified copy-only CHECKSUM SQL backup and Git baseline bundle were taken before changes. Paths/inventory are recorded in ignored `.local/cr002-preflight/`.

The working database is `agent_parser`; test suites are hard-pinned to **`agent_parser_cr001_test`**, with separate uploads and ports **8011/5181**. Do not run legacy default browser configurations against business data.

Immediately after testing/migration, before live use resumed, fingerprints matched every original business table; only the applied migration record was added and new workflow tables were empty. During final handover a live run was started on the pre-existing `MEDICAID_TX_R1203_ExampleCare_20261018T103000.xlsx` upload. Its confirmation/run/audit/pending discoveries were preserved. Final changes to original tables were limited to `audit_events` and `tier3_mapping_staging`, consistent with that live run. Original source files, all 141 headers, catalogue, vectors, approvals and existing memory remained fingerprint-identical.

Final source-file **and source-header** ID intersections between working and test databases were **zero**. No test records were added to `agent_parser`. All tests ran against the guarded separate database. The new live run is user activity, not a test fixture; it was not rolled back or cleaned up. JEV/Qwen activity in that run is independent of the zero-paid-call test harness.

To rerun this CR's tests, prepare the isolated DB first with `backend/scripts/cr001_environment.py prepare` under `DB_NAME=agent_parser_cr001_test`; run pytest with `RUN_SQL_INTEGRATION=1`, `RUN_CR001_SQL=1`, `RUN_CR002_SQL=1`, `LOCAL_ONLY=true`. Then run `npm run test:e2e:cr002` from `ui`, sequentially after SQL tests. Run `npm test` and `npm run build` there for UI checks.

## Deliberate boundaries

No new models, source-roster transformation, cloud deployment, eager historical backfill or calibrated automatic approval were introduced. Installed local models and configured hosted access were checked without paid live certification. Optional provider quality/availability still depends on the existing runtime/service; manual correction remains available after failures.


## User-reported fixes after CR-002 (18 October 2026)

The later explicit user request supersedes the pack's original single-header inference rule.

| Request | Delivered behavior |
|---|---|
| Distinct pages | Workspace displays phase milestones and refreshes status every 10 seconds. Header Detection History owns upload/header controls; Mapping History owns mapping review and exports. |
| Overflow | Content-sized nested cards, bounded grids/forms/buttons, internal table scrolling. All five pages and both editors checked at 1440, 1024 and 390 pixels; expanded metrics and legacy audit included. |
| Real batches | JEV multi-question HTTP requests; only uncertain/unavailable/invalid outcomes escalate to Qwen batches. Per-header validation, bounded candidate enums, durable pre-call checkpoints. |
| Stars | Top-K shows ★ JEV / ★ QWEN from saved proposals, including provenance fallback. |
| Header reuse | Same bytes + filename + output + sheet identity; only current, non-rejected confirmations. Conflicting saved interpretations force review. New header IDs; mapping decisions and approval never copied. |
| Dropdowns | Canonical and allowed target dropdowns retain all choices, without per-column search fields. |
| Navigation | Workspace → Header Detection History → Mapping History → Canonical Columns → Settings. |
| Header phase buttons | Manual Mapping removed; Save Header remains within its own phase. |

Defaults are configurable in backend environment: `MAPPING_BATCH_ENABLED=true`, `JEV_BATCH_SIZE=4`, `QWEN_BATCH_SIZE=3`. JEV supports at most eight named questions per request ([official API documentation](https://jevmodel.org/docs/)). Smaller batches bound local Qwen context/output requirements. Each header retains its own candidates; another header's answer cannot select an out-of-list canonical. No full files or sample values enter the new model batches.

Refresh/resume never repeats an unknown in-flight batch automatically. Completed JEV checkpoints can resume at Qwen. Valid local rows are retained; only invalid/missing local rows receive the existing one retry. Oversized local contexts stop for manual review without claiming an inference request.

Evidence for this follow-up is under ignored `.local/cr002-followup/`. Browser fixtures use synthetic provider callbacks, and the actual JEV HTTP contract is tested with a mock transport. No paid live quality certification was run. Working database fingerprints and cross-database source ID comparisons are recorded separately from test output.


### Final follow-up verification

| Check | Result |
|---|---|
| Complete backend / real SQL regression | **414 passed** (`backend-all.log`, `backend-all.xml`); one third-party Pydantic metadata warning |
| UI component regression | **94 passed** (`ui-final.log`) |
| Browser workflow checks | **8 passed**: 6 approval/history journeys + 2 batching/reuse/responsive journeys (`browser-lifecycle.log`, `browser-run.log`) |
| Production UI build / Ruff / whitespace | PASS (`build.log`; Ruff; `git diff --check`) |
| Actual batch example | Seven eligible headers → JEV requests [4,3]; only five unresolved → Qwen requests [3,2]. No repeated calls on refresh. |
| Responsive coverage | All 5 navigation pages + 2 editors at 1440/1024/390 px; expanded metrics and expanded legacy audit checked |
| Working database | **All 23 table fingerprints unchanged**; zero source-file/header ID overlap with test DB (`working-after.json`) |
| Restarted app | UI 5173 / backend 8000 healthy; all navigation pages and an existing mapping opened with GET-only browser traffic and zero browser errors (`working-smoke.json`) |
| Live provider configuration | JEV enabled/key configured, local-only false, batches enabled (4 JEV / 3 Qwen). Read-only configuration check; no paid certification requests. |

The current workspace launcher was restarted after confirming no queued/running working jobs. No new migration, working data rewrite, reset, cleanup or model call was required for these fixes. Existing historical results and metrics remain intact; the new batch behavior applies to new mapping runs.

To repeat the follow-up browser checks, run `npm run test:e2e:cr002-followup` from `ui`, after SQL pytest has finished. Its launcher refuses any database except `agent_parser_cr001_test`, uses separate ports/uploads, and injects synthetic providers. The checked-in app always uses its configured real providers.

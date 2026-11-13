# Testing framework: what each check proves

[Guide index](README.md) · [Main guide](../AGENT-MAPPER-EXPLAINED.md) · [Backend working](03-backend-working.md)

Updated 20 October 2026. This document explains the existing tests and how to run them away from the working database. Documentation verification reads schema metadata and checks links/diagrams; it does not run SQL-mutating tests or paid models.

## Candidate search update — 25 October 2026

Hybrid tests check hand-calculated BM25/RRF, window boundaries, separate scores, output scoping and memory bypass. Cached real embeddings reproduce 134 prior hybrid rankings without model calls: 118 positive cases, 117 Top-5, 105 Top-1. SQL/API/browser tests use `agent_parser_cr001_test` and fake decision models. Working-data counts are checked before/after; intentional catalogue/index writes are recorded separately. See `tests/test_hybrid.py`, `tests/test_hybrid_sql.py`, `ui/tests/e2e/hybrid-retrieval.spec.ts` and `experiments/hybrid_retrieval/verify_production.py`.

[Examples, window 10 and table flow](09-hybrid-candidate-search.md).

## One feature needs several kinds of checks

Take “Approve File Mapping works.” That contains several questions:

| Question | Best test layer | Example |
|---|---|---|
| Is the rule logic right? | Python unit test. | A stale source cannot be approved. |
| Does the button send the correct request? | UI component test. | Unsaved changes disable approval. |
| Do the writes commit/roll back together? | Real SQL/API integration test. | Audit failure cannot leave half an approval committed. |
| Can a user complete the real journey? | Playwright browser test. | Upload → confirm headers → map → approve → export. |
| Is a live model accurate on real files? | Separate labelled evaluation. | Compare its original proposals with independent reviewed answers. |

A passing UI test with a fake API does not prove SQL Server worked. A passing software test with fake JEV does not prove live JEV accuracy.

```mermaid
flowchart TD
  Unit["Function checks"] --> API["API and real SQL checks"]
  UI["Rendered UI checks"] --> Browser["Real browser journeys"]
  API --> Browser
  Browser --> Behavior["Evidence about software behavior"]
  Labels["Independent labelled examples<br/>and named live-provider runs"] --> Quality["Evidence about mapping quality"]
```

## Testing words without the jargon

| Word | Plain meaning | Example |
|---|---|---|
| Test case | One behavior being checked. | Repeated upload reuses a valid confirmation. |
| Assertion | A written expectation. | Expected JEV batch sizes are `[4,3]`. |
| Fixture | Prepared input/setup. | A synthetic workbook with duplicate labels. |
| Fake/mock | Controlled replacement for a dependency. | Return a fixed model response without paying for inference. |
| Regression | Something that used to work breaks after a change. | A new cache breaks legacy uploads. |
| Integration | Real parts used together. | FastAPI + pyodbc + SQL Server. |
| End-to-end | A complete user journey in a real browser. | Reopen M1 and download its approved snapshot. |

## Python checks: pytest

Pytest finds functions named `test_...`, runs their inputs and checks their assertions. One test function may have several input cases.

### Example: normalization

```python
assert normalize_header(" NPI_1 ") == "npi 1"
```

This proves text cleanup. It does not prove the column means PROVIDER_NPI.

### Example: same candidate rules in a batch

```text
A may choose canonical A1.
B may choose canonical B1.
Model returns B1 for A.

Expected:
  reject A's out-of-list choice;
  keep B if B's answer is valid;
  retry only the invalid/missing local rows, at most once.
```

### Example: avoid an accidental repeat charge

```text
A JEV checkpoint already exists.
Resume the job.

Expected: continue at Qwen; do not invoke JEV again.
```

The batch suite also checks actual HTTP request construction through `httpx.MockTransport`. This runs the real request-building/validation logic against a controlled response rather than the paid host.

## API tests: a real route can still use fake dependencies

FastAPI TestClient calls the actual application inside the test process. It does not need a listening server.

```text
TestClient → FastAPI request validation → route → supplied database/model functions
```

For example, an invalid field can be rejected before SQL is called. Read the fixture setup to see which dependencies are real. A fake connection cannot prove the SQL query is valid.

## Real SQL tests: the separate test database

The current guarded SQL target is **agent_parser_cr001_test**. The name retains CR-001 for continuity; the later CR-002 and follow-up tests use the same isolated database.

The session guard refuses the working database when SQL integration is enabled. The dedicated browser factories also refuse any database except the pinned test database. SQL tests can create records, change catalogue/index state and run rollback checks there; they are not read-only.

```mermaid
flowchart LR
  WorkUI["Working UI/backend<br/>5173 / 8000"] --> WorkDB["agent_parser<br/>your working records"]
  TestUI["Isolated browser app<br/>5181 / 8011"] --> TestDB["agent_parser_cr001_test<br/>synthetic test records"]
  Pytest["Guarded SQL pytest"] --> TestDB
```

Separate databases do not mean the SQL suites can safely change the same test fixtures at the same time. **Run SQL-mutating pytest and browser suites sequentially.** UI component tests/builds do not write SQL.

### Important transaction checks

| Test situation | Expected result |
|---|---|
| Required approval write fails | Decisions, audit, memory and snapshot do not partly commit for that request. |
| Another browser saved first | Older `edit_version` is refused. |
| Header extraction changed | Old link cannot approve against new headers. |
| M1 already approved | Edit creates M2; M1 export remains fixed. |
| Same file, no Save Header | No unearned header reuse. |
| Matching confirmations disagree | Require fresh review. |
| Prior source was rejected | Do not reuse that rejected interpretation. |
| In-flight batch outcome unknown | Review that batch instead of silently repeating it. |

## UI checks: Vitest and React Testing Library

These render React components in jsdom, which imitates browser APIs but is not a full browser layout engine.

Example:

```text
Load a synthetic row and catalogue options.
Select PROVIDER_NPI.
Check target NPI and Unsaved changes.
Check Save Draft has not been called automatically.
Click Save Draft; inspect the submitted request.
```

Current regression checks cover:

- Correct sidebar order and separate Workspace/Header History pages.
- No Manual Mapping button in Header Detection.
- Dropdown-only mapping cells.
- Save/approval loading, error and stale-state behavior.
- Correct run metrics and restored JEV/Qwen stars from saved advice.
- Catalogue, history, policy and older supported mapping components.

A test of the old ManualMapping component can still pass without describing the current bulk-sheet editor. The current editor is `BulkMappingReview.tsx`.

## Browser checks: Playwright

Playwright drives Chromium through real pages, requests, controls and downloads.

```text
Browser → React UI → HTTP → FastAPI → real test SQL/storage
```

The current CR browser suites check six main lifecycle journeys plus two follow-up journeys:

| Journey | What it checks |
|---|---|
| Discover/extract/Save Header | Independent worksheet cards and the five-slot extracted-header viewport. |
| Reject/reopen | A rejection affects only its sheet and can be reopened with a reason. |
| Whole-sheet approval/export | Eight-column grid, saved review, approval and correct report gates. |
| Edit an approval | M2 does not rewrite M1's saved export. |
| Changed header revision | Stale links cannot bypass current confirmation rules. |
| Refresh/resume | Same run returns without repeating completed model work. |
| Follow-up batching/reuse/stars | JEV `[4,3]`, selective Qwen `[3,2]`, both stars, dropdowns and repeated-file reuse. |
| Responsive layout | All five pages and both editors at 1440/1024/390 pixels, including expanded metrics and legacy audit. |

Controls inside an intentionally scrollable table/header box can scroll; the test checks that the document and cards do not spill outside their intended containers. This is different from forbidding all scrolling.

### What is synthetic in the browser setup?

The isolated apps use real API/SQL/storage and explicit synthetic embedding/provider callbacks. The follow-up factory can simulate enabled JEV internally, but the callback returns controlled data rather than contacting the host. No paid JEV request is needed for those journeys.

This proves routing, batch counts, handling of results and user flow. It does not establish live model quality, account credit, remote availability or real-world accuracy.

## Commands for the current tests

These are instructions, not commands run during the documentation rewrite. Dependencies and SQL Server must already be available.

### UI components and production build

```powershell
Set-Location D:\Mapper\ui
npm.cmd test
npm.cmd run build
```

### Backend functions without SQL integration

Use the test database name even for this command as an extra safeguard against inherited environment settings:

```powershell
Set-Location D:\Mapper\backend
$env:DB_NAME = 'agent_parser_cr001_test'
$env:LOCAL_ONLY = 'true'
$env:RUN_LIVE_PROVIDER_TESTS = '0'
$env:RUN_SQL_INTEGRATION = '0'
$env:RUN_CR001_SQL = '0'
$env:RUN_CR002_SQL = '0'
.\.venv\Scripts\python.exe -B -m pytest tests -q
```

SQL-dependent cases will be skipped. A skipped case was not exercised.

### Prepare the isolated SQL schema if needed

```powershell
Set-Location D:\Mapper\backend
$env:DB_NAME = 'agent_parser_cr001_test'
$env:LOCAL_ONLY = 'true'
$env:RUN_LIVE_PROVIDER_TESTS = '0'
.\.venv\Scripts\python.exe -B scripts/cr001_environment.py prepare
```

This helper targets the pinned test database, creates it if absent and applies the versioned migrations there. It is not a request to recreate/reset `agent_parser`. Test fixtures/configuration still need to satisfy the suite's setup assumptions.

### Full guarded backend/SQL suite

```powershell
Set-Location D:\Mapper\backend
$env:DB_NAME = 'agent_parser_cr001_test'
$env:LOCAL_ONLY = 'true'
$env:RUN_LIVE_PROVIDER_TESTS = '0'
$env:RUN_SQL_INTEGRATION = '1'
$env:RUN_CR001_SQL = '1'
$env:RUN_CR002_SQL = '1'
.\.venv\Scripts\python.exe -B -m pytest tests -q
```

Wait for this to finish before browser suites.

### Current browser suites, sequentially

```powershell
Set-Location D:\Mapper\ui
npm.cmd run test:e2e:cr002
npm.cmd run test:e2e:cr002-followup
```

Their launchers use separate test ports/storage, check database identity and refuse to reuse an unexpected occupied test server. Do not substitute an older generic Playwright config as if all historical configs have the same isolation rules.

Environment variables set in PowerShell remain in that shell. Use another normal shell to run the working app, or restore your intended configuration before starting it. Do not accidentally launch the working UI against a test database.

## Certification and reset are different from ordinary tests

The older certification/reset tools coordinate curated demo fixtures, archive/reseed known records and can rebuild memory/index data. They are maintenance actions, not harmless page checks. Some are designed for the configured development `agent_parser` database and have their own confirmation/environment guards.

You do not need to run them to read these docs or explore the live tables one by one. The current CR test commands above are the appropriate separated workflow for regression testing.

## Reading the result correctly

| Result | Means | Does not mean |
|---|---|---|
| Passed | The stated check succeeded under its setup. | Every possible file/model answer is correct. |
| Failed | An assertion or operation did not meet expectation. | Automatically a production model bug; setup can fail too. |
| Skipped | The test did not run. | A successful live test. |

### Latest approval-explanation verification

18 October 2026, UI-only update:

| Check | Result |
|---|---|
| Full UI suite | **119 passed**. |
| Chromium journeys | **13 passed**: seven follow-up checks plus six sheet workflow regressions, using the separate test database. |
| TypeScript and production build | Passed. |
| Duplicate example | Both source columns and their shared canonical appeared beside approval; affected rows were highlighted. Review links worked even when filters hid those rows. |
| Resolve an intentional duplicate | Each reviewed reason was saved and rechecked; the highlight disappeared, approval enabled, and the synthetic sheet approved successfully. |
| Validation failure/loading | The reason appeared beside the button. Retry validation recovered without another AI call. Approval stayed disabled while new checks were pending. |
| Informational warnings | Did not disable approval or get marked as blockers. |
| Phone/desktop | Layout and focus/navigation checks passed at 390px and 1440px. |
| Working database | All 24 table fingerprints matched the pre-implementation snapshot. No working/test file or header IDs overlapped. No migration, reset or test insert ran against the working database. |

Tests: [readiness rules](../../ui/tests/ApprovalExplanation.test.ts), [mapping component](../../ui/tests/BulkMappingReview.test.tsx), and [real browser journeys](../../ui/tests/e2e/cr002-followup.spec.ts). Browser providers were synthetic and the app refused to run those fixtures against `agent_parser`. No paid inference was needed. Your existing approved mapping was preserved.

The backend implementation did not change in this update. Its prior full-suite result is recorded below; it was not rerun for this UI-only change. The browser tests did exercise real SQL/API validation, saved overrides and whole-sheet approval in `agent_parser_cr001_test`.

### Previous backend and model-call verification

Verified 18 October 2026 after the Qwen deadline and model-call popup changes:

| Check | Result |
|---|---|
| Complete backend, including real SQL | **438 passed**; live paid calls disabled. |
| UI components | **102 passed**. |
| Chromium browser journeys | **11 passed** across the two sequential CR-002 browser suites. |
| Production UI build, Ruff lint and Python formatting | Passed. |
| Docs | 104 local links checked; no missing file targets or unbalanced code fences. |
| Working data before deployment | All 23 existing table counts and hashes matched the pre-test snapshot. |
| Working deployment | Migration 014 created an empty capture table and added its migration record. Existing business rows stayed identical. |
| After restart/read-only endpoint checks | All 24 table fingerprints matched the post-migration snapshot. No test file IDs overlapped with the working database. |

All synthetic SQL/browser work used **agent_parser_cr001_test**, with SQL suites run sequentially. Existing business rows were not deleted or reseeded. The required V1 catalogue is business configuration; a legacy `is_synthetic` flag on those installed definitions is not a reason to delete it.

#### What the new timeout and capture tests prove

| Scenario | Expected result and evidence |
|---|---|
| A server keeps sending small chunks | The total Qwen deadline still expires; the live HTTP connection closes. The test runs the real LangChain adapter against a local toy server. |
| Qwen coroutine waits too long | Cancellation reaches its cleanup code. No abandoned inference thread is started. |
| Invalid answer needs a repair | One repair is allowed only within the remaining batch budget. |
| A times out while B waits | A requires review; B finishes without another browser ensure/poll request. |
| A needs several batches and B needs one | The worker gives B a turn before finishing all of A. |
| A has an operational failure | A is marked failed; the queue continues to B. |
| Inspect/download actual calls | Saved payloads match the test provider inputs; reads do not call models. |
| Approve/edit/retry | Completed capture rows stay fixed; inherited evidence retains its original revision. Different sheets cannot inherit each other's captures. |
| Private or malformed output | Hidden fields and arbitrary error bodies are removed. Unstructured Qwen output becomes an omission marker. |
| Popup on phone/desktop | Both providers, downloads, Escape/Close, focus restoration and viewport containment passed in Chromium. |

Useful sources: [deadline/capture tests](../../backend/tests/test_qwen_deadline_captures.py), [real SQL queue/capture tests](../../backend/tests/test_model_calls_sql.py), [popup component tests](../../ui/tests/ModelCallsDialog.test.tsx), and [browser journeys](../../ui/tests/e2e/cr002-followup.spec.ts).

These tests prove implementation behavior, not live model accuracy, remaining JEV credit or remote uptime. No paid inference was needed for this verification. Counts are dated results, not a requirement that future suites keep the same number of tests.

## Quality numbers an owner can understand

| Measure | Example | Meaning |
|---|---|---|
| Recall@5 | Correct field is in Top-5 for 19/20 labelled cases. | 95% on those cases; not necessarily correct rank 1. |
| MRR | Correct ranks `[2,2,5,1]`: `(1/2+1/2+1/5+1)/4=.55`. | Rewards finding the right field nearer the top. |
| False-mapping rate | Original proposal differs from independent correct label. | Track wrong positive answers separately from safe abstention. |
| p50 latency | Middle observed duration. | Typical measured timing in that set. |
| p95 latency | Slower end of measured durations. | Small samples give weak evidence about general performance. |

A high cosine or raw confidence score is not measured accuracy. Enough independent labels, separated by sheet groups from the data used to build memory/catalogue knowledge, are needed to validate the 1% false-mapping target.

## Where to inspect the tests

- [Batch contracts and routing](../../backend/tests/test_batch_reasoning.py).
- [Current SQL sheet workflow](../../backend/tests/test_cr002_sql.py).
- [Header reuse, batching and interruption SQL checks](../../backend/tests/test_cr002_followup_sql.py).
- [Current mapping UI checks](../../ui/tests/BulkMappingReview.test.tsx).
- [Six lifecycle browser journeys](../../ui/tests/e2e/cr002.spec.ts).
- [Batching/reuse/responsive browser journeys](../../ui/tests/e2e/cr002-followup.spec.ts).
- [Guarded test fixture setup](../../backend/tests/conftest.py).
- [Isolated follow-up launcher](../../scripts/start-cr002-followup-tests.ps1).

[Next: AI usage](05-ai-usage.md)

## Header detection scoring checks

The header tests cover the actual mixed scalar/vector CSV, NPI/Medicaid/Medicare/SSN labels, numbered languages, custom catalogue aliases, instruction/title rows, leading-zero identifiers, all-text ambiguity, repeated labels, blank columns, scan bounds, and saved-confirmation priority. The long-header regression fixture contains only the reported header text; its provider records are invented separately. Tests distinguish descriptive field names from full-width instructions and preserve in-cell line breaks.

```powershell
# Backend ranking/API checks; these use no real database.
cd D:\Mapper\backend
uv run pytest tests/test_header_detection.py tests/test_ingestion.py -q

# Real Chromium + backend + the guarded test SQL database.
cd D:\Mapper\ui
npm run test:e2e:headers
```

The browser command refuses an existing test server, checks `X-Mapper-Test-Database=agent_parser_cr001_test` before uploading, and uses the existing local-only test launcher. It tests desktop/mobile score explanations, manual row overrides, extraction, confirmation reuse, and separate IDs for duplicate/blank columns. It never sends a paid model request. Evidence is saved under `.local/header-detection/`.

For repeating fields, `test_vector_fields.py` checks occurrence parsing and guardrails; `test_vector_fields_sql.py` checks real SQL instances/concurrency using the test database; `npm run test:e2e:vectors` checks the actual dropdown/occurrence/save/approval flow. Business vector fields are separate from embedding-vector tests. The [data model](../DATA-MODEL.md) explains the tables each layer touches.


## Mapping refinements: what was checked

The latest changes add masked samples to both decision-model prompts, keyword search in mapping dropdowns, factual JEV-to-Qwen routing details, selective AI retry, and a shared Save/Approve/Re-run action bar.

A numerical regression was reproduced separately: SQL can return the same vectors in another order. A vector's position in NumPy's matrix calculation could change the last decimal places of its score. The backend now sorts by canonical ID before calculation. The regression shuffles 38 vectors twenty times and requires identical ranks and scores; the existing strict repeated-API test remains intact.

The new browser journey searches by keyword, opens JEV fallback evidence, retries just one column, verifies the other choices stayed unchanged, refocuses the page to verify the new run remains selected, and checks the action bar at 1440, 1024 and 390 pixels.

### Working-database protection

```text
Working app: agent_parser
Synthetic SQL/browser tests: agent_parser_cr001_test

Before remaining tests: hash + count for each of 23 working tables
After remaining tests: compare every hash and count
Also: compare uploaded-file IDs across the two databases
```

The verification found no test upload IDs in the working database and no working-table changes since resuming this task. It used read-only queries. No business records were deleted to achieve that result.

The 33 required canonical/output pairs exactly match `specs/medicaid-provider-demographics-v1.csv`. The existing installer marks these reference rows `is_synthetic=1`; that flag alone does not distinguish required reference definitions from test uploads. The obsolete `synthetic.*` demo canonical/target IDs are absent. Keep the required V1 reference pairs.

A later real approval error supplied native code **2628**. A 208-character Qwen explanation exceeded the original 200-character decision column. This exact failure was reproduced in the isolated database before applying migration 013.

The new `test_approval_summary_sql.py` checks 208-character text, the full 500-character limit, and 500 supplementary Unicode characters. Each case checks both initial insert and a later updated approval, the complete saved explanation, audit JSON, exports, and the unchanged older approved export. Migration 013 widens storage to `nvarchar(1000)` without rewriting decision values. Test data stays in `agent_parser_cr001_test`.

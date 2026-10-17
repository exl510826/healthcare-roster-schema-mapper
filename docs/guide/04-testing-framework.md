# 4. Testing framework — how each layer works

[Guide index](README.md) · [Backend save flow](03-backend-working.md#312-save-processing-in-order)


## Find a topic

- [4.1 Why there are several kinds of tests](#41-why-there-are-several-kinds-of-tests)
- [4.2 Testing words, with examples](#42-testing-words-with-examples)
- [4.3 Backend unit tests use pytest](#43-backend-unit-tests-use-pytest)
- [4.4 Backend API tests can still use fake SQL](#44-backend-api-tests-can-still-use-fake-sql)
- [4.5 SQL integration tests](#45-sql-integration-tests)
- [4.6 Frontend tests: Vitest + React Testing Library](#46-frontend-tests-vitest--react-testing-library)
- [4.7 Playwright: a real browser](#47-playwright-a-real-browser)
- [4.8 What the dedicated synthetic files demonstrate](#48-what-the-dedicated-synthetic-files-demonstrate)
- [4.9 Certification scripts](#49-certification-scripts)
- [4.10 Read PASS, FAIL and SKIPPED correctly](#410-read-pass-fail-and-skipped-correctly)
- [4.11 How quality metrics work](#411-how-quality-metrics-work)
- [4.12 Test coverage by area](#412-test-coverage-by-area)
- [4.13 Commands: choose the layer deliberately](#413-commands-choose-the-layer-deliberately)
- [4.14 What was verified earlier versus now](#414-what-was-verified-earlier-versus-now)

## 4.1 Why there are several kinds of tests

Consider the claim: “Approve and Save works.” That contains several different claims:

```text
Does the rule allow approval?                  Python unit test
Does the button enable/call the right request? UI component test
Does SQL actually store decision + audit?      SQL integration test
Can a person complete it in a real browser?    Playwright test
Does the prepared whole demo behave coherently? Certification
```

One layer cannot prove all the others. A fake API returning success can make a UI test pass while a real server is down.

## 4.2 Testing words, with examples

| Word | Plain meaning | Agent-Mapper example |
|---|---|---|
| Test case | One behavior being checked | A conflicting Tier 1 answer must stop fallback. |
| Assertion | Expected result written as a check | `assert result == "conflict"`. |
| Fixture | Prepared data/setup supplied to a test | A synthetic workbook with duplicate headers. |
| Mock/fake | A controlled replacement for a real dependency | Return a fixed JEV answer without spending money. |
| Unit test | Check a small function/behavior in isolation | Header normalization. |
| Integration test | Check actual parts working together | API + real SQL transaction. |
| Regression test | Check old behavior still works after changes | Manual mapping still works after adding AI. |
| End-to-end test | Exercise a user journey through a browser | Upload → map → save → reopen → export. |

## 4.3 Backend unit tests use pytest

Pytest finds Python `test_...` functions and runs their assertions. It reports passed, failed and skipped cases. Parameterized tests run the same behavior with multiple inputs.

### Example A: normalization

Simplified explanation of the check:

```python
assert normalize_header(" NPI_1 ") == "npi 1"
```

```text
Input has spaces, uppercase and underscore
 → function cleans it
 → test compares exact expected string
```

This proves text cleanup, not that `npi 1` maps to PROVIDER_NPI. Canonical meaning is a different layer.

### Example B: actual multiset test

The memory unit suite checks:

```python
calculate_multiset_overlap(
    {"a": 2, "b": 1},
    {"a": 1, "c": 1}
) == 0.25
```

Why `.25`?

```text
Intersection: min(a:2,1) + min(b:1,0) + min(c:0,1) = 1
Union:        max(a:2,1) + max(b:1,0) + max(c:0,1) = 4
Score: 1/4
```

### Example C: conflict must stop

```text
Three trusted entries say canonical A
One trusted entry says canonical B
Broader registry also says A
                ↓
Expected: conflict at the specific tier
Not expected: majority wins or registry overrides
```

This is checked by `test_exact_conflicts_stop_without_majority_voting` in [test_memory.py](D:/Mapper/backend/tests/test_memory.py).

### Example D: model failure

A fake provider raises a timeout or returns an out-of-list candidate. The test expects a safe unavailable/review result and retained manual options. This tests handling of that response; it is not a live model availability measurement.

## 4.4 Backend API tests can still use fake SQL

FastAPI's `TestClient` calls the application in-process, without requiring a listening HTTP server.

```text
TestClient → real FastAPI validation/route → supplied fake database/provider
```

Example: submit a forbidden `confidence` field and expect validation rejection before database work.

This exercises the actual HTTP contract and Python route, but a fake connection does not prove SQL Server accepted the query. Read the injected setup before calling an API test “real database integration.”

## 4.5 SQL integration tests

These connect to the configured SQL Server and test persistence/constraints/transactions.

### Example A: one decision per source header

```text
Save H-A → decision D-A / revision 1
Save an edit for H-A
             ↓
Expected:
  still one current decision for H-A
  revision increments for the meaningful change
  audit event records before/after
```

### Example B: rollback

```text
Begin request
Update mapping
Force audit insert failure
             ↓
Expected:
  no committed mapping change
  no misleading success event
  approved-memory projection still consistent
```

A pure function test cannot prove this real transaction behavior.

### Example C: stale revision

```text
SQL contains revision 3
Send expected revision 2
             ↓
HTTP 409
SQL remains revision 3
```

The project marks SQL integration as opt-in using `RUN_SQL_INTEGRATION=1`. Its session fixture can temporarily activate legacy catalogue records and later restore state. Restoration still involves writes and new history; it is not read-only testing.

## 4.6 Frontend tests: Vitest + React Testing Library

Vitest runs JavaScript/TypeScript tests. React Testing Library renders a component and lets tests find controls by accessible names, roles and labels. The environment is jsdom, which imitates browser APIs but is not a complete real browser.

### Example: select a canonical without auto-saving

```text
1. Fake getMapping returns an extracted row + lookup options.
2. Render ManualMapping.
3. Search/select the canonical.
4. Fake default-target API returns NPI.
5. Check canonical/target and unsaved state.
6. Check saveMappings was NOT called yet.
7. Click Save and check submitted fields.
```

The test waits for asynchronous state changes. It does not assume the result exists immediately after rendering.

### Example: No Mapping

```text
Choose NO_VALID_MAPPING
 → target value becomes empty
 → target selector becomes disabled
 → Save request contains NULL canonical/target and no_mapping status
```

See [ManualMapping.test.tsx](D:/Mapper/ui/tests/ManualMapping.test.tsx).

### Why bulk-approval tests can pass while the normal app disables bulk

Some UI tests supply a fake policy response:

```text
policy_outcome = eligible
calibrated_confidence = 1
reason = synthetic calibrated policy fixture
```

That allows testing selection/approval controls. It does **not** establish trustworthy calibration for the normal application. Its real policy can correctly remain uncalibrated and disable those controls.

## 4.7 Playwright: a real browser

Playwright launches Chromium and uses actual buttons/selectors/downloads/navigation.

```text
Browser → React → HTTP → FastAPI → SQL/storage
```

Example workflow:

```text
upload a synthetic CSV
 → select/confirm header row
 → extract
 → open Manual mapping
 → select canonical
 → approve/save
 → refresh or reopen
 → verify saved state
 → download export and inspect it
```

A browser test should wait for the expected response/state, rather than treating an arbitrary delay as proof that a save completed.

Default setup uses one worker and nonparallel SQL-mutating browser flows. This avoids unrelated tests editing the same catalogue/policy/index at once.

### Browser evidence is not always real AI evidence

| Suite/factory | Real parts | Replaced parts |
|---|---|---|
| Ordinary app browser flows | Browser/UI/API/SQL/storage | Depends on test; no automatic claim of model inference. |
| Phase 8 bounded factory | Browser/UI/API/SQL and configured semantic path | JEV/Qwen decision answers usually controlled fakes. |
| Phase 9 factory | Browser/UI/API/SQL and calibration algorithm | Synthetic embeddings, synthetic labelled data and provider output. |
| Explicit live Phase 8 probes | Named real JEV or local Qwen call | Only what the probe explicitly injects. |

The test-only `phase9_browser` factory adds a policy-switch helper. It is not registered by normal `app.main:create_app` startup. Test behavior must not be mistaken for a production API feature.

Live provider tests require `RUN_LIVE_PROVIDER_TESTS=1`. A paid JEV probe should be treated separately from normal deterministic tests.

## 4.8 What the dedicated synthetic files demonstrate

| Fixture/scenario | Deliberate setup | Expected evidence |
|---|---|---|
| Baseline | Reviewed provider headers and synthetic values | Trusted starting mappings. |
| Tier 0 Florida | Same ordered headers as baseline; other context | Exact-structure reuse. |
| Tier 1 Texas | Same roster key; reorder/add/change structure | T0 miss; same-context matches. |
| Tier 2 Ohio | Other context; 28/29 header overlap | T0/T1 miss; thresholded similar structure. |
| Tier 3 California | Different structure; reviewed aliases | Registry reuse after T0–2 miss. |
| Semantic New York | Four unseen holdout phrases | True memory misses; expected canonical in Top-K. |
| No Mapping | Load metadata not belonging in output | Negative decisions; no forced provider mapping. |
| 250/1000-row CSVs | Same provider-like header set, more rows | Parsing/save timing at larger row counts. |

The holdout phrases must not be seeded into approved memory/registry, or the supposed semantic test becomes a memory test.

These are constructed examples with known answers. Passing them does not prove production accuracy across arbitrary vendors/states/files.

## 4.9 Certification scripts

Certification coordinates many existing operations and writes computed reports.

```text
Guard environment/database
 → archive known demo records
 → seed V1 catalogue / baseline / reviewed aliases
 → rebuild memory/index as designed
 → upload dedicated fixtures
 → call public APIs and inspect SQL
 → check tiers/targets/negative mappings/rules/privacy
 → optional local inference
 → reports/agent_mapper_certification.json and .md
```

The three entry points are reset-only, tier certification and full certification. All require explicit confirmation because they change known demo/database state. They are not ordinary app-start checks.

The reset guards database `agent_parser` and permitted development/demo/test environment. It archives identified source/demo records and deactivates known obsolete definitions/registry entries; it preserves schema, migrations and history rather than dropping tables.

## 4.10 Read PASS, FAIL and SKIPPED correctly

| Result | Means | Does not mean |
|---|---|---|
| PASS | The stated assertion/check succeeded in that setup. | Every related feature or arbitrary real file is correct. |
| FAIL | An assertion/operation did not meet expectation. | Automatically a model bug; setup/fixtures can also be wrong. |
| SKIPPED | The check was deliberately not executed/applicable. | A successful test of the unavailable feature. |

Example: optional JEV skipped under local-only mode is honest missing live-provider evidence, not a false PASS and not necessarily a product failure.

## 4.11 How quality metrics work

### Recall@5

```text
4 test headers
Expected canonical appears among Top-5 for all 4
 → Recall@5 = 4/4 = 100% ON THOSE FOUR EXAMPLES
```

This does not say the first candidate was correct or a model ultimately chose correctly.

### MRR

Expected candidate ranks `2, 2, 5, 1` give:

```text
reciprocal ranks = 1/2, 1/2, 1/5, 1
MRR = (0.5 + 0.5 + 0.2 + 1) / 4 = 0.55
```

### False mapping rate

An incorrect positive mapping matters more than simply returning a list containing the correct candidate. Calibration/evaluation must define the prediction/label set and denominator; a similarity score alone cannot supply that rate.

### p50/p95 timing

p50 is the median; p95 describes the slower end of observed samples. One or three timing samples are weak evidence for general performance. Current `full_roster_*` certification timing covers upload/extract/save of known proposals, not the complete AI/review/export journey.

## 4.12 Test coverage by area

| Area | Backend suites | UI/browser coverage |
|---|---|---|
| Foundation/config/migrations | `test_foundation`, `test_sql_server` | App/smoke/navigation. |
| Upload/extraction | `test_ingestion`, `test_ingestion_sql` | Workspace + ingestion. |
| Mapping/status/export | `test_mapping`, `test_mapping_sql` | ManualMapping + mapping. |
| Catalogue | `test_catalogue`, `test_catalogue_sql` | CatalogueManagement + catalogue. |
| Audit/history | `test_governance`, `test_governance_sql` | MappingHistory + history. |
| Memory | `test_memory`, `test_memory_sql` | Memory + tier/registry browser flows. |
| Semantic search | `test_semantic`, `test_semantic_sql` | Semantic + candidate/browser flows. |
| AI reasoning | `test_reasoning`, `test_reasoning_sql` | Reasoning + bounded/live Phase 8 flows. |
| Policy/calibration | `test_policy`, `test_policy_sql` | Policy + synthetic Phase 9 flows. |
| V1/certification safeguards | `test_phase10`, `test_phase10_sql` | OutputSchema + Phase 10 browser flows. |

## 4.13 Commands: choose the layer deliberately

These are instructions, not commands executed by this documentation rewrite. Dependencies must already be installed.

### Existing-environment backend checks without opt-in SQL integration

```powershell
Set-Location D:\Mapper\backend
$env:RUN_SQL_INTEGRATION = '0'
.\.venv\Scripts\python.exe -B -m pytest -m 'not integration' -p no:cacheprovider
```

### UI component tests and type checking

```powershell
Set-Location D:\Mapper\ui
npm.cmd test
node node_modules/typescript/bin/tsc --noEmit
```

### SQL and browser suites change persistent test/demo state

Run them only when that is intended, and serially. Dedicated commands include `npm.cmd run test:e2e`, `test:e2e:phase8`, `test:e2e:phase9` and `test:e2e:phase10`. Each uses its matching configuration; normal Playwright excludes the dedicated Phase 8–10 files. Launch/reuse settings differ by suite.

Certification example, which also resets/reseeds known demo state:

```powershell
Set-Location D:\Mapper\backend
uv run python scripts/certify_agent_mapper.py --confirm --environment development
```

## 4.14 What was verified earlier versus now

Earlier in this conversation, 302 isolated backend tests, 87 UI tests and TypeScript passed. Read-only replay also checked the dedicated memory fixtures and four real local embedding queries.

Those are **earlier session results**, not fresh full-stack verification performed while writing this guide. The temporary audit evidence files were deleted at your request. This rewrite has not rerun SQL-mutating/browser/certification suites or paid-provider probes.

Source: [backend tests](D:/Mapper/backend/tests), [UI tests](D:/Mapper/ui/tests), [Playwright config](D:/Mapper/ui/playwright.config.ts), [Phase 8 factory](D:/Mapper/backend/tests/phase8_browser.py), [Phase 9 factory](D:/Mapper/backend/tests/phase9_browser.py), [certification workflow](D:/Mapper/backend/app/certification/workflow.py).

[Next: actual AI requests, routing and confidence](05-ai-usage.md)

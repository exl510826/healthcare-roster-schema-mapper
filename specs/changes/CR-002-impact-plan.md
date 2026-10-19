# CR-002 implementation impact plan

Baseline: `11463f7` (CR-001). Owner authorized implementation, testing, cautious changes and restart on 18 October 2026; no extra approval gate is pending.

The supplied pack is one coordinated CR-002–004 contract. CR-002 bulk mapping needs its shared sheet identity, explicit header confirmation, sheet review, revision/history and export boundaries. Implement these together; do not change models, tiers, prompts, output schema or confidence calibration.

| Required behavior | Actual implementation | Action | Risk/control |
|---|---|---|---|
| Independent sheets | source_files/source_sheets, ingestion.py | Reuse IDs; sheet card projection | No workbook duplication; siblings isolated |
| Extraction and Save Header | source_headers revisions, HeaderDetection.tsx | Retain draft extraction; add confirmation snapshots | Existing rows unchanged; old extraction not falsely confirmed |
| Rejection/reopen | audit_events source_sheet events | Add per-sheet state with reason/version | No sibling updates |
| Bulk inference | db.memory.resolve_sheet, semantic.retrieval, reasoning.decision | Persist job + row checkpoints; bounded serial inference | No rerun on refresh; interrupted in-flight rows need review |
| Review/approval | mapping_decisions, policy.service, audit, approved_mapping_memory | Reuse validation/persistence in one transaction; immutable run snapshots | No calibrated autoapproval; explicit whole-sheet human attestation |
| Histories/exports | MappingHistory, existing CSV/JSON | Add revision cards and XLSX, preserve legacy history | Old approvals/snapshots remain accessible |
| Tests | guarded agent_parser_cr001_test, separate ports 8011/5181 | Reuse isolated harness; provider fakes explicitly labelled | No tests or synthetic records in agent_parser |

## Additive persistence

Migration 012 adds sheet_workflows (confirmation/rejection/type pointers), header_confirmations (immutable revision snapshots), sheet_mapping_runs (idempotent extraction/mapping revision, row checkpoints, draft and approved snapshots). No DML backfill, drop, reset, reseed, model-index rebuild or catalogue edit on the working DB.

Existing extraction APIs remain compatible. Mapping gates become sheet-scoped and respect explicit confirmation for the new workflow. Existing reviewed records retain legacy history/export APIs. Source LOB and final output target semantics remain as deployed: MEDICAID context, 33 exact final output columns.

## Safety and prerequisites

Verified copy-only CHECKSUM SQL backup recorded locally in `.local/cr002-preflight/sql-backup.json`; inventory in `inventory.json`. Git baseline bundle saved there. Recovery: stop app; restore baseline checkout and database backup into a separate recovery database, verify before switching configuration. Forward-only migration remains on working DB; do not drop business data.

Installed SQL Express, ODBC, Python/uv, Node, Playwright and local Ollama are reused. JEV is already explicitly enabled by the owner; tests prohibit paid calls. Real provider availability is reported separately, never inferred from mocks. No installation or activation of paid services.

Hidden worksheets are discovered like visible sheets (existing parser); formula values are never executed; empty/formula-only tabs remain pending and may be explicitly rejected. Unsupported malformed workbooks fail safely under the existing parser. Unknown multi-sheet type requires reviewer selection; original sheet names remain intact.

## Validation and delivery

Run pure/unit tests, full isolated SQL regressions sequentially, React tests/build, real Playwright journeys on separate ports, and read-only working-DB before/after reconciliation. Verify current-schema query plans; add no speculative indexes. Save browser evidence under ignored `.local/cr002-tests`. Rebuild/restart working app only after checks. No synthetic live-app upload, inference or test cleanup against agent_parser.

# Scalar and vector fields

User requirements confirmed 19 October 2026. Prompt improvements remain in the backlog.

## Behavior

- Existing fields remain Scalar in V1. V1's 33 frozen pairs and all historical approvals are preserved.
- A new Medicaid Provider Demographics V2 output definition contains the same scalar meanings, plus vector Specialty and Language definitions.
- A vector is one standardized field with a numbered LOB target template, not an embedding and not several standardized fields.
- `PROVIDER_SPECIALTY` uses `Specialty_*`; `PROVIDER_LANGUAGE` uses `Provider_language_*`.
- Language 1/2/42 map to Provider_language_1/2/42. Primary/Secondary/Addl Specialty map to Specialty_1/2/3.
- No fixed business slot count. Create concrete target records only when an occurrence is needed. Positive integer storage and existing upload-size bounds still apply.
- Preserve explicit numbers, including gaps. Primary/Secondary and First/Second/Third are recognized cues. Conflicting cues or no clear occurrence require human review; an operator can enter an occurrence explicitly.
- A repeated canonical is valid for vectors when the concrete target differs. Reusing the same vector target in a sheet blocks approval, with affected columns shown. Scalar duplicate handling stays unchanged.
- The backend chooses the concrete target after canonical selection, including manual selection and model/memory results. Models do not generate output names.
- A wildcard is configuration only; approved mappings and exports must contain concrete target names.
- Concrete vector targets are operational instances, not catalogue-definition edits. Creating one must not stale the semantic index or change the catalogue version. Templates and field types belong to catalogue versions; existing instances cannot be redefined in place.
- Keep target foreign keys, history, approval, exports, and approved memory intact. No source roster transformation is added.

## Verification

Use synthetic fixtures and `agent_parser_cr001_test` only for SQL/browser tests. No paid inference. Compare working database fingerprints before tests and again before applying the additive migration. Working changes should consist only of the authorized schema/catalogue extension, not fixture uploads, mapping runs, decisions, or approvals.


## Deployment and verification: 20 October 2026

- Migration 015 applied to the isolated and working databases. The classification is physically stored in `canonical_columns.field_type` and `vector_target_template`; generated LOB records use `vector_canonical_id` and `vector_occurrence`.
- V2 has 32 scalar and 2 vector definitions. V1 mappings and original catalogue values are preserved. A new immutable vector policy retains the 1% false-mapping target and mandatory review.
- Local embedding index rebuilt ready with 67 active canonicals. UI/backend restarted and their health and SQL/API vector values verified. No paid inference was used.
- Backend regression: initial full run 460 passed. Final expanded run: 459 passed and 2 SQL command timeouts; both timeout cases passed on isolated recheck with a 30-second test-process timeout. All 461 cases are covered, including concurrent creation yielding one target. Working timeout settings were not changed.
- Chromium: 7 follow-up + 6 existing CR-002 + 2 vector flows passed after correcting test-model revision identity and catalogue name markup. Desktop/mobile containment, concrete exports, manual occurrence entry, collisions, approval, and memory reuse verified.
- Working-data verification: all 24 table fingerprints were unchanged throughout tests before deployment. After deployment, all 12 business-data tables and original catalogue values were preserved; working/test file/header ID overlap is zero, and no vector instances were created in the working database by tests or deployment.
- Reports/screenshots are under ignored `.local/vector-fields/`; no real roster was uploaded or approved for testing.

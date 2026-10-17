# Phase 10 synthetic Medicaid provider fixtures

The authoritative catalogue is `specs/medicaid-provider-demographics-v1.csv`, supplied with the specification. It contains 33 frozen internal canonical → final output column pairs. `MEDICAID` is source context; domains such as Provider Location are metadata, never output targets.

`fixtures/manifest.json` records every workbook's SHA-256, raw headers, expected canonical and exact output target. Seven XLSX files contain 45 fictitious providers each, with Providers first and ReadMe last. Baseline CSV plus 250/1,000-row CSVs support ingestion and performance checks. NPI-like identifiers are deliberately synthetic test values; they are not verified real NPIs. All identifiers are text. Phones use 555, emails use example.test, and names/addresses are fictitious. No real provider rows or PHI are used.

The semantic fixture's four exact raw headers are excluded from the curated registry. Its truth must appear in real local embedding Top-K; recall is measured, never seeded through those aliases.

Conceptual public references: [CMS NPPES dissemination](https://www.cms.gov/medicare/regulations-guidance/administrative-simplification/data-dissemination), [Medicaid T-MSIS provider attributes](https://www.medicaid.gov/tmsis/dataguide/v4/file-segment-layouts/prv-provider/prov-attributes-main/). These explain the provider-data domain. The application's output names are its own frozen contract and are not literal T-MSIS field names.

## Regenerate fixtures

Install/use the Codex bundled `@oai/artifact-tool` runtime, create `.local/phase10-artifacts/node_modules` as a junction to its packages, then run `node scripts/build-phase10-fixtures.mjs` from the repository root. Workbook authoring uses the public Artifact Tool API; Python/openpyxl is only used to verify ingestion/readback. The original supplied CSV is preserved.

## Reset and certify

From `backend`:

```powershell
uv run python scripts/reset_demo_data.py --confirm --environment development
uv run python scripts/certify_tiers.py --confirm --environment development
uv run python scripts/certify_agent_mapper.py --confirm --environment development
```

Reset requires an explicit development/demo/test environment, `--confirm`, and the connected database `agent_parser`. It archives only this demo suite and explicit project test filename namespaces, deactivates known synthetic catalogue/registry rows, and preserves schema, applied migration checksums, historical extractions, decisions and audit events. Unknown user files remain untouched. Archived decisions remain available by ID and via Include archived demo history.

The baseline's 28 mappings are approved individually through the normal mapping service. Curated aliases pass through staging and human-review promotion; the explicit seed command is the operator's approval of this synthetic fixture manifest. Only approved/no-mapping decisions enter runtime memory. Real embeddings are rebuilt after catalogue changes. Certification has no paid-provider dependency; unavailable optional integrations are SKIPPED.

# AGENTS.md

## Project: Agent-Mapper

### Purpose

Build a local-first healthcare roster header mapping system that helps an operator map raw column headers from healthcare provider/member roster files to standardized canonical columns and the appropriate LOB target.

The system must remain useful before AI is enabled. A user must eventually be able to upload a roster file, inspect extracted headers, manually choose or correct mappings, approve/reject mappings, save decisions, and export the mapping result.

The project must evolve incrementally. Do not build the full AI architecture at once.

---

## Programming Paradigm — Mandatory

This project must use a **functional programming paradigm** for application code.

Do not design the application using object-oriented patterns.

### Required style

Prefer:

- pure functions where practical
- small composable functions
- immutable data flow
- explicit inputs and outputs
- module-level functions
- functional dependency injection using callables/functions
- data-oriented structures
- stateless transformation functions
- composition over inheritance
- React functional components and hooks
- reducer-style state transitions when appropriate

Avoid:

- custom application classes
- service classes
- repository classes
- manager/controller classes
- class hierarchies
- inheritance-based design
- mutable object state
- singleton objects
- class-based dependency injection
- class-based React components
- provider classes when a function/callable contract is sufficient

Third-party libraries may internally use classes. The restriction applies to **application code written for this project**.

When a framework normally encourages class-based user code, use its functional APIs where practical.

### Python-specific guidance

Prefer modules such as:

```text
db/
    connection.py
    queries.py

services/
    canonical_columns.py

providers/
    mock_mapping.py
```

with functions such as:

```python
def get_connection(...):
    ...

def list_canonical_columns(connection):
    ...

def mock_map_header(request):
    ...
```

Do not introduce constructs such as:

```python
class DatabaseService:
    ...

class CanonicalRepository:
    ...

class MappingProvider:
    ...
```

unless the user explicitly changes this project rule.

For validation, prefer functional/data-oriented validation approaches such as typed dictionaries, functions, and compatible functional validation APIs rather than creating an application-wide hierarchy of model classes.

### TypeScript/React-specific guidance

Use only functional React components:

```tsx
function MappingWorkspace() {
  ...
}
```

or equivalent functional arrow components.

Do not use:

```tsx
class MappingWorkspace extends React.Component {
  ...
}
```

Use hooks and pure helper functions for state and transformations.

---

## Core Product Principle

Optimize for:

> Maximum mapping accuracy with minimum intelligence expenditure.

Do not use the most expensive or sophisticated model everywhere.

The production architecture is designed so that cheap deterministic/memory-based mechanisms resolve as much traffic as possible, and model-based reasoning is used only when needed.

---

## Target Architecture

```text
RAW ROSTER FILE
    Excel / CSV
         |
         v
HEADER EXTRACTION
+ File Metadata
         |
         v
HEADER NORMALIZATION
         |
         v
MULTI-TIER MEMORY
    Tier 0: Exact Structure Cache
    Tier 1: Roster-Specific Approved Mapping
    Tier 2: Similar Roster / Header Overlap
    Tier 3: Global Approved Mapping Knowledge Base
         |
         | unresolved / insufficient confidence
         v
CONTEXT EXTRACTION
    Header
    Data type
    Sample values
    Neighbor columns
    Sheet name
    File metadata
    LOB / State / Entity / DLG / Vendor when available
         |
         v
SEMANTIC RETRIEVER
         |
         v
TOP-K CANONICAL CANDIDATES
         |
         v
DECISION MODEL
    JEV bounded choice
    Selective local Qwen3-8B escalation
         |
         v
CONFIDENCE / ABSTENTION
    Accept
    Needs Review
    NO_VALID_MAPPING
         |
         v
DETERMINISTIC GUARDRAILS
    Data type validation
    Value-pattern validation
    LOB/entity applicability
    Business rules
         |
         v
HUMAN REVIEW / APPROVAL
         |
         v
PERSISTED MAPPING + PROVENANCE
         |
         v
REUSABLE MEMORY / EVALUATION DATA
```

The retriever produces candidates. It does not make the final decision.

The decision layer chooses among retrieved candidates or returns `NO_VALID_MAPPING`.

The governance layer must remain deterministic wherever practical.

---

## Product Areas

The application will expose four main areas:

1. **Mapping Workspace**
   - Upload roster files
   - Select sheet/header row
   - Extract headers
   - Suggest mappings
   - Review/edit mappings
   - Approve/reject
   - Save/export

2. **Canonical Columns**
   - Browse/search canonical definitions
   - Later: add/edit/deactivate/import/export/version catalogue entries

3. **Mapping History**
   - View previous mapping sessions
   - Reopen prior work
   - Inspect approvals, edits, provenance, and audit history

4. **Settings**
   - Provider/model configuration
   - Thresholds
   - Local data/configuration information
   - Local-only/API modes in later phases

---

## Repository Structure

The UI and backend must remain separate top-level applications.

```text
agent-mapper/
|
|-- ui/
|   |-- src/
|   |-- public/
|   |-- tests/
|   |-- package.json
|   |-- vite.config.ts
|   `-- tsconfig.json
|
|-- backend/
|   |-- app/
|   |   |-- api/
|   |   |-- db/
|   |   |-- data/
|   |   |-- validation/
|   |   |-- services/
|   |   |-- providers/
|   |   `-- main.py
|   |
|   |-- tests/
|   |-- migrations/
|   |-- pyproject.toml
|   |-- uv.lock
|   `-- .env.example
|
|-- scripts/
|-- AGENTS.md
|-- README.md
`-- specs/
    |-- phase-1-spec.md
    |-- phase-2-spec.md
    |-- phase-3-spec.md
    `-- ...
```

Do not collapse `ui/` and `backend/` into one application directory.

---

## Frozen Technical Decisions

### Frontend

- React
- TypeScript
- Vite
- Mature accessible component library may be used
- TanStack Table or equivalent may be introduced when the mapping table is implemented
- Vitest + React Testing Library for frontend unit/component tests
- Playwright for real-browser end-to-end testing

### Backend

- Python
- FastAPI
- Pydantic may be used only where it does not force an object-oriented application design; prefer functional/data-oriented validation APIs
- `uv` for Python project/dependency/virtual-environment management
- Do **not** use `pip`/`requirements.txt` as the primary project-management workflow
- Use `pyproject.toml`
- Keep provider-specific model logic behind functional contracts/callables rather than class hierarchies

### Database

Use Microsoft SQL Server, not SQLite.

Local development database:

```text
Server: ASHWATHAMA\SQLEXPRESS
Database: agent_parser
Authentication: Windows Authentication
ODBC Driver: ODBC Driver 17 for SQL Server
```

Backend database connectivity:

- `pyodbc`
- Windows trusted connection
- No SQL username/password is required for the current local environment
- Connection details must be configurable through environment variables
- Do not hardcode environment-specific connection values in business logic
- Database schema changes must use a migration mechanism
- The migration mechanism itself must follow the active phase specification; do not invent one if the phase spec has not frozen it

Example environment configuration:

```env
DB_SERVER=ASHWATHAMA\SQLEXPRESS
DB_NAME=agent_parser
DB_DRIVER=ODBC Driver 17 for SQL Server
DB_TRUSTED_CONNECTION=yes
```

Example connection semantics:

```text
DRIVER={ODBC Driver 17 for SQL Server};
SERVER=ASHWATHAMA\SQLEXPRESS;
DATABASE=agent_parser;
Trusted_Connection=yes;
```

The `agent_parser` database already exists. The application must not recreate or drop the database.

---

## Testing Philosophy

Use different test layers for different purposes.

### Backend

Use `pytest`.

Examples:
- configuration parsing
- database connectivity abstractions
- API behavior
- service logic
- migration/seed behavior where appropriate

### Frontend

Use `Vitest` + React Testing Library.

Examples:
- component rendering
- navigation
- loading/error states
- user interactions that do not require a real browser/backend stack

### End-to-End

Use Playwright.

Playwright validates the system from the user perspective using a real browser.

Examples:
- application starts
- browser loads UI
- navigation works
- UI communicates with backend
- later phases: upload -> extract -> map -> approve -> save -> reopen -> export

Keep Phase 1 Playwright coverage minimal. Expand E2E coverage as real workflows are added.

---

## Mapping Result Principles

Later mapping results should preserve:

- source header identity
- original raw header
- normalized header
- selected canonical ID/name or `NO_VALID_MAPPING`
- LOB target
- tier/resolution path
- concise evidence/reasoning summary
- confidence when applicable
- status
- candidate IDs/scores when applicable
- rules applied
- model/provider/version when applicable
- catalogue version
- timestamps
- review metadata
- source file/sheet/header-row/column position

Do not rely on free-form chain-of-thought as a product output.

`Reasoning` in the UI means concise, truthful evidence/provenance, not hidden model reasoning.

---

## Human Review and Safety Rules

- Never silently force a low-confidence mapping.
- Support `NO_VALID_MAPPING`.
- Human approval is the default in early phases.
- Only approved mappings should enter reusable approved memory.
- Conflicting mappings may coexist when context differs.
- Do not overwrite context-specific mappings indiscriminately.
- Deterministic validation must remain outside model prompts wherever practical.
- Model output is always a suggestion until the active phase explicitly defines an auto-accept policy.

---

## Data and Privacy Principles

Treat uploaded healthcare roster data as sensitive.

- Local-first by default
- External model APIs are opt-in
- Never send entire uploaded files to a provider unless explicitly enabled
- Prefer headers and limited context only
- Limit/redact sample values where practical
- Avoid logging entire source rows or direct identifiers
- Store secrets in environment variables or secure OS facilities
- Never commit API keys
- Use synthetic data for development/browser tests by default
- Do not execute macros/formulas from uploaded workbooks

---

## Model Strategy

Do not hardcode the product around one model.

The intended research sequence is:

1. Semantic Top-1 baseline
2. Semantic Top-K oracle
3. Semantic Top-K + JEV bounded choice
4. Selective local Qwen3-8B escalation
5. Optional hosted comparisons only in a later approved phase

Phase 8 uses JEV followed by selective Qwen3-8B; neither may bypass human review.

If a simpler model performs adequately, prefer the simpler solution.

---

## Evaluation Principles

Evaluate retrieval separately from final decision quality.

Future metrics include:

- Recall@1
- Recall@3
- Recall@5
- Recall@10
- MRR
- Top-1 accuracy
- macro-F1
- false-accept rate
- rejection precision/recall
- confidence calibration
- p50/p95 latency
- throughput
- memory usage
- token/API cost
- human correction rate
- time saved

Do not promote a model because it appears more sophisticated.

---

## Phase Execution Rules

Implementation is phase-driven.

Each phase has its own specification under `specs/`.

The active phase specification is the implementation contract.

Rules:

1. Read this `AGENTS.md` fully before coding.
2. Read the active phase specification fully before coding.
3. Implement one phase at a time.
4. Do not start the next phase until the prior phase's success criteria have been demonstrated.
5. Tests are necessary but not sufficient. Real browser behavior must be exercised where the phase requires it.
6. Keep the manual mapping workflow functional throughout later phases once it exists.
7. Prefer small conventional components, typed data structures, and composable functions.
8. Follow the mandatory functional-programming rule; do not introduce OOP application architecture.
9. Do not invent future-phase functionality.
10. Do not silently change frozen technical choices.
11. If the active phase spec marks a decision as unresolved, do not choose on behalf of the project unless explicitly instructed.

At the end of each phase, report:

- files/components changed
- commands run
- test results
- browser walkthrough evidence
- known limitations
- pass/fail against every success criterion

Do not claim a criterion passed unless it was actually exercised.

---

## Current Phase Roadmap

### Phase 1
Project skeleton, separate UI/backend apps, SQL Server connectivity/persistence foundation, synthetic seed data, health endpoint, mock provider, test foundation.

### Phase 2
Roster upload, sheet selection, header-row selection/detection, extraction, samples, types, neighboring headers.

### Phase 3
Manual mapping UI, editable standardized column + LOB target, statuses, approval/rejection, save/export.

### Phase 4
Canonical catalogue and LOB-target management/versioning.

### Phase 5
Mapping history, approvals, audit, reusable approved memory.

### Phase 6
Multi-tier memory engine.

### Phase 7
Semantic retrieval baseline and retrieval evaluation.

### Phase 8
Bounded JEV routing, selective local Qwen3-8B and human-governed Tier 3 staging.

### Phase 9
Implemented deterministic guardrails, immutable confidence/review policy and audited soft overrides.
Human approval remains mandatory; normal bulk eligibility stays disabled until labelled calibration validates the 1% false-mapping target.

### Phase 10
End-to-end quality, privacy, performance, operational hardening.

The roadmap may be refined through phase-spec updates, but phase boundaries should remain explicit.

---

## Out of Scope for Early Phases

Do not prematurely implement:

- multi-user enterprise auth
- production cloud deployment
- writes into downstream healthcare production systems
- silent low-confidence auto-mapping
- model fine-tuning before evaluation data exists
- unnecessary vector databases
- mandatory local large-model runtime
- a custom coding-agent harness
- full transformation of the source roster unless a later phase explicitly adds it

---

## Important Scope Note

The original architecture includes a future transformation engine:

```text
Final Mapping
    ->
Transformation Engine
    ->
Standardized Dataset
```

The current phased product plan primarily delivers mapping/review/export first.

Do not implement source-roster transformation unless a future phase specification explicitly includes it.


## Phase 10 implemented semantics

For new Medicaid Provider Demographics V1 mappings, source_lob=MEDICAID is context;
lob_target is the exact final output column. Domain/category is metadata. Earlier
Demographics category targets apply only to legacy history. The authoritative frozen
33-pair CSV is specs/medicaid-provider-demographics-v1.csv. Structural V1 edits require
a new output schema version. Preserve existing audit records and forward-only migrations.

Use the guarded development reset/certification commands documented in README.md.
Do not run SQL-mutating pytest/browser/certification suites concurrently. Mandatory
certification must not consume paid-provider calls. Keep LOCAL_ONLY=true for synthetic
certification, and keep fixture holdout aliases out of approved memory/registry seeding.
Semantic query wording is versioned v2-source-priority; catalogue changes require index rebuild.
Stop after Phase 10; do not add new models, tiers, vector databases or cloud deployment.

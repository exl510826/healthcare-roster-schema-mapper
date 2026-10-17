# Phase 1 Specification
## Project Skeleton and Local Persistence Foundation

### Status

Approved for implementation. Decisions frozen with the user on 2026-10-16.

This document is the implementation contract for Phase 1.

Codex must read `AGENTS.md` before this file.

---

## 1. Objective

Create the minimum stable application foundation required for all later phases.

All application code in Phase 1 must follow a **functional programming paradigm**. Do not introduce object-oriented application architecture.

Phase 1 does **not** implement roster upload, header extraction, real mapping, semantic retrieval, or AI inference.

At the end of Phase 1, the project must have:

- separate `ui/` and `backend/` applications
- a working React/TypeScript/Vite frontend
- a working FastAPI backend
- connectivity to the existing local SQL Server database
- a repeatable database-migration mechanism
- a small synthetic canonical-column catalogue
- a small synthetic LOB-target catalogue
- a backend health/status endpoint
- a deterministic mock mapping provider/interface
- frontend/backend test foundations
- one minimal Playwright smoke test
- one documented local-start workflow

---

## 2. Frozen Decisions

### Repository layout

The UI and backend must be separate top-level folders.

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
    `-- phase-1-spec.md
```

Minor internal-folder changes are allowed only when they improve conventional organization without collapsing the top-level UI/backend separation.

---

## 3. Functional Programming Requirements

This rule is mandatory for Phase 1 and all later phases.

### Python backend

Prefer:

- pure functions where practical
- module-level functions
- immutable inputs/outputs
- explicit function arguments
- functions for DB access
- functions for query execution
- functions for validation
- functions/callables for provider behavior
- composition of functions instead of class hierarchies

Do not create:

```text
DatabaseManager
DatabaseService
CanonicalRepository
CanonicalService class
MappingProvider class
BaseProvider
ProviderFactory class
```

The project may use third-party libraries that internally use classes, but application code written for this project must not adopt OOP architecture.

Functional example:

```python
def build_connection_string(settings: dict[str, str]) -> str:
    ...

def open_connection(connection_string: str):
    ...

def fetch_active_canonical_columns(connection) -> list[dict]:
    ...

def mock_map_header(request: dict) -> dict:
    ...
```

Use dependency injection through function arguments/callables rather than service objects.

### Validation

Do not create a hierarchy of application model classes merely for validation.

Prefer data-oriented approaches such as:

- `TypedDict`
- dictionaries
- tuples
- primitives
- validation functions
- Pydantic functional/data adapters where useful

If FastAPI/Pydantic requires a class-based construct for a narrow framework boundary, keep it minimal and isolated. Do not allow it to shape the application's architecture into OOP.

### React frontend

Use functional React components and hooks only.

Prefer:

- functional components
- hooks
- pure helper functions
- reducers for complex state transitions
- immutable state updates

Do not use class-based React components.

---

## 4. Frontend Scope

### Stack

- React
- TypeScript
- Vite
- Vitest
- React Testing Library
- Playwright for minimal E2E smoke coverage

### Required navigation

The application shell must expose:

1. Mapping Workspace
2. Canonical Columns
3. Mapping History
4. Settings

### Page expectations

#### Mapping Workspace

Phase 1 placeholder/shell only.

It should clearly state that roster upload/mapping begins in later phases.

Do not implement file upload in Phase 1.

#### Canonical Columns

This page must retrieve and display the synthetic canonical columns persisted in SQL Server.

Phase 1 only requires read/display behavior.

Do not implement add/edit/deactivate/import/export yet.

#### Mapping History

Shell/empty-state page only.

Do not implement real history in Phase 1.

#### Settings

Shell page with safe visibility into non-secret runtime configuration if useful.

Do not expose secrets.

Do not implement model-provider configuration yet.

### Frontend states

At minimum:

- loading state
- success state
- backend/API error state
- empty canonical-data state

---

## 5. Backend Scope

### Stack

- Python
- FastAPI
- Pydantic only through minimal functional/data-oriented usage where needed
- `uv`
- `pyodbc`
- `pytest`

Use `pyproject.toml` and `uv.lock`.

Do not use `pip`/`requirements.txt` as the primary project workflow.

### Suggested dependency categories

Runtime:

- fastapi
- uvicorn
- pyodbc
- pydantic
- pydantic-settings or equivalent environment-configuration support

Development:

- pytest
- Ruff or equivalent lint/format tooling

Exact package versions should be locked by `uv.lock`.

---

## 6. SQL Server Configuration

Use the existing local Microsoft SQL Server instance.

```text
Server: ASHWATHAMA\SQLEXPRESS
Database: agent_parser
Authentication: Windows Authentication
ODBC Driver: ODBC Driver 17 for SQL Server
```

Expected environment variables:

```env
DB_SERVER=ASHWATHAMA\SQLEXPRESS
DB_NAME=agent_parser
DB_DRIVER=ODBC Driver 17 for SQL Server
DB_TRUSTED_CONNECTION=yes
```

No database username or password is required for the current local configuration.

### Connectivity

Use `pyodbc`.

Connection semantics:

```text
DRIVER={ODBC Driver 17 for SQL Server};
SERVER=ASHWATHAMA\SQLEXPRESS;
DATABASE=agent_parser;
Trusted_Connection=yes;
```

The backend must expose database connectivity through dedicated functional DB/configuration modules.

Use functions for connection-string construction, opening/closing connections, and query execution.

Do not create database manager/service/repository classes.

Do not scatter raw connection-string construction throughout service/API code.

### Database lifecycle

The database already exists.

Phase 1 must **not**:

- create the `agent_parser` database
- drop the `agent_parser` database
- recreate the database
- modify unrelated existing objects

The application is responsible only for its own schema objects/migrations.

---

## 7. Migration Requirement

A repeatable migration mechanism is required from Phase 1.

Use versioned SQL scripts with an applied-migrations tracking table. A functional Python
runner applies forward-only scripts transactionally, records checksums, and rejects edits
to applied scripts. Application objects live in the `agent_mapper` schema.

Requirements for the eventual migration solution:

- SQL Server compatible
- reproducible
- versioned
- supports forward schema changes
- works with the project's `uv` workflow
- does not require recreating the database
- clearly records applied migration versions

---

## 8. Phase 1 Database Scope

Phase 1 should implement only the minimum schema needed to prove persistence and prepare later phases.

### Required logical entities

#### `canonical_columns`

Minimum Phase 1 purpose:

- persist synthetic standardized-column definitions
- expose them through the backend
- render them in the UI

Initial fields should be sufficient to support later evolution.

Proposed Phase 1 fields:

```text
canonical_id
canonical_name
description
domain
data_type
active
created_at
updated_at
```

Later phases may add:

```text
aliases
abbreviations
negative_keywords
example_values
business_definition
catalogue_version
LOB applicability
deprecation metadata
```

Do not prematurely over-model JSON/alias structures if not required by Phase 1.

#### `lob_targets`

Minimum Phase 1 purpose:

- persist synthetic LOB targets
- expose them through the backend
- prove database/API/UI connectivity

Proposed Phase 1 fields:

```text
lob_target_id
lob_target_name
lob
entity
state
active
created_at
updated_at
```

### Tables not required yet

Do not implement final versions of these unless explicitly required by a later phase:

- source_files
- source_sheets
- source_headers
- mapping_decisions
- approved_mapping_memory
- audit_events

Future schema needs are known, but Phase 1 should avoid speculative complexity.

---

## 9. Synthetic Seed Data

Seed data must be clearly labelled as development/synthetic data.

Example canonical concepts may include:

```text
MEMBER_ID
MEMBER_FIRST_NAME
MEMBER_LAST_NAME
MEMBER_DATE_OF_BIRTH
PROVIDER_NPI
```

Example LOB targets may be synthetic placeholders.

Requirements:

- deterministic
- idempotent
- safe to run repeatedly
- must not duplicate records on every startup
- must be distinguishable from future production catalogue data

Run seeds through a separate explicit command using versioned SQL, stable synthetic IDs,
and applied-script tracking. Never seed on application startup. Seed one LOB target:
ID `synthetic.demographics`, name `Demographics`, LOB `Demographics`, entity/state NULL.
Mark development records with `is_synthetic`.

---

## 10. Backend APIs

Phase 1 should expose a minimal API surface.

### Health

```http
GET /api/health
```

Expected semantics:

- application is running
- backend can evaluate DB connectivity
- response is machine-readable
- DB failure should not be hidden

Example shape:

```json
{
  "status": "ok",
  "database": "connected"
}
```

Exact response schema may include application/version fields.

### Canonical Columns

```http
GET /api/canonical-columns
```

Returns active synthetic canonical columns.

Phase 1 is read-only.

### LOB Targets

```http
GET /api/lob-targets
```

Returns active synthetic LOB targets.

Phase 1 is read-only.

Do not add write APIs for catalogue management in Phase 1.

---

## 11. Mock Mapping Provider

Phase 1 must establish a provider abstraction without real AI.

Purpose:

- prove that mapping/model behavior can later be swapped behind an interface
- make tests deterministic
- avoid model downloads/API keys

The provider must not be presented as genuine AI inference.

The provider contract must be functional/callable-based, not class-based.

For example, prefer a callable contract conceptually equivalent to:

```python
def map_header(request: dict) -> dict:
    ...
```

Do not create `MappingProvider`, `BaseProvider`, or provider subclass hierarchies.

### Requirements

- deterministic
- no API key
- no external network dependency
- no model download
- stable test output
- isolated behind a provider interface

The approved callable takes `source_header` and `candidate_canonical_ids` and always
returns `canonical_id: NO_VALID_MAPPING`, `status: needs_review`, `provider: mock`,
and an explanation that no inference was performed. No network or model calls.

Do not hardcode fake "intelligent" healthcare decisions and describe them as model output.

The mock is a Python callable only; Phase 1 adds no mapping endpoint or mapping UI.

---

## 12. Testing

### Backend — pytest

Minimum Phase 1 coverage:

- application imports/starts
- configuration loads
- database connection layer can be exercised
- health endpoint success path
- health endpoint database-failure behavior
- canonical-columns endpoint
- LOB-targets endpoint
- seed/migration behavior once migration mechanism is frozen

### Frontend — Vitest + React Testing Library

Minimum coverage:

- application shell renders
- four navigation items render
- navigation works
- Canonical Columns loading state
- Canonical Columns success state
- Canonical Columns error state
- canonical records render from mocked API responses

### Playwright — minimal smoke test

Phase 1 Playwright scope should stay small.

Required smoke flow:

```text
Start application
    ->
Open real browser
    ->
UI loads
    ->
Navigation is visible
    ->
Navigate to Canonical Columns
    ->
Seeded canonical data is visible
    ->
Backend health is reachable/healthy
```

Do not build large workflow tests before real product workflows exist.

---

## 13. Local Startup

Phase 1 must provide one documented local-start workflow.

Goal:

```text
one documented command
    ->
backend starts
    ->
frontend starts
    ->
browser-accessible application is available
```

Use `scripts/start-local.ps1` to start the FastAPI backend and Vite frontend on Windows.
Dependency installation, migrations, and synthetic seeds are explicit setup steps.

Do not introduce Docker solely to satisfy this requirement unless explicitly approved.

Because the current development environment is Windows + local SQL Server Express, the startup mechanism should work naturally in that environment.

---

## 14. Logging and Error Handling

Phase 1 baseline:

- backend startup errors must be clear
- DB connection failures must produce actionable errors
- frontend API failures must render a visible error state
- secrets must not be logged
- raw database connection strings containing secrets must not be logged
- do not suppress exceptions without recording useful context

Advanced structured observability is not required yet.

---

## 15. Explicitly Out of Scope

Do not implement in Phase 1:

- Excel upload
- CSV upload
- sheet selection
- header-row selection/detection
- header extraction
- header normalization
- sample-value extraction
- inferred data types
- neighboring-header extraction
- manual mapping table
- mapping approval/rejection workflow
- mapping history
- mapping memory tiers
- embeddings
- semantic retrieval
- SLM/Jev/TRM inference
- confidence calibration
- production healthcare business rules
- roster transformation
- standardized output dataset generation
- external model APIs

---

## 16. Phase 1 Acceptance Criteria

Phase 1 passes only when all of the following are demonstrated.

### Repository

- [ ] `ui/` and `backend/` are separate top-level applications.
- [ ] `AGENTS.md` and `specs/phase-1-spec.md` exist.
- [ ] Python project uses `uv`, `pyproject.toml`, and `uv.lock`.
- [ ] application code follows the functional-programming rule.
- [ ] no service/repository/provider class hierarchy has been introduced.
- [ ] React uses functional components/hooks only.

### Backend

- [ ] FastAPI starts successfully.
- [ ] `/api/health` responds.
- [ ] backend connects to `ASHWATHAMA\SQLEXPRESS`.
- [ ] backend uses database `agent_parser`.
- [ ] Windows Authentication works.
- [ ] ODBC Driver 17 for SQL Server is used/configurable.
- [ ] database failure produces a clear non-success health state.
- [ ] no API key or model download is required.

### Persistence

- [ ] repeatable database migration mechanism is implemented after it is explicitly frozen.
- [ ] application-owned tables are created/updated without recreating the DB.
- [ ] synthetic canonical columns exist.
- [ ] synthetic LOB targets exist.
- [ ] repeated initialization does not duplicate seeds.

### Frontend

- [ ] React/TypeScript/Vite application starts.
- [ ] Mapping Workspace navigation is visible.
- [ ] Canonical Columns navigation is visible.
- [ ] Mapping History navigation is visible.
- [ ] Settings navigation is visible.
- [ ] Canonical Columns page displays SQL Server-backed synthetic records.
- [ ] API error state is visible and understandable.

### Tests

- [ ] backend pytest suite passes.
- [ ] frontend Vitest suite passes.
- [ ] minimal Playwright smoke test passes in a real browser.

### Startup

- [ ] one documented local-start workflow starts both UI and backend.
- [ ] UI is reachable from the host browser.

---

## 17. Required Phase Completion Report

At the end of Phase 1, Codex must provide:

1. files/components changed
2. commands run
3. database migrations applied
4. test results
5. Playwright/browser walkthrough evidence
6. known limitations
7. explicit pass/fail for every acceptance criterion

Do not mark Phase 1 complete when unresolved acceptance criteria remain.

---

## 18. Frozen Implementation Decisions

1. Versioned SQL migrations with an applied-migrations tracking table.
2. One synthetic Demographics LOB target, entity/state unspecified (NULL).
3. A separate seed command, versioned SQL, stable IDs, safe repeated execution.
4. The deterministic abstaining mock callable specified in section 11.
5. `scripts/start-local.ps1` starts both applications.
6. React with Bootstrap CSS; functional components and hooks only.

All six decisions were explicitly confirmed by the user before implementation.

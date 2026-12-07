# Mapper Agent

**Turn inconsistent healthcare roster headers into reviewed, reusable column mappings.**

Healthcare providers send the same information under different names: `Rendering NPI`, `Provider NPI`, or just `NPI`. Mapper Agent helps an operator connect those incoming columns to a shared definition and the correct output field, without starting from scratch for every file.

### A simple example

| Incoming file column | Standard meaning in the app | Output field |
|---|---|---|
| Rendering NPI | PROVIDER_NPI | NPI |
| Given Name | PROVIDER_FIRST_NAME | FirstName |
| Surname | PROVIDER_LAST_NAME | LastName |
| Internal Comment | No valid mapping, if the operator confirms | — |

The current implementation supports **Medicaid Provider Demographics V1**, with **33 defined output fields**. **V2** adds repeating Specialty and Language fields using numbered targets such as `Specialty_2` and `Provider_language_42`; V1 remains available. A sheet is automatically approved only when every column reuses an exact Tier 0 decision. Other sheets require review before export. The result is a mapping report in Excel or JSON; transforming all source data rows into a new roster is outside the current scope.

## What we are building

A local-first workspace that makes repeated roster onboarding faster, while keeping people in control of the result.

- **Confirm the right headers.** Upload Excel or CSV, inspect the sheet, and save the header row. Identical files can reuse a previous valid header confirmation.
- **Reuse approved knowledge.** Check previous layouts, roster-specific decisions, similar rosters, and a reviewed shared dictionary before using AI.
- **Get help with unfamiliar columns.** Combine word search (BM25) and header-only cosine using RRF: best 10 per search, final Top-5. Ask JEV in batches, then send unresolved columns to local Qwen.
- **Review with evidence.** Search mapping dropdowns, inspect candidate scores and model requests/responses, retry unresolved columns, and see exactly what blocks approval.
- **Keep a record.** Save drafts, preserve older revisions, track approvals, and export the approved mapping.

```mermaid
flowchart LR
    A[Excel / CSV] --> B[Confirm headers]
    B --> C[Reuse approved mappings]
    C -->|All columns Tier 0| F[Export mapping]
    C -->|Otherwise| D[Check remaining columns: search → JEV → Qwen]
    D --> E[Human review and approval]
    E --> F[Export mapping]
    E --> G[Approved knowledge for future files]
    G --> C
```

**Under the hood:** a React/TypeScript/Bootstrap UI calls a Python/FastAPI backend. SQL Server stores files' metadata, headers, mappings, history, and search vectors. Uploaded files stay in local storage. Ollama runs embeddings and Qwen locally; JEV is an optional external API. Only limited, masked column context is sent to JEV—not entire rosters.

## Set up on Windows

### 1. Install the prerequisites

| Tool | What you need |
|---|---|
| Git | To clone the repository |
| Python and uv | Python 3.12+; `uv` manages backend dependencies and can provision Python |
| Node.js and npm | Node.js 22.12+ |
| SQL Server | A local instance, such as SQL Server Express, with Windows Authentication |
| SQL Server ODBC driver | Microsoft ODBC Driver 17 for SQL Server, matching your Python architecture |
| Ollama | For semantic search and local Qwen; manual mapping works without it |

No Docker or SQL username/password is required for the supported Windows Authentication setup. Qwen3-8B needs enough available memory to load a large local model.

### 2. Get the code

These instructions use the feature branch containing the current workflow:

```powershell
git clone --branch feature/hybrid-retrieval-and-documentation https://github.com/SNEHILUPADHYAY007/healthcare-roster-schema-mapper.git
Set-Location healthcare-roster-schema-mapper
```

Already have the project? Open PowerShell in that repository folder instead.

### 3. Prepare the database and configuration

In SQL Server Management Studio, connect to your SQL Server using **Windows Authentication**. For a new installation, create a database with this SQL:

```sql
IF DB_ID(N'agent_parser') IS NULL
    CREATE DATABASE agent_parser;
```

Your Windows account needs permission to connect and create application tables in this database. If the database already exists, keep it; do not recreate it.

Back in PowerShell, copy the example configuration **only on first setup**:

```powershell
Copy-Item backend/.env.example backend/.env
notepad backend/.env
```

Set the database values to match your own instance. For a local Express instance, for example:

```dotenv
DB_SERVER=.\SQLEXPRESS
DB_NAME=agent_parser
DB_DRIVER=ODBC Driver 17 for SQL Server
DB_TRUSTED_CONNECTION=yes
LOCAL_ONLY=true
```

The supplied example contains the original developer's SQL Server name—replace it. Keep `LOCAL_ONLY=true` initially to disable paid JEV calls. Preserve an existing `.env` when updating an installation.

### 4. Install dependencies and database tables

Run from the repository root:

```powershell
Set-Location backend
uv sync --locked --python 3.12
uv run --locked python -m app.db.migrate migrate
Set-Location ../ui
npm.cmd ci
Set-Location ..
```

The migration command creates or updates the `agent_mapper` tables and installs **V1 (33 fields)** and **V2 (43 field definitions, including repeating Language and Specialty)** with their business definitions. It does not create sample uploads or approved test mappings. There is no need to run demo reset, certification, or legacy seed commands to start using the app.

### 5. Prepare local suggestions

For semantic search and Qwen, install Ollama and make sure `ollama` is available in PowerShell. With the Ollama service running, download the models:

```powershell
ollama pull qwen3-embedding:0.6b
ollama pull qwen3:8b
```

If Ollama is not already running, start `ollama serve` in a separate terminal and keep it open. The default backend URL is `http://localhost:11434`. Model downloads can take time; the embedding model finds candidates, and Qwen helps decide between them.

Build the search index from the installed catalogue:

```powershell
Set-Location backend
uv run --locked python -m app.semantic.commands rebuild-semantic-index
Set-Location ..
```

A successful build reports `ready`. Rebuild after changing the catalogue. You can skip this step and the model downloads to use manual mapping; AI suggestions will be unavailable.

### 6. Start the app

From the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

| Address | Purpose |
|---|---|
| http://127.0.0.1:5173 | Open the application |
| http://127.0.0.1:8000/api/health | Check database connectivity |
| http://127.0.0.1:8000/docs | Browse the backend API |

Keep the terminal running. **Ctrl+C** stops the UI and backend. On later visits, start Ollama if needed, then use the same app startup command. You do not need to repeat dependency installation or model downloads.

## Try your first file

Save the following as `MEDICAID_TX_R100_ExampleClinic_20261019T090000.csv`. These are fictional example values:

```csv
Rendering NPI,Given Name,Surname,Internal Comment
0123456789,Asha,Rao,For internal review
```

1. Open **Process a File**, choose the active **Medicaid Demographics** format, and upload the CSV.
2. In **Header Detection and Mapping**, check the CSV's status. If it needs header review, open **Review headers**, choose the correct row, then click **Extract Headers** and **Save Header**.
3. Click **Review mapping** in the pipeline results, or **Go to Mapping** in header review. You can also use **Map Columns** to find sheets ready to map or continue an existing mapping.
4. Review the mapping grid. Use the dropdowns to select the standard fields in the example table above. For `Internal Comment`, choose `NO_VALID_MAPPING` if no output field applies. A fresh database has no previous approved file mappings; suggestions depend on the configured models and still need your review.
5. If the sheet is marked **Auto-approved (Tier 0)**, skip to export. Otherwise, **Save Draft**, enter a reviewer name, and **Approve File Mapping**. If approval is disabled, the explanation beside it identifies what needs attention and highlights affected columns.
6. Download the approved **Mapping Excel** or **Mapping JSON** report from **Past Mappings**. Reopen it later to inspect the saved decisions and revisions.

Use **Process a File** to choose an output format and upload a roster. This page opens when you refresh the browser. Open **Observability → File Lifecycle** to see each sheet’s status and pick up where you left off. **Header History** and **Past Mappings** contain saved results and downloads.

### Validate and split workbooks

Choosing a roster runs the local file splitter. CSV and standard workbooks with one data sheet pass through. Standard workbooks with multiple populated data sheets generate one workbook per sheet. Select **Keep standard workbooks together** to map those sheets from the original workbook. PDI filenames such as `MDCD_CO_DLG_17_ExampleClinic_ALL_123456_20261207.xlsx` use change-type rules instead. ALL groups tabs by change type and splits ACT tabs individually. Other PDI transaction types pass through with their matching data sheets. PDI inputs require a visible CONTROL sheet and a data sheet with a candidate row of at least eight populated cells.

Use **Download workbook** to get the splitter's output. CONTROL sheets stay in the generated workbooks. The mapper excludes control, instruction, hidden and ineligible tabs from header review. Split children retain cell formatting and formulas as stored expressions. Formulas that reference removed tabs and specialized Excel features may need adjustment in Excel.

For roster-specific aliases, optionally point `ROSTER_SPLITTER_CONFIG` in `backend/.env` at a local JSON file. Relative paths are resolved from `backend`. The roster ID is the key. For example, `{"MDCD_CO_DLG_17":{"department":"Example","sheets":[{"sheet_names":"Provider Adds;New Providers","change_type":"ADD","entity_type":"INDIVIDUAL"}]}}`. With this file configured, a PDI roster must have an entry with a department. Otherwise the splitter uses standard change-type aliases.

### Complexity processing before header review

The app prepares each splitter output locally. **SIMPLE** checks for roster records and removes excluded or empty sheets, preserving the CONTROL sheets. **MEDIUM** holds the workbook for manual review. **COMPLEX** runs its configured local transform, then applies the SIMPLE checks. Standard uploads default to SIMPLE. Failed and held outputs remain downloadable from **Validate and Split**.

**Header Detection and Mapping** shows every eligible sheet across the resulting files. The pipeline saves confidently detected headers and prepares a mapping draft. An uncertain sheet waits for you to open **Review headers**, select and extract the correct row, and click **Save Header**. Draft generation then continues for that sheet. Other sheets continue while it waits. Review and approve each mapping draft before exporting. Select **Review all headers before starting mapping** on the upload page if you want to choose and save every header row yourself.

Run the standard forward migration command after updating the checkout. SQL Server records the per-output result and start/end times. The workbook's cleaned first-row column layout stays separate from header detection. It gets a reusable, versioned JSON snapshot that can be downloaded under **Complexity Processing**. When sheet removal requires rewriting a workbook, cached formula values are used. Files forwarded byte-for-byte retain their original formulas.

For roster-specific routing, set `ROSTER_COMPLEXITY_CONFIG` in `backend/.env` to a local JSON file. Relative paths are resolved from `backend`. The keys under a roster ID use the splitter's canonical change type such as `ADD`, `CHANGE`, or `TERM`. Configured PDI files with missing routes fail with an explanation. `DEFAULT` is an optional fallback within a roster.

```json
{
  "avoid_sheet_keywords": ["instruction", "readme"],
  "empty_row_phrases": ["no data", "no records"],
  "routes": {
    "MDCD_CO_DLG_17": {
      "ADD": "SIMPLE",
      "TERM": "MEDIUM",
      "CHANGE": {
        "complexity": "COMPLEX",
        "script": "transform_co.py",
        "roster_name": "Example Clinic",
        "script_config": {}
      }
    }
  }
}
```

For COMPLEX routes, install the trusted script in the directory named by `ROSTER_COMPLEXITY_SCRIPTS_DIR`. The script receives six arguments in order: input workbook, local config JSON, roster name, ISO date, version (1 for local uploads), and output workbook. It must preserve CONTROL and write headers in row 1. The backend runs the script in a temporary local directory with a bounded timeout (`ROSTER_COMPLEXITY_TIMEOUT_SECONDS`, default 90). A successful transform exposes a separate `-T.xlsx` download. Files and script output stay local. The app uses SQL Server and local storage for this stage, so no GCS, Pub/Sub, PostgreSQL or Ab Initio services are needed.

**Standard Columns** lets you choose the output format to edit. Use **Add a line of business** to create a Medicare, Dental, or custom format. Then use **Add Standard Column** to enter its first standard column and LOB target together. For example, add `MEDICARE_PTAN` with the target `PTAN` and the LOB `MEDICARE`. You can also use the sample JSON under **Import catalogue** to add several columns to the selected format. A successful save rebuilds the search index automatically.

The new format appears in **Process a File** once it has an active column mapped to an active target. Select that format when uploading. For example, upload `MEDICARE_TX_R100_ExampleClinic_20261019T090000.csv` using the Medicare format. The mapping grid and AI shortlist use only that format's fields. Each line of business can have one active version, and older uploads keep their original format.

**Tier 3 Review** is where you approve or reject staged entries. Select a status card to switch lists. **Download all staging rows (CSV)** exports pending, approved, and rejected entries across all pages. In **Staging entries → Approved**, choose **Move back to staging** to put an approved entry back in Pending. **System Information** contains service diagnostics, model settings, the review policy, and the semantic index.

## Optional: enable JEV

For the complete JEV → Qwen flow, create an API key in the [TypeSafe console](https://console.typesafe.ai/) and make sure your TypeSafe account has available credit. Set the following in `backend/.env`:

```dotenv
LOCAL_ONLY=false
JEV_ENABLED=true
```

Add your key to the ignored `backend/backend.env` file:

```dotenv
TYPESAFE_API_KEY=your_key_here
```

Restart the backend after configuration changes. JEV handles unresolved columns in batches; columns it cannot confidently classify can continue to local Qwen. The mapping screen provides saved prompt/response popups and downloads after processing finishes. Keep real keys out of Git and frontend files.

## If something does not start

| Symptom | Check |
|---|---|
| Database unavailable | SQL Server is running; `.env` has your instance name; ODBC Driver 17 is installed; your Windows account can connect. |
| Database health passes but tables are missing | Run the migration command from step 4. |
| Port 5173 or 8000 is occupied | An app instance may already be running. Use it, or stop its terminal before starting another. |
| Suggestions or Qwen are unavailable | Ollama is running, both models are downloaded, and the search index is ready. Manual dropdown choices remain available. |
| JEV is skipped or fails | Check `LOCAL_ONLY`, the API key, and JEV account credit. Inspect the model-call popup for the saved result. |

Local startup logs are in `.local/backend.stderr.log` and `.local/frontend.stderr.log`.

## Go deeper

- [Scalar/vector examples and V2 setup](docs/guide/08-scalar-vector-fields.md): repeating fields, wildcard templates, and automatic occurrence selection.
- [V2 catalogue changes](docs/V2-CATALOGUE-AMENDMENTS.md): new fields, updated output names, and a workbook for testing.

- [Complete application explanation](docs/AGENT-MAPPER-EXPLAINED.md): architecture, tiers, vectors, AI examples, and every table.
- [Visual database walkthrough](docs/ui/backend-tables-walkthrough.html): download and open the HTML file to follow records through all 24 tables.
- [Documentation index](docs/guide/README.md): focused guides for the UI, backend, AI, and testing.
- [Testing guide](docs/guide/04-testing-framework.md): tests use the separate `agent_parser_cr001_test` database and synthetic providers. Do not point test or demo-reset commands at your working database.

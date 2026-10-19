# Agent-Mapper

Map healthcare roster column names to standard output fields, with human review before approval.

**Example:** `Rendering NPI` → `PROVIDER_NPI` → output field `NPI`.

Upload Excel or CSV files, confirm their headers, review suggested mappings, and export the approved result. The current output definition covers **33 Medicaid Provider Demographics fields**.

## How it works

```text
Upload → Confirm headers → Suggest mappings → Review & approve → Export
```

- Reuses previously approved mappings first.
- Uses semantic search, JEV, and local Qwen for columns that still need help.
- Keeps drafts, approvals, model responses, and changes available for review.

The app exports mapping reports; it does not transform the source roster into a new dataset.

## Run locally

From the repository folder in PowerShell, after setup:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

Open **http://127.0.0.1:5173**. Keep the terminal open; **Ctrl+C** stops both servers.
API documentation: **http://127.0.0.1:8000/docs**. Local logs: `.local/`.

<details>
<summary><strong>First-time setup</strong></summary>

Requires Windows, SQL Server with Windows Authentication, ODBC Driver 17, Python 3.12+, `uv`, and Node.js 22.12+.

Run from the repository folder. Copy the environment example only if you do not already have `backend/.env`:

```powershell
Copy-Item backend/.env.example backend/.env
```

Update its database settings to point to your existing SQL Server database, then install dependencies and apply migrations:

```powershell
Set-Location backend
uv sync --locked --python 3.12
uv run --locked python -m app.db.migrate migrate
Set-Location ../ui
npm.cmd ci
Set-Location ..
```

These commands do not create a database or load demo records. Catalogue and model configuration are explained in the guides below. Manual mapping needs no API key. Keep keys in ignored backend environment files.

</details>

## Use the app

1. **Header Detection History:** upload a file, review the header row, extract, and save headers.
2. **Mapping Workspace:** follow progress and start mapping.
3. **Mapping History:** review choices, save the draft, approve the sheet, and export Excel or JSON.
4. **Canonical Columns / Settings:** inspect output definitions and model configuration.

Suggestions always need human approval. The mapping screen explains approval blockers and lets you inspect JEV/Qwen requests and responses.

## Learn more

| Looking for | Read this |
|---|---|
| One complete explanation, with examples | [Application guide](docs/AGENT-MAPPER-EXPLAINED.md) |
| A visual tour of all tables and record flow | [Download and open the offline HTML walkthrough](docs/ui/backend-tables-walkthrough.html) |
| Shorter guides by topic | [Documentation index](docs/guide/README.md) |
| Test commands and database safety | [Testing guide](docs/guide/04-testing-framework.md) |
| Current workflow changes and test results | [CR-002 completion](specs/changes/CR-002-completion.md) |

**Built with:** React · TypeScript · Bootstrap · FastAPI · SQL Server · JEV · local Ollama/Qwen.

Tests use a separate database, `agent_parser_cr001_test`. Follow the testing guide rather than running test or demo-reset commands against your working database.

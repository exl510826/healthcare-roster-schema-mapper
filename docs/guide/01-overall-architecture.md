# 1. Overall architecture

[Guide index](README.md) · [Complete example](07-worked-example.md)


## Find a topic

- [1.1 The business problem, before discussing technology](#11-the-business-problem-before-discussing-technology)
- [1.2 The application has four physical parts](#12-the-application-has-four-physical-parts)
- [1.3 What runs on which address?](#13-what-runs-on-which-address)
- [1.4 From file to mapping: the complete flow](#14-from-file-to-mapping-the-complete-flow)
- [1.5 Three ways to propose the same mapping](#15-three-ways-to-propose-the-same-mapping)
- [1.6 Why memory comes before AI](#16-why-memory-comes-before-ai)
- [1.7 What the three model-related pieces do](#17-what-the-three-model-related-pieces-do)
- [1.8 A rule check is different from an AI recommendation](#18-a-rule-check-is-different-from-an-ai-recommendation)
- [1.9 Saved state, browser state and history](#19-saved-state-browser-state-and-history)
- [1.10 Two separate kinds of human approval](#110-two-separate-kinds-of-human-approval)
- [1.11 What the ten phases contributed](#111-what-the-ten-phases-contributed)
- [1.12 Current product boundary](#112-current-product-boundary)
- [1.13 Where these parts live in code](#113-where-these-parts-live-in-code)

## 1.1 The business problem, before discussing technology

Suppose three provider files contain the same kind of information under different column names:

| File | Incoming column | Actual meaning |
|---|---|---|
| A | `NPI` | Provider national identifier |
| B | `NPI 1` | Provider national identifier |
| C | `Rendering NPI` | Provider national identifier |

You do not want three separate internal meanings merely because the spelling differs.

```text
NPI ────────────┐
NPI 1 ──────────┼──→ PROVIDER_NPI ──→ NPI
Rendering NPI ──┘       internal        output
```

Agent-Mapper helps an operator establish, review and save this connection.

The middle name is a **canonical**: a stable internal field definition. The final name comes from the chosen **output schema**: the list of columns expected by a business output.

### A second example

```text
FName / Prov FName / Given Name
               ↓
       PROVIDER_FIRST_NAME
               ↓
           FirstName
```

The app must also handle `Vendor_Comments`, which may have no place in the output. It supports an explicit **NO_VALID_MAPPING** answer instead of forcing a wrong field.

## 1.2 The application has four physical parts

```text
YOUR BROWSER
  React UI: buttons, selectors, tables, local unsaved edits
         │ HTTP requests through /api
         ▼
PYTHON BACKEND
  FastAPI: receives requests, parses files, checks choices,
  runs memory/model operations, saves governed decisions
         │                        │
         ▼                        ▼
SQL SERVER                  LOCAL FILE STORAGE
  definitions                 original uploaded Excel/CSV
  saved decisions             reopened for preview/extraction
  history
  approved memory
  model search vectors
```

| Part | Why it exists | What it does not replace |
|---|---|---|
| UI | Lets a person inspect and review work. | Backend validation. A disabled button is not the final protection. |
| Backend | Applies the actual rules and coordinates work. | Human approval of uncertain meaning. |
| SQL Server | Keeps durable records and relationships. | The original uploaded file. |
| File storage | Keeps source workbooks/CSVs locally. | Saved decisions and audit history. |

**Example:** selecting `PROVIDER_NPI` changes browser state first. The backend and SQL Server receive that mapping only when a save request is sent.

## 1.3 What runs on which address?

```text
http://127.0.0.1:5173  → UI development server
           /api/...   → Vite forwards the request
http://127.0.0.1:8000  → FastAPI backend
http://localhost:11434 → local Ollama model service
ASHWATHAMA\SQLEXPRESS → SQL Server / agent_parser database
```

`127.0.0.1` and `localhost` mean this machine. Ollama is needed for local model work, not for choosing a canonical manually.

The launcher starts UI/backend processes. It does not recreate the database or apply migrations automatically.

## 1.4 From file to mapping: the complete flow

```text
1. Upload Excel/CSV + choose output schema
                  ↓
2. Inspect worksheet and select the real header row
                  ↓
3. Extract raw names, positions, limited samples, types and neighbors
                  ↓
4. Open mapping table
                  ↓
5. Choose how to obtain a proposal
   ├── choose a canonical manually
   ├── Resolve memory → Apply matched suggestions
   └── Retrieve semantic candidates → optionally Get AI recommendation
                  ↓
6. Backend configuration derives the default output target
                  ↓
7. Rules evaluate the proposal; show review/block evidence
                  ↓
8. Human Approve / Reject / No Mapping
                  ↓
9. Save mapping + revision + audit + approved-memory changes
                  ↓
10. Reopen / inspect History / export saved mappings
```

The numbered sequence is a user journey. It is **not one automatic job** started by uploading a file. Several steps require separate clicks.

## 1.5 Three ways to propose the same mapping

### Manual choice

```text
You recognize NPI 1
 → search PROVIDER_NPI in the dropdown
 → select it
 → backend supplies target NPI
```

No embedding or decision model is required.

### Approved memory

```text
An earlier human approved an applicable answer
 → Resolve memory finds it
 → Apply copies it into an undecided row
 → you review it
```

Memory is deterministic: fixed code compares stored facts. It is not a model guessing again.

### Semantic search and optional AI advice

```text
No trusted memory answer
 → local semantic search offers candidate meanings
 → you choose a candidate yourself
                 OR
 → ask JEV/local Qwen for bounded advice
 → review that advice
```

All three paths converge on the same canonical/target validation and human-governed save process.

## 1.6 Why memory comes before AI

Imagine an approved roster with 28 well-understood columns. Next month's file uses the same structure.

```text
Reuse 28 reviewed answers
          ↓
No reason to ask a model 28 times for the same meanings
```

The memory sequence is:

| Tier | Looks for | Example |
|---|---|---|
| 0 | Exact ordered structure and column position | Same header layout as an approved file. |
| 1 | Same roster context and same normalized header | Same LOB/state/roster/provider; columns reordered. |
| 2 | Similar structure and same normalized header | Another roster with 28 shared headers out of 29. |
| 3 | Human-reviewed registry knowledge | Reviewed `Npi Type 1` alias. |

A match ends the memory search for that row. A conflict also ends it, but requires correction/review instead of selecting an answer.

Detailed hit/miss/conflict examples are in [Memory](06-terms-database-memory.md#64-memory-is-a-search-for-reviewed-evidence).

## 1.7 What the three model-related pieces do

| Piece | Question it answers | Result |
|---|---|---|
| Embedding search | Which canonical fields might mean something similar? | Ranked candidate list. |
| JEV | Which supplied option fits best, or should we abstain? | Bounded recommendation. |
| Local Qwen | Can local reasoning resolve an uncertain/unavailable JEV case? | Bounded recommendation or review. |

None chooses an arbitrary output target. For V1:

```text
Chosen canonical PROVIDER_NPI
          ↓ catalogue configuration
Target NPI
```

## 1.8 A rule check is different from an AI recommendation

Example:

```text
Model says PROVIDER_NPI, confidence .99
User-selected target is DateOfBirth
                 ↓
Backend rejects the invalid canonical/target pair
```

A large model score does not override a deterministic rule.

Checks include current source extraction, active definitions, allowed target, genuine recommendation evidence, duplicate canonical proposals and memory conflicts.

The policy then labels the proposal:

```text
Blocked      → cannot approve until corrected
Needs Review → individual human review
Eligible     → may participate in human bulk approval
```

Eligibility needs validated calibration. The shipped uncalibrated policy does not invent a threshold merely to enable the bulk button.

## 1.9 Saved state, browser state and history

Suppose SQL has this decision:

```text
Revision 2: PROVIDER_NPI → NPI / Approved
```

You change the canonical in the browser:

```text
BROWSER: new choice / Draft / unsaved
DATABASE: still revision 2 / old Approved choice
```

After a successful meaningful save:

```text
DATABASE: revision 3 / new choice / Draft
AUDIT: old state → new state
MEMORY: old reviewed revision no longer active
```

An audit event is the record of a change. A catalogue version is a snapshot of the definitions/configuration. A mapping revision counts changes to one saved source-header decision. These are three different histories.

## 1.10 Two separate kinds of human approval

```text
Approve a source mapping
  "I accept this answer for this uploaded column."

Approve a Tier 3 staging entry
  "I accept this knowledge for future matching in its scope."
```

AI advice can create pending Tier 3 staging before Mapping Save. It cannot promote itself into the reusable registry.

This separation prevents “the model said it once” from immediately becoming trusted global knowledge.

## 1.11 What the ten phases contributed

| Phase | Capability added | Practical example |
|---|---|---|
| 1 | App/database foundation | Browser connects to backend; health checks SQL. |
| 2 | File ingestion and extraction | Select row 4 as the header. |
| 3 | Manual mapping and export | Choose a canonical, review, save. |
| 4 | Managed catalogue/versioning | Add an alias and retain a configuration snapshot. |
| 5 | Audit/revisions/history | See Draft → Approved → reopened. |
| 6 | Four memory tiers | Reuse an approved roster answer. |
| 7 | Local semantic candidates | Offer five possible meanings for a new header. |
| 8 | JEV/Qwen advice and staging | Ask for bounded advice; separately review discovered knowledge. |
| 9 | Rules/calibration/policy | Block an invalid target and control bulk eligibility. |
| 10 | V1 output alignment and certification | 33 fixed canonical-to-output pairs and dedicated synthetic fixtures. |

Later phases refine older behavior. For example, the old synthetic `Demographics` category target is not the meaning of a new V1 output target.

## 1.12 Current product boundary

**The app exports a mapping report.** Example row:

```text
NPI 1 → PROVIDER_NPI → NPI / approved / tier_3
```

A future transformed roster would contain provider values arranged into output columns:

```text
NPI,FirstName,ZipCode
0000001000,Example,00501
```

The app has transformation metadata and a pure value-normalization helper, but the complete source-row transformation/output-file path is not connected to the normal UI/API.

Other current constraints include no production multi-user login, no cloud deployment flow, and known limitations around manual Tier 3 schema selection and partial multi-request saves. The UI/backend guides explain their exact effects.

## 1.13 Where these parts live in code

| Part | Source |
|---|---|
| Page navigation | [App.tsx](D:/Mapper/ui/src/App.tsx) |
| Upload and inspection | [MappingWorkspace.tsx](D:/Mapper/ui/src/MappingWorkspace.tsx) |
| Mapping table and actions | [ManualMapping.tsx](D:/Mapper/ui/src/ManualMapping.tsx) |
| Backend assembly | [main.py](D:/Mapper/backend/app/main.py) |
| Governed save | [mapping_decisions.py](D:/Mapper/backend/app/db/mapping_decisions.py) |
| Memory algorithm | [resolver.py](D:/Mapper/backend/app/memory/resolver.py) |
| Model advice flow | [reasoning/service.py](D:/Mapper/backend/app/reasoning/service.py) |

[Next: every screen and control](02-ui-working.md)

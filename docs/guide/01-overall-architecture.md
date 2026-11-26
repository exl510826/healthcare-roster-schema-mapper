# Overall architecture: how the parts fit together

[Guide index](README.md) · [Main guide](../AGENT-MAPPER-EXPLAINED.md)

Updated 20 October 2026. Start here for the product, its pages, the backend and the way reviewed work becomes reusable. All examples are fictional.

## Candidate search update — 25 October 2026

Candidate search now combines BM25 word search and header-only cosine over the same allowed fields, best 10 each. RRF merges their positions and keeps final Top-5 for JEV/Qwen. A sheet skips manual approval only when every column reuses an exact Tier 0 decision.

[Examples, window 10 and table flow](09-hybrid-candidate-search.md).

## The product and its parts

### What the application gives you

Agent-Mapper answers: **“What does each incoming column mean, and which output field should it use?”**

| Incoming column | Internal meaning | Output field |
|---|---|---|
| Rendering NPI | PROVIDER_NPI | NPI |
| Given Name | PROVIDER_FIRST_NAME | FirstName |
| Family Name | PROVIDER_LAST_NAME | LastName |
| Vendor Note | NO_VALID_MAPPING | No output field |

You review the answers and approve the whole sheet. The app saves the approved mapping, its history, and knowledge that may help with later files.

**The download is a mapping report.** It describes column connections. It does not yet rearrange and transform every provider row into a new business roster. Value-cleaning rules exist as configuration/helpers, but the full transformed-roster download is not connected to the normal UI.

```mermaid
flowchart LR
  Raw["Rendering NPI<br/>sender's label"] --> Meaning["PROVIDER_NPI<br/>business meaning"]
  Meaning --> Output["NPI<br/>configured output field"]
  Note["Vendor Note"] --> None["NO_VALID_MAPPING<br/>explicitly leave it unmapped"]
```

### Five names to keep separate

| Name | Example | Plain meaning |
|---|---|---|
| Raw header | `Rendering NPI` | The original column label, kept unchanged. |
| Normalized header | `rendering npi` | A cleaned spelling used for comparisons. |
| Canonical / Standardized Col | `PROVIDER_NPI` | The stable definition of the information. |
| LOB Target | `NPI` | The exact output column name. The UI keeps this older technical label. |
| Source LOB | `MEDICAID` | The business context of the incoming file. |

`Provider Identifier` is a category. It is not an output column. `MEDICAID` is the source business. It is not the NPI output field either.

An **output schema** is the named set of expected output fields. The current V1 schema is `MEDICAID_PROVIDER_DEMOGRAPHICS_V1`, with 33 fixed canonical/output pairs.

V2 is also available: **41 scalar fields plus 2 repeating fields**, Specialty and Language. This includes the [billing, directory and age additions](../V2-CATALOGUE-AMENDMENTS.md), TIN output name and PROVIDER_TYPE name. V1 keeps its original fixed definitions. Choose V2 before uploading a file with these fields.

```mermaid
flowchart LR
  Source["Language 1 / Language_42"] --> Meaning["One canonical: PROVIDER_LANGUAGE"]
  Meaning --> Kind["SQL field_type = vector<br/>template = Provider_language_*"]
  Kind --> Slot["Backend reads occurrence 1 / 42"]
  Slot --> Target["Separate targets: Provider_language_1 / Provider_language_42"]
```

Repeating business fields and search embeddings are different uses of the word vector. A repeating Language field keeps occurrences separate; an embedding is a list of numbers used to compare text. Neither requires a new vector database. See [scalar/vector fields](08-scalar-vector-fields.md) and the [complete data model](../DATA-MODEL.md).

The model recommends the meaning. The catalogue supplies the output field:

```text
Model recommends PROVIDER_NPI
                ↓ look up the configured default
Backend fills NPI
```

### Where the parts run

```mermaid
flowchart TB
  Person["You"] --> UI["React + Bootstrap UI<br/>localhost:5173"]
  UI --> API["Python FastAPI backend<br/>localhost:8000"]
  API --> DB["SQL Server<br/>agent_parser database"]
  API --> Files["Local uploaded Excel/CSV files"]
  API --> Embed["Local embedding model<br/>qwen3-embedding:0.6b"]
  API --> Qwen["Local decision model<br/>qwen3:8b"]
  API --> JEV["Hosted JEV API<br/>when enabled and needed"]
```

| Part | Job | Example |
|---|---|---|
| Browser | Shows pages, choices and unsaved edits. | You change a dropdown. |
| Backend | Parses files, checks rules, calls models and saves results. | It refuses an invalid canonical/target pair. |
| SQL Server | Keeps definitions, progress, decisions, history, memory and vectors. | A draft survives reopening. |
| Local storage | Keeps the original uploaded file. | Preview reads the workbook again. |
| Ollama | Runs the two local models, normally on port 11434. | Converts a new header into a search vector. |
| JEV | Chooses among supplied candidate meanings. | Returns a choice or asks for review. |

The browser never connects directly to SQL or receives the JEV key. The backend does that work. Starting the app does not automatically reset, seed or migrate the database.

### The current journey

```mermaid
flowchart TD
  Upload["Header Detection History<br/>choose output and upload"] --> Cache{"Matching confirmed headers?"}
  Cache -->|Yes| Reuse["Reuse saved header interpretation"]
  Cache -->|No| Detect["Preview → Extract Headers → Save Header"]
  Detect --> Start["Workspace or Mapping History<br/>Start Mapping"]
  Reuse --> Start
  Start --> Memory["Check reviewed memory: tiers 0–3"]
  Memory -->|Matched| Draft["Saved mapping draft"]
  Memory -->|Conflict or unsafe header| Manual["Human resolves the row"]
  Memory -->|No answer| Search["BM25 + header cosine → RRF → Top-5"]
  Search --> JEV["JEV batches"]
  JEV -->|Clear answer| Draft
  JEV -->|Uncertain or unavailable| Qwen["Qwen batches for unresolved columns"]
  Qwen --> Draft
  Manual --> Draft
  Draft --> Review["Review all rows → Save Draft"]
  Review --> Approve["Approve File Mapping"]
  Approve --> History["Fixed approved snapshot<br/>Mapping History and exports"]
  Approve --> Learned["Reviewed memory for later files"]
```

Uploading starts header work. **Entering a confirmed sheet's mapping editor for the first time starts its saved mapping job.** Opening it again reuses that job. A deliberate Re-run Mapping can call providers again.

## The navigation order and each page's job

| Page | Use it for | Example |
|---|---|---|
| **Mapping Workspace** | Watch progress across sheets: headers, mapping, review and approval. | “Headers saved; 16/16 processed; mapping ready for review.” |
| **Header Detection History** | Upload files, inspect/reject/reopen sheets, confirm headers and download header reports. | “The real header is row 4.” |
| **Mapping History** | Start or resume mapping, review mapping revisions, inspect metrics and download approved mapping reports. | “Continue M1” or “View approved M2.” |
| **Canonical Columns** | Manage the field dictionary, allowed output relationships, aliases and catalogue history. | “NPI 1 is another spelling of PROVIDER_NPI.” |
| **Tier 3 Review** | Approve or reject staged entries. | “Approve this discovery for future reuse.” |
| **System Information** | Inspect model settings, policy and index status. | “Check whether the semantic index is ready.” |

Workspace is the overview. Header work and mapping work have separate pages and separate saved states. There is no Manual Mapping button beside Save Header.

## How a page gets its information

```mermaid
sequenceDiagram
  participant You
  participant UI as UI page
  participant API as Backend API
  participant SQL as SQL tables
  You->>UI: Open Mapping Workspace
  UI->>API: GET /api/sheet-cards
  API->>SQL: Read files, sheets, confirmations and latest runs
  SQL-->>API: Stored facts
  API->>API: Calculate each sheet's visible status and metrics
  API-->>UI: Sheet cards
  UI-->>You: Show completed and pending stages
```

A **card is not a database table**. It is a view assembled from several tables. For example, “Headers Saved” is calculated from the current extraction, confirmation and rejection state. It is not copied from the original filename or guessed by the browser.

## The main file-to-decision hierarchy

```mermaid
flowchart TD
  F["source_files<br/>one upload"] --> S["source_sheets<br/>one row per worksheet"]
  S --> H["source_headers<br/>one row per physical column and extraction"]
  S --> W["sheet_workflows<br/>current confirmation/rejection state"]
  S --> HC["header_confirmations<br/>fixed saved header snapshots"]
  S --> R["sheet_mapping_runs<br/>M1, M2, ...; draft rows and approved snapshots"]
  S --> FP["structure_fingerprints<br/>header-layout signatures"]
  H --> D["mapping_decisions<br/>reviewed outcome for a header"]
  D --> M["approved_mapping_memory<br/>usable reviewed evidence"]
  FP --> M
  R -.->|"approval writes decisions through backend"| D
  R -.->|"row IDs inside rows_json"| H
  D -.-> A["audit_events<br/>history of changes"]
  W -.-> A
  R -.-> A
```

Solid arrows in this diagram follow stored parent/child references. Dashed arrows show application flow or IDs inside JSON. **There is no direct `run_id` foreign key in `mapping_decisions`.** The backend connects a run to decisions through its sheet, extraction, header IDs and approved snapshot.

Example:

```text
File F1
  Sheet S1: Provider_Demographics
    Extraction H1
      column A = header HA1
      column B = header HB1
    Confirmation C1 confirms H1
    Mapping M1 contains draft choices for HA1/HB1
    Approve M1 → decisions DA1/DB1 + fixed M1 snapshot + reviewed memory
```

`F1`, `S1`, `HA1` and similar short labels explain relationships. Actual source/run IDs are UUIDs.

## The four tiers, in order

```mermaid
flowchart TD
  T0["Tier 0<br/>same ordered header layout and position"] -->|No answer| T1["Tier 1<br/>same roster context and cleaned header"]
  T1 -->|No answer| T2["Tier 2<br/>similar header layout and same cleaned header"]
  T2 -->|No answer| T3["Tier 3<br/>reviewed header dictionary in a matching scope"]
  T3 -->|No answer| AI["Semantic candidates and model/manual review"]
  T0 -->|Agreement| Match["Draft proposal; still needs this sheet's approval"]
  T1 -->|Agreement| Match
  T2 -->|Agreement| Match
  T3 -->|Agreement| Match
  T0 -->|Conflict| Human["Stop for human investigation"]
  T1 -->|Conflict| Human
  T2 -->|Conflict| Human
  T3 -->|Conflict| Human
```

All selected trusted answers must agree on decision kind, canonical and output target. Three votes for one answer and one vote for another still mean conflict. AI does not pick a winner among conflicting approved answers.

## The three storage moments

```mermaid
flowchart LR
  Local["Change dropdown<br/>browser-only edit"] --> Draft["Save Draft<br/>sheet_mapping_runs.rows_json"]
  Draft --> Approve["Approve File Mapping<br/>review every header"]
  Approve --> Decisions["mapping_decisions<br/>reviewed per-header outcomes"]
  Approve --> Snapshot["approved_snapshot_json<br/>fixed whole-sheet result"]
  Decisions --> Memory["approved_mapping_memory<br/>reusable reviewed facts"]
```

| Moment | Draft survives refresh? | Approved mapping? | New approved mapping memory? |
|---|---|---|---|
| Changed dropdown, no save | No guarantee. | No. | No. |
| Saved run draft | Yes. | No. | No. |
| Approved whole sheet | Yes, as a fixed snapshot. | Yes. | Yes, where eligible under current rules. |

Automatic model results are also saved in the run for continuity. That does not make them approved `mapping_decisions`. A database with draft run results and no new decision rows can therefore be correct.

## The independent version numbers

| Version | Changes when | Example |
|---|---|---|
| Header extraction `H` | You re-extract a sheet. | H1 → H2. |
| Sheet mapping `M` | You create a new mapping revision through Edit/Re-run/Retry AI. | H1/M1 → H1/M2. |
| Run `edit_version` | The saved run changes, including progress or edits. | Reject an older browser's save to avoid overwriting newer work. |
| Per-header decision revision | A reviewed decision meaningfully changes. | Decision revision 1 → 2 after a later approval changes it. |
| Catalogue version | Field configuration changes. | C17 → C18 after an alias edit. |
| Policy/index versions | Rules or search configuration are versioned. | Preserve which evidence supported an answer. |

**Save Draft does not mean M2.** It edits the same draft M1. **Edit Mapping** on an approved M1 creates an editable M2. **Re-run Mapping** creates a new run and can invoke providers again. **Retry AI** creates a new revision but resets only the selected unresolved/no-mapping columns; other saved choices are copied unchanged.

## Mapping approval and Tier 3 approval are different

| Approval | Your statement | Main result |
|---|---|---|
| Approve File Mapping | “I reviewed all these column choices for this sheet.” | Reviewed decisions, whole-sheet snapshot and eligible memory. |
| Approve a staged entry in Tier 3 Review | “This discovered meaning is suitable for future files in its scope.” | Active Tier 3 registry knowledge. |

A model can create a pending staging entry before sheet approval. It cannot directly insert trusted registry knowledge. Approving the sheet does not automatically promote all staging entries to Tier 3.

## Product limits to plan around

| Limit | Practical meaning |
|---|---|
| Mapping report, no full roster transformation | A downstream transformation/output pipeline is still separate work. |
| Bounded preview/type sampling | Check suspicious data; five samples cannot prove all rows are consistent. |
| Catalogue and Top-K boundary | A model cannot pick a correct field missing from its supplied shortlist; a person can choose an active field from the full dropdown. |
| Local model availability/resources | Missing models, timeouts and context limits require local troubleshooting or manual choices. |
| Manual Tier 3 staging form | It currently omits output-schema selection; a NULL-schema entry does not match V1. Do not assume the form guarantees V1 reuse. AI-staged V1 entries carry schema context. |
| Frozen V1 pairs | Structural field/output changes need a new output version; there is no full new-schema wizard. |
| Local operator application | Reviewer text is not a completed authenticated user/role system. There is no complete cloud/tenant/security administration product. |
| Limited operational charts | Workspace shows stage/run metrics; it is not a full billing, accuracy or all-time business analytics dashboard. |
| Retained history | Cleanup is deliberate maintenance, not normal saving behavior. |

[Next: complete worked example](07-worked-example.md) · [See every screen](02-ui-working.md)

## Slow models and saved call evidence

The worker gives each waiting file one completed provider batch per turn. Qwen has a total time limit (normally 180 seconds, shared with any invalid-answer repair). A timeout becomes Needs review and other files continue. The app closes the HTTP connection instead of leaving a background inference thread behind.

Actual batch requests and visible responses go into `model_call_captures`, linked to a mapping run. Mapping editor buttons open those saved records and offer text/Markdown downloads. They do not make another model call. Older runs have no reconstructed captures; memory hits need no new call.

# Agent-Mapper documentation

Updated 25 October 2026 for header scoring (including long descriptions), scalar/vector fields, the current sheet workflow, sample-aware prompts, searchable dropdowns, selective AI retry, routing evidence, approval diagnostics, Qwen deadlines and saved model-call popups.

Start with **[AGENT-MAPPER-EXPLAINED.md](../AGENT-MAPPER-EXPLAINED.md)** if you want one complete document. It includes the architecture, current pages, header detection, memory tiers, vectors/cosine, JEV/Qwen requests and responses, all **24 database tables**, UI/table connections and a SQL walkthrough.

**Visual backend walkthrough:** [Open the offline HTML guide](../ui/backend-tables-walkthrough.html). Follow one example file through all 24 tables, compare before/after records, explore SQL/JSON relationships, and print the complete reference.

**Data model:** [Read the model and diagrams](../DATA-MODEL.md), or [open the interactive table map](../ui/data-model.html). It covers all 24 tables, all 40 SQL foreign keys, the fields used to join them, and the separate links inside JSON. Click a table in the interactive map to highlight its parents and children.

**Header detection, step by step:** [Open the HTML explanation](../ui/header-detection-explained.html). It explains all nine scoring checks, the regex and dictionary rules, the complete 0.9500 example, and ten selectable scenarios verified against the Python code.

Use the smaller guides when you want one topic at a time.

New: [Scalar and vector fields](08-scalar-vector-fields.md) explains the V2 wildcard targets, named Specialty positions, unlimited configured slot counts, and duplicate checks.

**New candidate search:** [BM25 + header-only cosine + RRF](09-hybrid-candidate-search.md). Explains window 10 versus final Top-5, clearer definitions, scores and SQL/UI flow.

## Suggested reading order

| Order | Guide | What you will understand |
|---:|---|---|
| 1 | [Overall architecture](01-overall-architecture.md) | What the product delivers and how the browser, backend, storage, SQL and models fit together. |
| 2 | [Complete worked example](07-worked-example.md) | The actual clicks and records from upload through whole-sheet approval and export. |
| 3 | [UI working](02-ui-working.md) | Every current page, its controls and which actions save immediately. |
| 4 | [Tables, UI connections and memory](06-terms-database-memory.md) | All 24 tables, file/sheet/header hierarchy, page connections, actual foreign keys and tiers 0–3. |
| 4a | [Data model](../DATA-MODEL.md) | Table-by-table keys, relationship diagrams, the complete join map, and a provider-language example. |
| 5 | [AI usage](05-ai-usage.md) | Vectors from zero, cosine math/storage, real batch prompt shapes and safe fallback. |
| 6 | [Backend working](03-backend-working.md) | Requests, draft JSON, checkpoints, validation, version checks and approval transactions. |
| 7 | [Testing framework](04-testing-framework.md) | Test layers, what fakes prove, and guarded commands using the separate test database. |

If your immediate question is **“Which UI button changes which table?”**, start with the main guide's [page/API/table map](../AGENT-MAPPER-EXPLAINED.md#23-page--api--table-map) and [table hierarchy](../AGENT-MAPPER-EXPLAINED.md#24-the-main-file-to-decision-hierarchy).

## The current workflow in one picture

```mermaid
flowchart TD
  Header["Header Detection History<br/>choose output and upload"] --> Confirm["Review row → Extract Headers → Save Header"]
  Confirm --> Overview["Mapping Workspace<br/>watch stages / Start Mapping"]
  Overview --> Job["Mapping History/editor<br/>memory → candidates → batched JEV → selective batched Qwen"]
  Job --> Draft["Review choices → Save Draft"]
  Draft --> Approval["Approve File Mapping<br/>all confirmed headers together"]
  Approval --> Export["Fixed approved mapping report<br/>and reviewed memory"]
```

An identical upload can reuse its valid confirmed headers. It does not inherit mapping approval.

## Names used throughout

```text
Rendering NPI = original source label
rendering npi = cleaned spelling
PROVIDER_NPI = internal business meaning, called a canonical
NPI = exact configured output field, shown under LOB Target
MEDICAID = source business context
V1 = the selected versioned output definition
```

## Three distinctions that prevent confusion

| Things to separate | Example |
|---|---|
| Header confirmation and mapping approval | Save Header confirms the incoming labels; Approve File Mapping accepts their business meanings. |
| Browser edits, saved drafts and reviewed decisions | Dropdown change → browser; Save Draft → run JSON; sheet approval → decisions/snapshot/memory. |
| A mapping report and a transformed roster | The app exports column connections; it does not yet transform every provider data row into a new output roster. |

JEV normally receives up to **4 independent header questions** per request. Only unresolved eligible columns then reach Qwen in batches of up to **3**. Stars mark advice, never approval.

All example people, IDs and model answers are fictional. Numeric scores explain behavior unless explicitly described as a checked calculation or dated implementation test result.

The [HTML screen reference](../ui/agent-mapper-amendment-ui-wireframes.html) is an offline illustration of the current page separation and table flow. Its buttons switch examples; they do not connect to your application/database.

These documentation pages are offline references. Opening them does not modify business data or call models.

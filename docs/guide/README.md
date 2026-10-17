# Agent-Mapper — detailed guide with examples

These guides explain **the current application**, from the first file upload to saved mappings, reusable knowledge and export.

They use one main example throughout:

```text
An incoming Excel column is called:  NPI 1
Its internal meaning is:            PROVIDER_NPI
Its configured output column is:    NPI
The source business is:             MEDICAID
```

The guides explain both the normal result and the cases where the app refuses, skips or asks for review. Example IDs and people are fictional. Example model scores illustrate decisions; they are not measured accuracy claims.

## Choose where to start

| Your question | Read |
|---|---|
| What are we building, and how do all the parts connect? | [1. Overall architecture](01-overall-architecture.md) |
| What does every screen/control do? What changes when I click? | [2. UI working](02-ui-working.md) |
| What happens behind a button? Which Python functions and APIs are used? | [3. Backend working](03-backend-working.md) |
| How do tests work? What does a passing test actually prove? | [4. Testing framework](04-testing-framework.md) |
| When do embeddings, JEV and Qwen run? What do they receive? | [5. AI usage](05-ai-usage.md) |
| What are the database tables and four memory tiers for? | [6. Terms, database and memory](06-terms-database-memory.md) |
| Can I follow a complete example, including mistakes and corrections? | [7. Complete worked example](07-worked-example.md) |

**For a first read:** Architecture → Worked example → UI → Memory → AI. Read Backend and Testing when you want the implementation detail.

## Three distinctions used in every guide

### 1. A suggestion is not a saved decision

```text
Suggested answer → you apply/select it → local draft → review → Save
```

### 2. Source business, internal meaning and output name are different

```text
MEDICAID        = source business context
PROVIDER_NPI    = internal canonical meaning
NPI             = final configured output column name
```

### 3. Mapping export is not a transformed roster

```text
Available:
"NPI 1" → PROVIDER_NPI → NPI → export a record of that mapping

Not connected as a complete normal-app workflow:
read every provider row → transform all values → write a new business roster
```

## How to read the examples

- **You do:** the action in the browser.
- **The app does:** the UI/backend behavior.
- **Saved data:** what is actually written, if anything.
- **Failure example:** what happens when something is invalid or unavailable.

Links to Python/React files are included after the explanations. You do not need to read source code to follow the guide.

These files replace the earlier short summaries. This documentation rewrite does not change application code, configuration or database data.

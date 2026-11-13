# Embeddings and hybrid search — from simple ideas to our app

**Agent-Mapper · checked against the current repository on 26 October 2026**

We need to turn a source label such as **“National Provider Identifier for the clinician…”** into a shortlist containing **PROVIDER_NPI**. This guide explains how we do that, before JEV or Qwen makes a suggestion.

**Read in this order:** [The concepts](#1-the-four-ideas-in-one-picture) → [Build and store vectors](#6-in-our-app-how-we-create-the-stored-embeddings) → [Search an uploaded file](#9-in-our-app-how-a-new-header-is-searched) → [Actual saved examples](#11-a-real-npi-example-replayed-from-our-saved-vectors).

**Example labels:** “Teaching example” uses deliberately small numbers. “Saved-vector replay” runs today's ranking code on previously generated local embeddings. Neither means we called a model again or changed the database for this document.

## 1. The four ideas in one picture

```mermaid
flowchart LR
    H["Source label<br/>National Provider Identifier"] --> E["Embedding model<br/>text into a list of numbers"]
    E --> C["Cosine<br/>compare meaning directions"]
    H --> B["BM25<br/>find useful matching words"]
    C --> R["RRF<br/>combine the two rank lists"]
    B --> R
    R --> K["Final Top 5<br/>possible standardized columns"]
```

| Idea | Simple question it answers |
|---|---|
| Embedding | “How can we represent this text as numbers that help compare meanings?” |
| Cosine similarity | “Which stored field points in a similar meaning direction?” |
| BM25 | “Which field descriptions contain useful matching words?” |
| **RRF — Reciprocal Rank Fusion** | “Which fields rank well across both searches?” |

The search returns **candidates**, not approved answers. JEV/Qwen and human review come later.

## 2. Embeddings: turn meaning into numbers

Think of an embedding as a location in a meaning map. Similar wording or related meanings can land nearby, even when the words differ.

```mermaid
flowchart LR
    A["Family surname of the practitioner"] --> M["Same pretrained<br/>embedding model"]
    B["Provider last name"] --> M
    C["Practice telephone number"] --> M
    M --> V1["Vector A<br/>near the last-name meaning"]
    M --> V2["Vector B<br/>near the last-name meaning"]
    M --> V3["Vector C<br/>a different meaning direction"]
```

An embedding is an **ordered list of numbers**, not a written answer:

```text
Text:   "Provider last name"
                 ↓ model
Vector: [0.021, -0.047, 0.009, ... another 1,021 numbers ...]
```

Those numbers are a teaching illustration. Our real vectors contain **1,024 numbers**. Position 1 is not an “NPI slot,” position 2 is not a “name slot,” and we do not assign business meanings to individual positions. The model has already learned how to represent text; rebuilding our index does not train that model.

### Why normalize the numbers?

We rescale each vector to length 1, so a dot product compares directions.

```text
Teaching vector: [3, 4]
Length:          √(3² + 4²) = 5
Normalized:     [3/5, 4/5] = [0.6, 0.8]

Direction stays the same. Length becomes 1.
```

Our code rejects zero-length vectors, wrong dimensions, NaN and infinity.

### Two different meanings of “vector” in our application

| Term | What it means |
|---|---|
| **Embedding vector** | 1,024 numbers used to search for a field. Scalar and repeating business fields both get embeddings. |
| **Vector business field** | A repeating output concept, such as Language 1, Language 2, Language 42. It is governed by the scalar/vector catalogue settings. |

`PROVIDER_LANGUAGE` has one embedding per index version. We do not create 42 embeddings because a file contains Language 42. The numbered output target is resolved after choosing the field.

## 3. Cosine: compare the directions

Cosine compares a source-header vector with each stored field vector.

```text
Teaching example: two dimensions, already normalized

Source query       q = [1.0, 0.0]
NPI candidate      a = [0.8, 0.6] → cosine = 0.8
Medicaid candidate b = [0.6, 0.8] → cosine = 0.6
Unrelated field    c = [0.0, 1.0] → cosine = 0.0

For unit-length vectors:
cosine(q, a) = q₁×a₁ + q₂×a₂
             = 1.0×0.8 + 0.0×0.6
             = 0.8
```

```mermaid
flowchart LR
    Q["One source-header vector"] --> A["Compare with NPI vector<br/>0.8"]
    Q --> B["Compare with Medicaid ID vector<br/>0.6"]
    Q --> C["Compare with unrelated vector<br/>0.0"]
    A --> S["Sort by cosine<br/>NPI → Medicaid ID → unrelated"]
    B --> S
    C --> S
```

Higher means closer in this vector space. A cosine of **0.8 does not mean 80% mapping accuracy**. The mathematical range is −1 to 1; related healthcare fields can all have positive scores.

**Where cosine helps:** “family surname” and “last name” can be close even without an exact phrase match.

**Where it can fail:** NPI and Medicaid provider ID are both provider identifiers. A model may put their vectors too close or prefer the wrong one. This is why we also use word evidence.

## 4. BM25: search for useful words

BM25 searches the text describing each possible field. It does not call a model and does not compare embedding numbers.

```mermaid
flowchart TD
    Q["Query: National Provider Identifier"] --> T["Split into words<br/>national, provider, identifier"]
    T --> A["NPI document<br/>National Provider Identifier...<br/>strong matching words"]
    T --> B["Medicaid ID document<br/>State Medicaid enrollment identifier...<br/>some shared words"]
    T --> C["Last-name document<br/>Family name, surname...<br/>little matching evidence"]
    A --> S["Score matches, adjust for common words<br/>and document length, then rank"]
    B --> S
    C --> S
```

BM25 balances three things:

```text
Useful matching words       → more evidence
A word in almost every field → less useful than a rare matching word
Very long/repetitive text    → adjusted, so length and repetition do not win automatically
```

Repeating a word in a document can help, but the gain gets smaller each time. BM25 does not simply count all matches equally.

### A tiny numerical example using our actual function

Teaching catalogue with only two documents:

```text
Document A: "NPI"          → 1 word
Document B: "Medicaid ID"  → 2 words
Query:      "NPI"

Average document length = 1.5 words
NPI appears in 1 of 2 documents

Our BM25 result: A = 0.802591; B has no positive word match
```

This score is not a probability and cannot be compared directly with cosine 0.8.

BM25 depends on the eligible catalogue. Adding fields can change word frequencies and average document length, so the same header can receive different BM25 scores in a later catalogue version.

<details>
<summary><strong>Open: the exact BM25 formula we use, with the tiny example</strong></summary>

```text
For each distinct query word t:

IDF(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))

contribution(t, document) =
    IDF(t) × tf × (k1 + 1)
    ───────────────────────────────────────────────
    tf + k1 × (1 - b + b × document_length / average_length)

BM25 = sum of the query words' contributions

N  = number of eligible field documents
df = documents containing the word
tf = occurrences of the word in this document
k1 = 1.2  (how quickly repetition stops adding much value)
b  = 0.75 (document-length adjustment)

For the tiny NPI document:
IDF = ln(1 + (2 - 1 + 0.5)/(1 + 0.5)) = ln(2)
Score = ln(2) × 2.2 / (1 + 1.2 × (0.25 + 0.75/1.5))
      = 0.802591
```

</details>

### How our word matching behaves

```text
Provider_NPI → provider, npi
ZipCode      → zip, code
NPI          → npi
NPI2         → npi2      (not the token npi)
```

The code normalizes Unicode, ignores case, splits underscores and lower-to-upper camelCase, and extracts word/number tokens. A regular expression splits the text; **the scoring is BM25**, not regex matching rules.

Current limits:

```text
No automatic spelling correction: "Identifer" is not "Identifier"
No stemming: different word endings are not automatically merged
No automatic acronym expansion: catalogue aliases/abbreviations supply that knowledge
No understanding of negation: "not an NPI" still contains the word npi
Repeated query words are counted once
```

## 5. RRF: combine rankings, not incompatible scores

Suppose cosine prefers Medicaid ID, but word search prefers NPI.

```mermaid
flowchart LR
    C["Cosine list<br/>1 Medicaid ID<br/>2 First Name<br/>3 NPI"] --> R["RRF uses rank positions<br/>with equal weight for each list"]
    B["BM25 list<br/>1 NPI<br/>...<br/>6 Medicaid ID"] --> R
    R --> F["Combined order<br/>1 NPI<br/>2 Medicaid ID"]
```

Teaching example, calculated with the production RRF function:

| Field | Cosine rank | BM25 rank | Calculation | RRF score |
|---|---:|---:|---|---:|
| NPI | 3 | 1 | `1/63 + 1/61` | 0.032266 |
| Medicaid ID | 1 | 6 | `1/61 + 1/66` | 0.031545 |
| First Name | 2 | No match | `1/62` | 0.016129 |

**NPI wins the combined ranking**, even though its cosine rank was only 3.

```text
RRF(candidate) = 1 / (60 + cosine rank)
               + 1 / (60 + BM25 rank)

Only ranks 1–10 contribute from each search.
Outside a search's Top 10, or absent → zero contribution from that search.
Equal combined scores → canonical ID breaks the tie consistently.
```

The **60** is a fixed smoothing constant: it keeps rank 1 from overpowering nearby ranks. It is not a window size, a percentage or a threshold. We do not add raw BM25 and cosine scores because their scales differ.

### Window 10 versus final Top-K 5

```mermaid
flowchart LR
    C["Cosine: up to 10 fields"] --> U["Union by canonical ID<br/>up to 20 unique fields"]
    B["BM25: up to 10 fields"] --> U
    U --> R["Calculate RRF and sort"]
    R --> K["Keep final Top 5"]
    K --> M["Only this shortlist<br/>goes to JEV / Qwen"]
```

```text
10 cosine + 10 BM25, with 7 fields in both = 13 unique candidates
10 cosine + 10 BM25, with no overlap       = 20 unique candidates
10 cosine +  0 BM25 word matches          = 10 candidates

Then keep up to 5.
```

A field at cosine rank 11 can enter through BM25 rank 1. Its cosine score is still shown, but adds **zero** to RRF because that rank is outside the cosine window. Entering the pool does not guarantee surviving the final Top 5.

Window 15 would let up to 15 from each branch enter fusion. The final K could still be 5. **Our deployed code uses window 10**; 15 was an experiment, not the current production setting.

## 6. In our app: how we create the stored embeddings

There are two separate jobs: **build the reference index** and **search a new source header**.

```mermaid
flowchart TD
    C["Canonical Columns<br/>names, meanings, types"] --> D["Build one text document<br/>per active canonical field"]
    A["canonical_aliases<br/>active aliases and abbreviations"] --> D
    D --> E["Local Ollama via LangChain<br/>qwen3-embedding:0.6b"]
    E --> N["1,024 numbers per document<br/>validate and normalize"]
    N --> B["Serialize as float32 binary"]
    B --> S["SQL Server<br/>canonical_embeddings"]
    V["semantic_index_versions<br/>catalogue/model/template identity"] --> S
```

The build reads **all active canonical fields**, across the active catalogues. Search later limits the candidates to the selected output schema. V1 has 33 fields and the amended V2 has 43 fields; a build including both has 76 vectors. See [V2 field changes](V2-CATALOGUE-AMENDMENTS.md) for the added billing, directory and age fields.

### The exact canonical-document template

```text
Canonical column: {canonical_name}
Domain: {domain}
Description: {description}
Business definition: {business_definition}
Data type: {data_type}
Aliases: {sorted, deduplicated aliases}
Abbreviations: {sorted, deduplicated abbreviations}
```

Example generated by `build_canonical_document()` using the current shipped NPI meaning and saved catalogue aliases:

```text
Canonical column: PROVIDER_NPI
Domain: Provider Identifier
Description: National Provider Identifier (NPI), the nationwide identifier for an individual or organization healthcare provider. Distinct from a state Medicaid enrollment identifier or taxpayer ID.
Business definition: National Provider Identifier (NPI), the nationwide identifier for an individual or organization healthcare provider. Distinct from a state Medicaid enrollment identifier or taxpayer ID.
Data type: string
Aliases: Individual NPI, NPI, NPI 1, NPI Type 1, NPI1, National Provider Identifier, Provider NPI, Rendering NPI, Type 1 NPI
Abbreviations:
```

The document does **not** include uploaded sample values, negative keywords, example values or approved source-to-target label pairs. Neither does it choose an LOB output target. The `canonical_id` links the result to its field in SQL; it is not an extra line in this text template.

The meanings are maintained catalogue data. Our approved meanings JSON is applied by migration 016; the embedding model turns that text into numbers. It does not write or automatically correct the business definitions.

### What comes back from the embedding model?

This is the beginning of the **saved NPI document vector**, rounded for reading:

```json
{
  "first_8_of_1024_values": [
    -0.0084008,
    -0.0572851,
    -0.0055381,
    -0.0852248,
    0.0174409,
    -0.0312569,
    -0.0329842,
    0.0776472
  ]
}
```

The full vector has 1,024 values. This preview comes from the saved local embedding cache, not a new model call.

### Build settings currently used

| Item | Current value |
|---|---|
| Local embedding model | `qwen3-embedding:0.6b` |
| Configured revision identity | `ac6da0dfba84` |
| Dimensions | `1024` |
| Document template version | `v1` |
| Query/search identity | `v3-header-rrf10` |
| Canonical build batch size | Up to `16` documents per embedding invocation |
| Embedding context setting | `num_ctx=8192` |
| Embedding HTTP timeout | `120` seconds in current configuration |

LangChain calls local loopback Ollama. The actual request names the model tag; the configured revision is also stored and checked as index identity. This revision field is not an automatic model download or an independent digest attestation on every query.

## 7. How the vectors are stored in SQL Server

```mermaid
erDiagram
    catalogue_versions ||--o{ semantic_index_versions : versions
    semantic_index_versions ||--o{ canonical_embeddings : contains
    canonical_columns ||--o{ canonical_embeddings : represented_by
    canonical_columns ||--o{ canonical_aliases : has
```

All table names below are in the `agent_mapper` schema.

### Table A — `semantic_index_versions`: the build's identity card

| Stored field | What it tells us |
|---|---|
| `semantic_index_version_id` | Which build these vectors belong to |
| `catalogue_version_id` | Which catalogue snapshot the build represents |
| `embedding_model_name`, `embedding_model_revision` | Which model/configured revision identity the build uses |
| `embedding_dimension` | How many numbers each vector must contain |
| `document_template_version`, `query_instruction_version` | Which text/query rules the build uses |
| `status`, `status_detail` | Building, ready, stale or failed; short operational message |
| `canonical_count` | How many field vectors were successfully published |
| `index_hash` | Fingerprint of the full build inputs, used to reuse an identical ready build |
| `created_at`, `completed_at` | Build timestamps |

### Table B — `canonical_embeddings`: one stored vector for one field in one build

| Stored field | What it tells us |
|---|---|
| `canonical_embedding_id` | Unique row ID, derived from index ID + canonical ID |
| `semantic_index_version_id` | Parent build |
| `canonical_id` | Parent standardized field |
| `content_hash` | SHA-256 fingerprint of the exact canonical document |
| `embedding_vector` | Binary vector: `varbinary(max)` |
| `embedding_dimension` | `1024` with current settings |
| `embedding_dtype` | `float32` |
| `created_at` | Row creation time |

```text
1,024 numbers × 4 bytes each = 4,096 bytes per vector (4 KiB)
76 vectors × 4,096 bytes    = 311,296 bytes of vector payload (304 KiB)

Metadata, row/index overhead and older builds use additional space.
```

The binary uses little-endian float32 values. It is **not a JSON array stored in SQL**, and it is not a hash. The separate `content_hash` helps recognize the text used to make it.

On load, Python reads the bytes back into numbers and normalizes again. The SQL constraint also checks `DATALENGTH(embedding_vector) = embedding_dimension × 4`.

```text
Unique database rule:
    one canonical_id + one semantic_index_version_id = one embedding row

The same canonical may have another vector row in a later index version.
```

<details>
<summary><strong>Open: read-only query to inspect the stored records</strong></summary>

This is an inspection example; it was not executed to write this guide.

```sql
SELECT TOP (10)
    c.canonical_name,
    e.canonical_id,
    e.semantic_index_version_id,
    i.catalogue_version_id,
    i.embedding_model_name,
    i.status,
    e.embedding_dimension,
    e.embedding_dtype,
    DATALENGTH(e.embedding_vector) AS vector_bytes,
    e.content_hash
FROM agent_mapper.canonical_embeddings AS e
JOIN agent_mapper.canonical_columns AS c
    ON c.canonical_id = e.canonical_id
JOIN agent_mapper.semantic_index_versions AS i
    ON i.semantic_index_version_id = e.semantic_index_version_id
ORDER BY i.created_at DESC, c.canonical_name;
```

With the current 1,024-dimensional configuration, `vector_bytes` should be `4096`. Historical builds can have a different recorded identity; not every row is necessarily the active build.

</details>

## 8. When we build, reuse or replace the index

```mermaid
flowchart TD
    R["Settings → Rebuild Index"] --> S["Read current catalogue<br/>build documents and full input hash"]
    S --> E{"Identical ready build exists?"}
    E -->|Yes| U["Reuse it<br/>no new embeddings"]
    E -->|No| B["INSERT index version<br/>status = building"]
    B --> M["Commit, then generate local embeddings<br/>in batches of up to 16"]
    M --> C{"Build succeeded and<br/>catalogue still unchanged?"}
    C -->|Yes| P["INSERT vectors<br/>mark version ready and commit"]
    C -->|Model or persistence failure| F["Mark failed<br/>do not expose a partial ready build"]
    C -->|Catalogue changed during build| T["Mark stale<br/>do not publish those vectors as current"]
```

The input hash includes catalogue version, model/revision, dimensions, document/query versions and each canonical document's hash. A changed catalogue requires a compatible build even if only part of its text changed. This is a **complete versioned rebuild**, not an incremental “update just one vector” mechanism.

A SQL trigger marks older ready/building versions stale when a new catalogue version is inserted. Older records remain for traceability; ordinary retrieval does not delete them.

The rebuild holds a **session lock** to prevent simultaneous builds. It commits before model work, so it does not hold the catalogue's transaction lock throughout inference. It checks the catalogue again before publishing.

**An upload does not rebuild the canonical index. App startup does not rebuild it automatically.** Use Settings → **Rebuild Index** when needed. Search requires a ready index compatible with the current catalogue and configured identity.

## 9. In our app: how a new header is searched

```mermaid
flowchart TD
    A["You confirm the header row"] --> B["Try approved mapping memory<br/>Tiers 0, 1, 2, 3"]
    B -->|Clear match| D["Reuse approved mapping<br/>skip candidate-model search for that header"]
    B -->|Conflict or unsafe blank/duplicate| X["Manual review"]
    B -->|True miss through Tier 3| C["Load a compatible ready index"]
    C --> S["Scope fields and vectors to<br/>this file's output schema"]
    S --> E["Embed source HEADER ONLY<br/>temporary query vector"]
    S --> W["Build temporary BM25 word index<br/>from the same eligible fields"]
    E --> V["Cosine against stored vectors<br/>all eligible fields, in Python"]
    W --> L["BM25 using source header words"]
    V --> R["RRF: Top 10 from each branch"]
    L --> R
    R --> K["Final Top 5 + candidate meanings"]
    K --> J["JEV → selective Qwen → draft → human approval"]
```

For V2, both search branches use the same 43 eligible field concepts in the amended catalogue. V1 and V2 IDs stay separate. Scoping uses `canonical_lob_applicability` and active targets belonging to the selected `output_schema_id`.

The model used here is **qwen3-embedding:0.6b**, not the **qwen3:8b** decision model. Both are local, but have different jobs.

### Exactly what is embedded for the source

```text
Instruct: Retrieve the canonical healthcare roster column that best represents the source column and its context.
Query: National Provider Identifier for the clinician furnishing covered care in this delivery
```

After `Query:` we use the **raw header**, or the normalized header if raw is empty. There is no added filename, sample value, neighbor label, data type or Medicaid context in this query. The fixed instruction still contains the words “and its context”; the builder does not append those context fields.

Its saved query vector starts like this:

```json
{
  "first_8_of_1024_values": [
    -0.0022289,
    -0.0409261,
    -0.0042475,
    -0.049893,
    0.00062,
    0.0068975,
    -0.0147258,
    0.0340813
  ]
}
```

BM25 uses the header itself, without the `Instruct:` wrapper. Both searches compare against richer catalogue descriptions, not against just the standardized names.

JEV/Qwen receive their separate masked samples/context later. See [Prompts and responses](PROMPTS-AND-RESPONSES.md).

### Where each temporary calculation lives

```text
SQL Server → read binary canonical vectors + field metadata
                              ↓
Python RAM:
    decode stored vectors
    build the scoped BM25 word counts and document statistics
    get temporary source-header vectors from local Ollama
    calculate cosine scores
    calculate BM25 scores
    fuse ranks with RRF
                              ↓
Return candidate IDs + ranks + evidence
```

There is **no BM25 table, RRF table or persisted source-query-vector table** in the current design. No separate vector database, SQL vector-distance operator, HNSW or approximate nearest-neighbor service is used.

The cosine implementation scans **all eligible vectors** with a NumPy matrix dot product, using float64 accumulation over stored float32 values. It ranks them deterministically. RRF then uses only the first 10 from that list. For today's small catalogue, this is an exact scan rather than an approximate search.

One retrieval preparation builds the word index once and uses it for the eligible headers in that call. Another preparation can rebuild it and re-embed unfinished headers; the app does not promise a durable query-vector cache across refreshes or worker turns.

## 10. What BM25 actually searches in our catalogue

```mermaid
flowchart LR
    C["canonical_columns<br/>name, domain, description,<br/>business definition, data type"] --> L["Word document<br/>field values without template labels"]
    A["canonical_aliases<br/>active aliases + abbreviations"] --> L
    L --> T["Tokenize and count words"]
    T --> B["Scoped BM25 statistics<br/>temporary Python data"]
```

BM25 uses the **same business metadata fields** as canonical embedding documents. The difference is that BM25's text leaves off template labels such as “Canonical column:”. It tokenizes text instead of asking a model for a vector.

The newer definitions make the key difference explicit:

```text
PROVIDER_NPI
National Provider Identifier (NPI), the nationwide identifier for an individual or organization healthcare provider. Distinct from a state Medicaid enrollment identifier or taxpayer ID.

PROVIDER_MEDICAID_ID
State Medicaid provider enrollment identifier, such as the MMIS provider number issued by a state Medicaid program. Distinct from the nationwide NPI and taxpayer ID.
```

These descriptions help both search branches. An alias such as **National Provider Identifier** gives BM25 the full phrase even when the canonical name is `PROVIDER_NPI`. Better definitions help embeddings represent the intended business meaning. They reduce confusion; they do not guarantee a correct rank every time.

Negative keywords are **not embedded or BM25-indexed** in this version. They can be supplied as separate Qwen candidate metadata; BM25 does not subtract points because a word is listed as “negative.”

## 11. A real NPI example, replayed from our saved vectors

**Source:** the saved 25 October 2026 local embedding experiment, replayed with the production `hybrid_top_k()` function and the current shipped meanings. No model call or database access was made for this replay.

```text
National Provider Identifier for the clinician furnishing covered care in this delivery
```

| Final rank | Standardized field | Cosine rank | Cosine score | BM25 rank | BM25 score | RRF |
|---:|---|---:|---:|---:|---:|---:|
| 1 | `PROVIDER_NPI` | 1 | 0.665786 | 1 | 8.662182 | 0.032787 |
| 2 | `PROVIDER_TAX_ID` | 3 | 0.537577 | 3 | 3.560977 | 0.031746 |
| 3 | `PROVIDER_LOCATION_ID` | 5 | 0.492641 | 2 | 8.449615 | 0.031514 |
| 4 | `PROVIDER_MEDICAID_ID` | 2 | 0.569889 | 6 | 2.949402 | 0.031281 |
| 5 | `PROVIDER_MEDICAID_ENROLLMENT_STATUS` | 7 | 0.469741 | 7 | 2.878469 | 0.029851 |

The final ordering comes from **RRF**, not from re-sorting the cosine column. Branch ranks outside 1–10 can still be displayed, but do not contribute to fusion.

For the NPI candidate, using unrounded values:

```text
Cosine rank = 1 → 1 / (60 + 1) = 0.016393443
BM25 rank   = 1 → 1 / (60 + 1) = 0.016393443
RRF total   = 0.032786885
```

This Top-5 order also matches the saved live local retrieval check for the same header and 34-field V2 scope. It is a search result, not a claim that JEV or Qwen approved NPI.

### More saved-vector examples, including a failure

| Source label | Expected field | Its hybrid position | In final Top 5? |
|---|---|---:|---|
| `Medicaid program's own identification number for the enrolled provider` | `PROVIDER_MEDICAID_ID` | 1 | Yes |
| `Family surname shown on the professional's registration` | `PROVIDER_LAST_NAME` | 1 | Yes |
| `Nationl Provider Identifer` | `PROVIDER_NPI` | 7 | No |

The deliberate typo `Nationl Provider Identifer` still misses the final shortlist in this saved case. Hybrid search improves coverage but does not provide spelling correction or perfect semantic understanding. If the right field is missing, neither JEV nor Qwen is allowed to invent it outside the shortlist; manual selection or an explicit retrieval improvement is needed.

## 12. What is saved after retrieval, and what the UI means

```mermaid
flowchart LR
    R["Python hybrid result<br/>Top 5 + separate branch evidence"] --> S["sheet_mapping_runs.rows_json<br/>saved candidates and draft state"]
    S --> U["Mapping UI<br/>candidate cards"]
    S --> M["JEV / Qwen<br/>bounded candidate choice"]
    M --> P["Saved model recommendation<br/>and provenance"]
    P --> H["You review / correct / approve"]
    H --> D["mapping_decisions<br/>approved selection + provenance"]
    D --> A["approved_mapping_memory<br/>reviewed knowledge for later runs"]
```

Saved candidates can carry:

```json
{
  "canonical_id": "medicaid.v2.provider_npi",
  "rrf_score": 0.03278688524590164,
  "rank": 1,
  "similarity_score": 0.6657864524215635,
  "cosine_rank": 1,
  "bm25_rank": 1,
  "bm25_score": 8.662181536876739,
  "cosine_contributed": true,
  "bm25_contributed": true,
  "retrieval_method": "bm25-cosine-rrf-v1",
  "retrieval_window": 10,
  "rrf_constant": 60
}
```

That is a **saved-vector replay example** of the evidence fields; normal candidate objects also contain names, descriptions, aliases and other catalogue metadata.

```text
PROVIDER_NPI
Hybrid rank 1 · Cosine 0.666
BM25 #1 · Cosine #1 · RRF 0.0328
```

| UI item | Meaning |
|---|---|
| Hybrid rank | Order after combining with RRF |
| Cosine | The separate meaning-similarity score |
| BM25 rank / score | Word-search position / raw word score |
| RRF | Sum of the included rank contributions |
| JEV/QWEN star | Model recommendation, which may select a field below hybrid rank 1 |
| Selected check mark | Current selected field; it still needs the normal review/approval flow |

These are different signals. **None is an approved accuracy percentage.** The normal batch prompts receive the candidate rank and meanings, not the raw cosine/BM25/RRF score fields. The UI and saved evidence retain those scores for inspection.

Manual selection from the full catalogue is still possible. Human approval creates reusable knowledge; merely retrieving Top-K or rebuilding embeddings does not.

## 13. What can go wrong, and what it looks like

| Situation | Current application behavior |
|---|---|
| Catalogue changed | Old index becomes stale; rebuild a compatible version |
| Model/dimensions/template/query identity changed | Previous index is incompatible; it is not used as if current |
| Ollama/model unavailable or embedding request fails | Semantic candidates unavailable; manual review remains available |
| Vector bytes/dimensions invalid or vector IDs incomplete | Index rejected for retrieval; no silent partial vector catalogue |
| BM25 finds no words | It contributes no candidates; cosine can still supply a list |
| Cosine generation fails, despite possible word matches | Current retrieval clears the candidate result; it does not automatically switch to a standalone BM25-only mode |
| Relevant field is below rank 10 in both branches | It cannot enter the fusion pool |
| Relevant field enters the pool but ends below rank 5 | It is not sent to the decision models |
| Header is vague, such as “Provider reference” | Both methods can favor plausible but different identifiers; review may be needed |
| Descriptions are misleading or too similar | Both searches can agree on a wrong candidate; agreement is not proof |
| Viewing an older saved mapping | Its saved shortlist/evidence remains historical; opening it does not silently rewrite it using the latest search |

### Where to check readiness

```text
Settings → Local semantic retrieval

Embedding Model       qwen3-embedding:0.6b
Embedding Dimension   1024
Search                BM25 + header-only cosine → RRF
Window per search     10
Final Top-K           5
Status                Ready / Stale / Building / Failed / Model Unavailable
```

“Refresh semantic status” checks readiness; it is not “Rebuild Index.” The status endpoint also sends a small generic local embedding health probe, so it is not a SQL-only check. It does not call JEV.

## 14. Code and evidence behind this guide

| Topic | Repository source |
|---|---|
| Embedding model settings and versions | [config.py](../backend/app/semantic/config.py) |
| Local embedding boundary | [embeddings.py](../backend/app/semantic/embeddings.py) |
| Exact canonical text and hashes | [documents.py](../backend/app/semantic/documents.py) |
| Binary encoding, normalization, cosine | [similarity.py](../backend/app/semantic/similarity.py) |
| SQL columns, foreign keys, uniqueness and stale trigger | [008_semantic_retrieval.sql](../backend/migrations/008_semantic_retrieval.sql) |
| Build/reuse/publish/load logic | [index.py](../backend/app/semantic/index.py) |
| Header-only query | [query_context.py](../backend/app/semantic/query_context.py) |
| BM25, tokenization, RRF and contribution flags | [hybrid.py](../backend/app/semantic/hybrid.py) |
| Eligibility, schema scope and retrieval | [retrieval.py](../backend/app/semantic/retrieval.py), [scope_catalogue](../backend/app/output_schema/catalogue.py) |
| Active alias loading | [catalogue.py](../backend/app/db/catalogue.py) |
| Current shipped meanings | [canonical_meanings_v1.json](../backend/app/data/canonical_meanings_v1.json), [meanings.py](../backend/app/semantic/meanings.py) |
| Save search evidence with mapping results | [batch_workflow.py](../backend/app/services/batch_workflow.py), [mapping_decisions.py](../backend/app/db/mapping_decisions.py) |
| UI evidence and Settings | [SemanticCandidates.tsx](../ui/src/SemanticCandidates.tsx), [SemanticSettings.tsx](../ui/src/SemanticSettings.tsx) |
| Readiness health check and rebuild endpoint | [semantic.py](../backend/app/api/semantic.py) |
| Existing mathematical/behavior checks | [test_hybrid.py](../backend/tests/test_hybrid.py), [test_semantic.py](../backend/tests/test_semantic.py) |
| Saved experiment and later replay machinery | [round 2 report](analysis/hybrid-retrieval-round2-2026-10-25.html), [production replay](../backend/experiments/hybrid_retrieval/verify_production.py) |
| What happens after Top-K | [Prompts and responses](PROMPTS-AND-RESPONSES.md) |

**Document verification:** tiny cosine/BM25/RRF calculations, binary round-trip and saved-vector ranking examples were checked with the actual application functions. No SQL writes, index rebuild, new embedding inference or paid-provider calls were needed to create this guide. Snapshot/replay numbers describe the saved 25 October examples, not a fresh inspection of today's database rows.

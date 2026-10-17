# Phase 9 Specification
## Deterministic Guardrails, Confidence Calibration, Review Eligibility, and Governance Policy

### Status

Implemented and verified on 2026-10-17. All 76 acceptance criteria are demonstrated
in [the Phase 9 completion report](../docs/phase-9-completion.md).

This document is the implementation contract for Phase 9.

Codex must:

1. read `AGENTS.md` completely
2. read `specs/phase-9-spec.md` completely
3. inspect the existing repository and completed Phase 1-8 implementation
4. preserve completed behavior from earlier phases
5. implement only Phase 9
6. run all required backend/frontend/E2E tests
7. report PASS/FAIL against every Phase 9 acceptance criterion
8. stop before Phase 10

Do not begin Phase 10 while implementing this specification.

---

## 1. Objective

Phase 9 introduces the trust/governance layer that evaluates whether an already-proposed mapping is safe enough to approve, requires human review, or must be blocked.

Phase 9 does **not** choose the standardized column.

The responsibility split is:

```text
Phase 8
Raw Col
   ↓
Proposed Standardized Col
   ↓
Default LOB Target auto-populated
   ↓
Optional human LOB Target override
   ↓
Phase 9
Deterministic Guardrails
   ↓
Confidence Calibration
   ↓
Governance Policy
   ↓
Eligible / Needs Review / Blocked
   ↓
Human Approval
```

Core principle:

> Models propose. Deterministic rules validate. Calibrated policy determines review eligibility. Humans retain final approval in the prototype.

At the end of Phase 9, Agent-Mapper must:

1. run deterministic guardrails over every proposed mapping
2. never delegate deterministic validation back to an AI model
3. classify guardrail results as `pass`, `review`, or `block`
4. compute calibrated policy confidence where sufficient evaluation data exists
5. distinguish raw model confidence from calibrated policy confidence
6. produce one final governance outcome: `eligible`, `needs_review`, or `blocked`
7. allow bulk approval only for eligible rows
8. never silently auto-approve mappings in Phase 9
9. expose concise rule/policy evidence in UI and provenance
10. version the governance policy
11. audit every supported manual override
12. preserve the existing manual mapping path
13. remain independent of the specific Phase 8 decision provider/model
14. stop before Phase 10 operational hardening

---

## 2. Runtime Position

```text
Tier 0
  ↓
Tier 1
  ↓
Tier 2
  ↓
Tier 3
  ↓
Semantic Retrieval
  ↓
Phase 8 Decision Layer
  ↓
Proposed Standardized Col
  ↓
Default LOB Target
  ↓
Optional validated human LOB override
  ↓
Phase 9 Deterministic Guardrails
  ↓
Confidence Calibration
  ↓
Governance Policy
  ↓
Eligible / Needs Review / Blocked
  ↓
Human Approval / Correction
```

Phase 9 must not introduce another semantic retriever, judge model, reranker, SLM, hosted LLM, or reasoning model.

TRM remains absent from Agent-Mapper.

---

## 3. Phase Boundary

### Included

- deterministic mapping guardrails
- guardrail severity model
- datatype compatibility rules
- canonical state/version checks
- semantic provenance validation
- negative-keyword checks
- LOB-target validation
- duplicate-canonical checks
- memory-conflict protection
- source extraction freshness checks
- confidence calibration framework
- policy thresholds driven by evaluation data
- governance outcomes
- review/bulk-approval eligibility
- policy versioning
- policy provenance
- rule override audit
- UI status/reasoning updates
- Settings visibility for active policy
- backend/frontend/E2E tests
- offline policy evaluation

### Explicitly excluded

- another AI decision model
- model fine-tuning
- Phase 10 performance hardening
- silent auto-approval
- downstream roster transformation
- production cloud deployment
- multi-user authorization
- new vector database
- new retrieval/reranking stack

---

## 4. Functional Programming Requirement

Follow the project-wide functional-programming requirement.

Prefer functions such as:

```python
def evaluate_guardrails(...): ...
def evaluate_datatype_rule(...): ...
def evaluate_lob_rule(...): ...
def calibrate_confidence(...): ...
def decide_policy_outcome(...): ...
def build_policy_provenance(...): ...
def validate_override(...): ...
```

Do not introduce application classes such as `GuardrailEngine`, `PolicyManager`, `ConfidenceService`, `ReviewPolicy`, or repository/service hierarchies.

---

# PART A — INPUT CONTRACT

## 5. Phase 9 Input

Phase 9 consumes an already-proposed mapping.

Conceptual input:

```json
{
  "source_header_id": "SH100",
  "raw_header": "prov_eff_dt",
  "normalized_header": "prov eff dt",
  "proposed_canonical_id": "CANON_018",
  "final_lob_target_id": "LOB_PROVIDER",
  "decision_source": "jev",
  "raw_model_confidence": 0.93,
  "semantic_index_version_id": "IDX007",
  "semantic_rank": 1,
  "semantic_similarity": 0.87,
  "catalogue_version_id": "CAT019",
  "source_extraction_revision": 3,
  "provenance": {}
}
```

Input may originate from `manual`, `tier_0`, `tier_1`, `tier_2`, `tier_3`, `jev`, `slm`, or another approved future Phase 8 provider.

Phase 9 must not be coupled to one provider/model.

---

## 6. NO_VALID_MAPPING

For `NO_VALID_MAPPING`:

```text
canonical_id = NULL
lob_target_id = NULL
```

A model-generated no-mapping decision is never silently approved.

---

# PART B — DETERMINISTIC GUARDRAILS

## 7. Guardrail Severity

Every rule returns:

```text
pass
review
block
```

A result must include:

```text
rule_id
rule_version
result
reason_code
reason_summary
metadata
```

Do not expose chain-of-thought.

---

## 8. Guardrail Precedence

```text
any BLOCK  → BLOCK
else any REVIEW → REVIEW
else → PASS
```

No averaging of deterministic guardrails.

No model confidence may override a `block`.

---

## 9. Canonical Validity Guardrail

Validate:

- canonical exists
- canonical is active
- canonical is valid for new/current mappings
- canonical/catalogue version relationship is valid

Missing or inactive canonical → `BLOCK`.

---

## 10. Catalogue-Version Guardrail

Historical mappings keep historical catalogue versions.

New/edited mappings must use the current valid catalogue version.

Invalid new mapping version → `BLOCK`.

---

## 11. Semantic-Provenance Guardrail

When semantic retrieval contributed to the recommendation, validate:

- semantic index exists
- index was valid/current at recommendation time
- candidate belonged to reproducible Top-K
- rank is truthful
- similarity score is truthful
- index/catalogue relationship is valid

Forged candidate/rank/index evidence → `BLOCK`.

---

## 12. Source Extraction Freshness Guardrail

Validate:

```text
source_header.active = true
source_header extraction revision = current sheet extraction revision
```

Superseded header → `BLOCK`.

---

## 13. Datatype Compatibility Guardrail

Compare source inferred datatype with canonical configured datatype.

Initial types:

```text
string
integer
decimal
date
datetime
boolean
unknown
```

Example policy:

```text
date → date         PASS
date → datetime     PASS/REVIEW by config
integer → decimal   PASS/REVIEW
integer → string    REVIEW
date → identifier   BLOCK
boolean → date      BLOCK
unknown → anything  REVIEW
```

The compatibility matrix must be configuration/version driven.

---

## 14. Negative-Keyword Guardrail

Canonical `negative_keywords` remain deterministic evidence.

Example:

```text
Raw header: member_term_date
Candidate: PROVIDER_EFFECTIVE_DATE
Negative keyword: member
```

Result may be `REVIEW` or configured `BLOCK`.

Do not ask the model to reinterpret a triggered rule.

---

## 15. LOB Target Guardrail

Phase 8 behavior remains:

```text
Standardized Col
   ↓
deterministic default LOB Target
   ↓
auto-populated
   ↓
human may override with dropdown
```

JEV/Qwen/local reasoning model never chooses LOB Target.

Phase 9 validates the final selected LOB Target.

The final target must be:

- active
- allowed/configured for the selected canonical
- valid for configured context rules

Catalogue behavior:

```text
one deterministic default LOB target
+
zero or more allowed alternatives
```

Recommended representation:

```text
canonical_id
lob_target_id
is_default
active
```

Invariant:

```text
every active canonical used for mapping:
- has at least one active allowed LOB target
- has exactly one active default LOB target
```

Default unchanged → `PASS`.

Configured allowed alternative → `PASS` or configured `REVIEW`.

Unallowed target → `BLOCK`.

Backend remains authoritative.

---

## 16. Original Five Canonical Columns

For the five original development/synthetic canonical columns:

```text
Default LOB Target = Demographics
```

unless the current catalogue already contains an explicitly approved replacement.

---

## 17. Duplicate Canonical Guardrail

Within one active roster/sheet, detect multiple raw headers mapped to the same canonical.

Example:

```text
first_nm → MEMBER_FIRST_NAME
fname    → MEMBER_FIRST_NAME
```

Initial policy:

```text
REVIEW
```

Do not automatically block because legitimate duplicate/alternate fields may exist.

---

## 18. Memory Conflict Guardrail

Any unresolved Tier 0-3 memory conflict:

```text
BLOCK
```

Model confidence cannot bypass it.

---

## 19. Context Applicability Guardrail

Where canonical applicability is configured for LOB/state/entity/provider/context, validate deterministically.

Preserve the existing Phase 4 meaning that no applicability rows means unrestricted/unspecified unless explicitly changed later.

---

## 20. NO_VALID_MAPPING Guardrails

For no-mapping proposals validate:

- source header is current
- no memory conflict exists
- provenance is valid
- decision did not come from stale retrieval

Do not force a mapping simply because candidates exist.

---

# PART C — CONFIDENCE CALIBRATION

## 21. Raw Confidence Is Not Policy Confidence

Possible raw evidence includes:

```text
JEV probability
local model raw confidence
semantic similarity
memory-tier evidence
```

These are not interchangeable.

Never equate semantic similarity with mapping confidence.

Never equate raw model confidence with calibrated approval confidence.

---

## 22. Calibrated Policy Confidence

Produce `calibrated_confidence` only when sufficient labelled evaluation data exists for the relevant decision source/model/version.

Permitted simple methods may include:

```text
isotonic regression
Platt/logistic calibration
reliability/bin calibration
```

Choose the simplest method justified by evaluation.

If calibration is not trustworthy:

```text
calibrated_confidence = NULL
```

and the row cannot become `eligible` via confidence.

---

## 23. Calibration Partitioning

Evaluate calibration separately where practical for:

```text
tier_0
tier_1
tier_2
tier_3
jev
slm / selected local decision model
```

A model-version change must trigger re-evaluation of calibration validity.

---

## 24. Threshold Selection

User-approved validation target (2026-10-17): maximum false-mapping rate = 1%.
This is a validation target, not a claim of demonstrated production quality.

Do not freeze arbitrary thresholds such as 0.90/0.95 without evaluation.

Support:

```text
POLICY_ELIGIBLE_CONFIDENCE_THRESHOLD
```

The chosen value must be justified using labelled validation data.

Recommended objective:

> Choose the lowest threshold that satisfies the configured maximum false-mapping rate while preserving useful eligible coverage.

Example only:

```text
threshold = 0.93
false mapping rate = 0.7%
eligible coverage = 61%
```

---

# PART D — GOVERNANCE POLICY

## 25. Policy Outcomes

Exactly one:

```text
eligible
needs_review
blocked
```

### eligible

All hard checks passed, no review guardrail is active, and calibrated evidence meets policy.

May participate in bulk approval.

Not silently approved.

### needs_review

No hard block exists, but ambiguity/soft rule/calibration concerns require individual review.

### blocked

A hard deterministic/business conflict exists.

Cannot be approved until corrected or a specifically supported override resolves it.

---

## 26. Policy Decision Algorithm

```text
IF any guardrail = BLOCK
    → blocked
ELSE IF any guardrail = REVIEW
    → needs_review
ELSE IF calibrated confidence exists
    AND calibrated confidence >= eligible threshold
    → eligible
ELSE
    → needs_review
```

Raw model confidence must not bypass this policy.

---

## 27. No Silent Auto-Approval

Phase 9 must not do:

```text
eligible → automatic approved
```

Instead:

```text
eligible → human single/bulk approval
```

Future silent auto-approval requires a separate approved spec.

---

# PART E — POLICY VERSIONING

## 28. mapping_policy_versions

Add a versioned policy table.

Recommended fields:

```text
policy_version_id
policy_name
rule_set_version
datatype_matrix_version
negative_keyword_policy_version
confidence_calibration_version
confidence_thresholds_json
calibration_dataset_hash
policy_config_json
active
created_at
```

Activated policy versions are immutable.

Policy/config changes create a new version.

---

## 29. Mapping Policy Provenance

Preserve:

```text
policy_version_id
policy_outcome
calibrated_confidence
guardrail_summary_json
```

Use existing provenance/audit structures where clean; do not duplicate uncontrolled data unnecessarily.

---

## 30. Optional mapping_policy_evaluations

A separate immutable evaluation table may be introduced if useful.

Conceptual fields:

```text
policy_evaluation_id
source_header_id
mapping_decision_id
mapping_revision_number
policy_version_id
policy_outcome
raw_confidence
calibrated_confidence
guardrail_results_json
created_at
```

If equivalent history is already cleanly represented by existing audit/provenance storage, avoid unnecessary schema duplication.

---

# PART F — HUMAN OVERRIDES

## 31. Override Philosophy

Prefer correcting the mapping/configuration over bypassing a hard rule.

Example:

```text
datatype mismatch
   ↓
user changes Standardized Col
   ↓
rerun Phase 9
```

---

## 32. Supported Overrides

Only explicitly configured soft/review rules may support override.

Possible examples:

```text
duplicate canonical review
allowed alternative LOB target marked exceptional
soft negative-keyword conflict
```

Hard rules should not be overrideable in Phase 9, including:

```text
missing canonical
inactive canonical
stale source extraction
forged semantic provenance
LOB target not allowed
unresolved memory conflict
```

---

## 33. Override Audit

Every accepted override records:

```text
operation_id
actor
rule_id
original_result
override_result
override_reason
policy_version_id
mapping_revision_number
created_at
```

Override reason is mandatory.

---

# PART G — UI / REVIEW WORKFLOW

## 34. Mapping Workspace

Keep:

```text
Select
Raw Col
Standardized Col
Top-K Candidates
LOB Target
Tier Used
Reasoning
Status
```

Do not add another mandatory wide column.

Recommended statuses:

```text
Eligible
Needs Review
Blocked
Approved
Rejected
No Mapping
```

---

## 35. Reasoning Column

Examples:

```text
Eligible · all deterministic checks passed.
Needs Review · duplicate canonical target detected.
Needs Review · confidence below current policy threshold.
Blocked · source datatype date is incompatible with PROVIDER_NPI.
```

No hidden chain-of-thought.

---

## 36. Guardrail Details

Provide details showing:

```text
Policy Version
Policy Outcome
Calibrated Confidence
Rule
Result
Reason
```

Example:

```text
datatype_compatibility    PASS
lob_target_allowed        PASS
duplicate_canonical       REVIEW
semantic_provenance       PASS
```

---

## 37. Review Filters

Support at least:

```text
Eligible
Needs Review
Blocked
Approved
No Mapping
```

---

## 38. Bulk Approval

Bulk approval allowed only for:

```text
policy_outcome = eligible
```

Backend must revalidate eligibility at approval time.

`needs_review` and `blocked` rows cannot be bulk-approved.

---

## 39. Individual Approval

Needs-review rows may be individually approved only after required human review and backend validation.

Blocked rows must not be approved until the blocking cause is resolved.

---

# PART H — SETTINGS

## 40. Policy Settings Visibility

Show safe configuration:

```text
Active Policy Version
Datatype Rule Version
Negative Keyword Rule Version
Calibration Version
Eligible Confidence Threshold
Maximum Allowed False-Mapping Target
Calibration Status
```

---

# PART I — EVALUATION

## 41. Policy Evaluation Command

Provide an offline command such as:

```text
uv run ... evaluate-mapping-policy
```

Use held-out human-reviewed mappings.

---

## 42. Evaluation Metrics

At minimum:

```text
overall mapping accuracy
false mapping rate
eligible coverage
needs-review rate
blocked rate
approval precision among eligible rows
calibration error/reliability
Brier score where appropriate
mean/P95 policy latency
```

Also report by decision source where sample size permits.

---

## 43. Threshold Report

Produce threshold trade-offs such as:

```text
Threshold | Eligible Coverage | False Mapping Rate
0.80      | 78%               | 3.4%
0.90      | 66%               | 1.5%
0.93      | 61%               | 0.7%
0.97      | 42%               | 0.2%
```

Example only; do not freeze a threshold without evidence.

---

## 44. Error Categories

Categorize:

```text
retrieval miss
wrong Phase 8 candidate choice
datatype conflict
negative-keyword conflict
LOB-target invalid
duplicate canonical
memory conflict
stale provenance
confidence/calibration failure
incorrect no-mapping
```

---

# PART J — API

## 45. Policy Evaluation API

Conceptually:

```http
POST /api/mappings/{source_header_id}/evaluate-policy
```

or integrate policy evaluation into the existing mapping/save workflow.

Example response:

```json
{
  "source_header_id": "SH100",
  "policy_version_id": "POLICY_003",
  "policy_outcome": "needs_review",
  "calibrated_confidence": 0.82,
  "guardrails": [
    {"rule_id": "datatype_compatibility", "result": "pass"},
    {"rule_id": "duplicate_canonical", "result": "review"}
  ]
}
```

---

## 46. Save / Approval Revalidation

Before governed save/approval, verify:

1. source header current
2. canonical active
3. final LOB target valid/allowed
4. semantic/model provenance valid where applicable
5. mapping revision current
6. policy version known
7. guardrail evaluation current for the revision
8. blocked rows not approved
9. bulk approval contains only eligible rows
10. override evidence present when required

---

# PART K — SQL SERVER MIGRATION

## 47. Migration Scope

Use the existing migration mechanism.

May add:

```text
mapping_policy_versions
```

and optionally:

```text
mapping_policy_evaluations
```

and/or minimally extend existing governance/catalogue tables as needed.

Migration must:

- preserve Phase 1-8 data
- be non-destructive
- never recreate `agent_parser`
- add deliberate indexes/constraints
- preserve historical decisions/audit

---

## 48. LOB Catalogue Clarification

If not already implemented, extend canonical-to-LOB applicability to support:

```text
canonical_id
lob_target_id
is_default
active
```

Invariant:

```text
>= 1 active allowed LOB target per active canonical used for mapping
exactly 1 active default LOB target per active canonical
```

The five original development canonical columns default to:

```text
Demographics
```

Use a safe migration/seed update.

---

# PART L — TESTING

## 49. Backend Tests — pytest

### Guardrails
- all pass -> pass
- one review -> review
- one block -> block
- block dominates review
- confidence cannot override block

### Canonical/version
- active passes
- missing/inactive blocks
- invalid new catalogue version blocks
- historical mapping remains readable

### Semantic provenance
- truthful evidence passes
- forged rank/candidate/index blocks

### Extraction freshness
- current passes
- superseded blocks

### Datatype
- compatible passes
- uncertain reviews
- impossible mismatch blocks
- unknown reviews

### Negative keywords
- no conflict passes
- soft conflict reviews
- hard conflict blocks

### LOB
- default passes
- valid allowed alternative passes
- invalid alternative blocks
- inactive target blocks
- exactly one default invariant enforced
- human override validated/audited

### Duplicate canonical
- unique passes
- duplicate reviews

### Memory conflict
- unresolved conflict blocks
- confidence cannot bypass it

### Confidence
- raw != calibrated
- missing calibration cannot produce eligible
- threshold applies only to calibrated confidence
- stale model calibration invalidated where applicable

### Policy
- block -> blocked
- review -> needs_review
- pass + threshold -> eligible
- pass + below threshold -> needs_review
- eligible does not auto-approve

### Overrides
- supported override requires reason and audit
- hard-rule override rejected

### Approval
- eligible may bulk approve
- needs-review cannot bulk approve
- blocked cannot approve
- backend revalidates

---

## 50. Frontend Tests — Vitest + React Testing Library

Cover:

- Eligible/Needs Review/Blocked rendering
- concise guardrail reasoning
- policy details
- policy version
- calibrated confidence
- raw confidence not mislabeled
- review filters
- bulk-select excludes non-eligible
- blocked approval disabled
- LOB default auto-populated
- allowed alternative selectable
- invalid LOB error clear
- override reason required

---

## 51. Playwright Phase 9 E2E

### Eligible flow

```text
proposed mapping
 → guardrails pass
 → calibrated threshold met
 → Eligible
 → Bulk Approve
 → approved mapping persists
 → policy provenance retained
```

### Needs-review flow

```text
proposed mapping
 → duplicate/soft rule/confidence issue
 → Needs Review
 → cannot bulk approve
 → user reviews/edits
 → guardrails rerun
```

### Blocked flow

```text
proposed mapping
 → hard datatype/invalid LOB/stale source/memory conflict
 → Blocked
 → approval prevented
 → user corrects issue
 → guardrails rerun
```

### LOB override flow

```text
Standardized Col
 → default LOB auto-populates
 → user selects allowed alternative
 → backend validates
 → Phase 9 evaluates
 → provenance retained
```

### Policy version flow

```text
mapping evaluated under POLICY_A
 → policy changes
 → POLICY_B created
 → historical evaluation still references POLICY_A
```

---

# PART M — ACCEPTANCE CRITERIA

## 52. Phase 9 Acceptance Criteria

### Architecture
- [x] Phase 9 does not choose Standardized Col.
- [x] no new reasoning model introduced.
- [x] deterministic rules remain outside model prompts.
- [x] model-agnostic provenance supported.
- [x] TRM absent.

### Guardrails
- [x] pass/review/block implemented.
- [x] block dominates.
- [x] canonical validity rule exists.
- [x] catalogue-version rule exists.
- [x] semantic-provenance rule exists.
- [x] extraction-freshness rule exists.
- [x] datatype rule exists.
- [x] negative-keyword rule exists.
- [x] LOB-target validation exists.
- [x] duplicate-canonical detection exists.
- [x] memory-conflict guardrail exists.
- [x] NO_VALID_MAPPING handled explicitly.

### LOB Target
- [x] Standardized Col determines deterministic default LOB.
- [x] LOB remains editable through configured alternatives.
- [x] AI never chooses LOB.
- [x] backend validates final LOB.
- [x] invalid target blocks.
- [x] exactly one active default per canonical.
- [x] five original development canonicals default to Demographics.

### Confidence
- [x] semantic similarity is not confidence.
- [x] raw model confidence is not calibrated confidence.
- [x] calibrated confidence uses labelled evaluation.
- [x] insufficient data -> no calibrated confidence.
- [x] threshold applies only to calibrated confidence.
- [x] threshold justified by evaluation.

### Governance
- [x] outcomes exactly eligible/needs_review/blocked.
- [x] eligible does not auto-approve.
- [x] only eligible can bulk approve.
- [x] needs-review requires individual review.
- [x] blocked cannot approve until resolved.
- [x] backend revalidates before approval.

### Versioning
- [x] mapping_policy_versions exists.
- [x] activated versions immutable.
- [x] decisions/evaluations preserve policy version.
- [x] policy changes do not rewrite history.
- [x] Settings shows active policy.

### Overrides
- [x] only supported rules overrideable.
- [x] reason mandatory.
- [x] override audited.
- [x] hard-rule bypass rejected.

### UI
- [x] statuses display correctly.
- [x] concise deterministic reasoning shown.
- [x] rule details inspectable.
- [x] filters work.
- [x] bulk approval excludes non-eligible.
- [x] no hidden chain-of-thought shown.

### Evaluation
- [x] evaluation command exists.
- [x] false mapping rate reported.
- [x] eligible coverage reported.
- [x] needs-review rate reported.
- [x] blocked rate reported.
- [x] eligible precision reported.
- [x] calibration quality reported.
- [x] threshold trade-off report produced.
- [x] errors categorized.

### Tests
- [x] pytest passes.
- [x] Vitest passes.
- [x] eligible E2E passes.
- [x] needs-review E2E passes.
- [x] blocked E2E passes.
- [x] LOB override E2E passes.
- [x] policy-version E2E passes.

### Regression
- [x] applicable Phase 1-8 tests pass.
- [x] upload/extraction works.
- [x] manual mapping works.
- [x] catalogue works.
- [x] audit/history works.
- [x] Tier 0-3 work.
- [x] Phase 7 Top-K works.
- [x] Phase 8 decision flow works when enabled.
- [x] manual fallback works if Phase 8 models unavailable.

---

## 53. Required Completion Report

Codex must report:

1. files/components changed
2. SQL migrations applied
3. guardrail rules/versions
4. datatype matrix/version
5. LOB validation/default/alternative behavior
6. duplicate-canonical behavior
7. policy-version behavior
8. calibration method
9. calibration dataset/hash/size where applicable
10. selected threshold and justification
11. false mapping rate
12. eligible coverage
13. needs-review rate
14. blocked rate
15. override behavior
16. Settings/UI changes
17. commands run
18. pytest results
19. Vitest results
20. Playwright results
21. browser walkthrough evidence
22. known limitations
23. PASS/FAIL for every acceptance criterion

Do not begin Phase 10.

---

## 54. Frozen Phase 9 Decisions

1. Phase 9 is deterministic governance, not mapping.
2. Phase 9 never chooses Standardized Col.
3. No new LLM/SLM/judge model is introduced.
4. Guardrails return pass/review/block.
5. Any block dominates all confidence/evidence.
6. Confidence cannot override deterministic block.
7. Raw confidence and semantic similarity are not calibrated policy confidence.
8. Calibration is based on labelled evaluation data.
9. If calibration is not trustworthy, calibrated confidence is unavailable.
10. Threshold is justified by false-mapping/coverage trade-offs.
11. Outcomes are eligible/needs_review/blocked.
12. Eligible means bulk-approval eligible, not auto-approved.
13. Human approval remains mandatory.
14. Only eligible rows may be bulk-approved.
15. Needs-review rows require individual review.
16. Blocked rows cannot approve until resolved.
17. Canonical validity is deterministic.
18. Catalogue-version validity is deterministic.
19. Semantic provenance is backend-revalidated.
20. Stale/superseded source extraction cannot approve.
21. Datatype compatibility uses a versioned deterministic matrix.
22. Negative-keyword rules are deterministic/versioned.
23. Standardized Col determines deterministic default LOB.
24. LOB remains editable via configured allowed alternatives.
25. AI never chooses LOB Target.
26. Backend validates final selected LOB Target.
27. Every active canonical used for mapping has >=1 allowed target and exactly 1 default.
28. Five original development canonical columns default to Demographics.
29. Duplicate raw headers mapping to same canonical initially produce review.
30. Unresolved memory conflict blocks approval.
31. NO_VALID_MAPPING remains a valid governed outcome.
32. Policy versions are immutable.
33. Historical decisions preserve policy version.
34. Supported overrides require reason and audit.
35. Hard non-overrideable guardrails cannot be bypassed.
36. Reasoning UI shows concise evidence, never chain-of-thought.
37. Phase 9 is independent of whether Phase 8 uses JEV, Qwen, MedGemma, or another approved provider.
38. Phase 10 owns end-to-end quality/privacy/performance/operational hardening.

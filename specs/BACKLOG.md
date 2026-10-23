# Agent-Mapper backlog

## Prompt and model-context improvements

Status: deferred by the user on 19 October 2026. No implementation scheduled.

Revisit after the current catalogue and mapping changes:

1. Make the header/sample conflict rule explicit in both batch prompts. Samples support meaning; they do not prove identity. Conflicting evidence requires review.
2. Select representative masked samples instead of only the first three distinct values. Preserve meaningful exceptions such as `Closed` among time values. Describe any pattern counts using the actual sample population examined.
3. Add bounded, useful context: sheet name, physical column position, wider neighbors where helpful, output schema/version, candidate domain, and relevant abbreviations. Do not treat a guessed category as fact.
4. Preserve distinguishing candidate definitions within request budgets. Align relevant metadata between batch and single-column paths.
5. Distinguish rejection of a Top-K shortlist from evidence that the complete schema has no suitable field. Evaluate bounded candidate expansion and whether sample-pattern summaries improve retrieval.
6. Compose common JEV safety instructions with batch-specific instructions; the current batch override drops the explicit untrusted-data wording. Label JEV evidence as advisory for Qwen.
7. Keep datatype, applicability, duplicate/cardinality checks, and approval enforcement in the backend. Do not copy unconditional sample precedence, generic NPI-to-Type-1 assumptions, forced minimum model confidence, or blanket foreign-state rejection into prompts.
8. Compare revised prompts/retrieval against reviewed examples using isolated tests and synthetic providers. Include ambiguous identifiers, sample conflicts, missing candidates, repeated groups, and unsupported fields. Paid evaluation requires a separately agreed scope.

Related discussion: comparison of the photographed production prompt with `backend/app/reasoning/batch.py`, `jev.py`, `qwen_prompt.py`, `sample_context.py`, and retrieval/guardrail code.

## Current design discussion: scalar and repeating fields

Status: Language/Specialty vector semantics and no fixed slot count confirmed. Implemented and deployed on 20 October 2026; see [the change contract](changes/vector-field-mapping.md).

- Confirmed: `vector` means multiple source columns can select the same standardized field, with separate numbered LOB targets. This is not a semantic embedding vector.
- Confirmed example:

  | Source column | Standardized field | LOB target |
  |---|---|---|
  | Language 1 | Provider_Language | Provider_language_1 |
  | Language 2 | Provider_Language | Provider_language_2 |
  | Language3 | Provider_Language | Provider_language_3 |

- Confirmed: the application should recognize the occurrence and select the correct LOB target automatically. Models identify the business field; deterministic application logic should resolve the occurrence and validate the target.
- Confirmed on 19 October 2026: existing fields are scalar; add vector definitions for Language and Specialty. Specialty uses one canonical business field with separate numbered outputs:

  | Source column | Standardized field | LOB target |
  |---|---|---|
  | Primary Specialty | Provider_Specialty | Specialty_1 |
  | Secondary Specialty | Provider_Specialty | Specialty_2 |
  | Addl Specialty | Provider_Specialty | Specialty_3 |

- Named occurrence cues (`Primary`, `Secondary`, `Addl`/`Additional`) must be understood alongside explicit numbered source labels. Do not create a separate standardized field for each occurrence.
- Implementation constraint found in source: Medicaid V1's existing `PROVIDER_SPECIALTY -> Specialty` pair is frozen. Preserve it and historical mappings; introduce the repeating output shape under a new output version. A new Language field is also outside the frozen 33-field V1 definition.
- Proposed safeguards, still to finalize: preserve explicit occurrence numbers; recognize bounded spelling/separator variants after the canonical field is determined; flag duplicate occurrence numbers; use only configured targets in the selected output schema. Do not invent missing targets, silently overwrite another column, or let an unrelated digit in a header determine an occurrence.
- Confirmed: examples are not a maximum; use wildcard templates and materialize numbered targets on demand.
- Current implementation choice: ambiguous or missing positions require review and an explicit occurrence. Grouping related location fields and adding more vector meanings remain future work.
- Define cardinality against the selected output record/group, not uniqueness across every provider row in a file.
- The current V1 manifest defines 33 flat output columns. A repeating-field extension must explicitly define occurrence/group identity and export behavior; allowing duplicate canonical selections alone is insufficient.
- Preserve frozen V1 pairs and existing reviewed history. Do not migrate or reclassify the working catalogue until the intended output shape is agreed.

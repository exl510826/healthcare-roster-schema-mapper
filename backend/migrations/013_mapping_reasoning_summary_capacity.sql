-- Preserve complete validated AI explanations during both insert and update approvals.
-- Qwen accepts up to 500 Unicode characters. NVARCHAR uses UTF-16 code units;
-- 1000 units also accommodates 500 supplementary characters without truncation.
-- Widen storage only: do not rewrite decisions, approvals, memory, or audit history.
ALTER TABLE agent_mapper.mapping_decisions
    ALTER COLUMN reasoning_summary nvarchar(1000) NOT NULL;

-- Progress readers find the current run through this index, then read its payload
-- from the primary key. Checkpoint writes must not lock both in the reverse order.
CREATE INDEX IX_sheet_runs_extraction ON agent_mapper.sheet_mapping_runs
    (source_sheet_id, extraction_revision, mapping_revision DESC)
    WITH (DROP_EXISTING = ON);

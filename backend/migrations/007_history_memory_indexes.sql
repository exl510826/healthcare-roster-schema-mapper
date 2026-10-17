-- Retained Phase 6 observations grow audit/history cardinality. Page narrow keys
-- in index order so SQL Express does not need a query-workspace sort grant.
CREATE INDEX IX_audit_type_chronology ON agent_mapper.audit_events
    (entity_type,created_at,audit_event_id);
CREATE INDEX IX_audit_chronology ON agent_mapper.audit_events(created_at,audit_event_id);
CREATE INDEX IX_mapping_latest_revision ON agent_mapper.mapping_decisions
    (updated_at DESC,mapping_decision_id) INCLUDE(source_header_id,status,standardized_col_id,lob_target_id);

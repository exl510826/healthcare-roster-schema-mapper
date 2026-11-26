DECLARE @latest_schema varchar(80) = (
    SELECT TOP (1) output_schema_id FROM agent_mapper.output_schemas
    ORDER BY version DESC, created_at DESC, output_schema_id DESC
);
UPDATE agent_mapper.output_schemas SET active=0
WHERE active=1 AND output_schema_id<>@latest_schema;
UPDATE agent_mapper.output_schemas SET active=1 WHERE output_schema_id=@latest_schema;
CREATE UNIQUE INDEX UQ_single_active_output_schema ON agent_mapper.output_schemas(active)
    WHERE active=1;

DECLARE @superseded TABLE (registry_id uniqueidentifier PRIMARY KEY, kept_id uniqueidentifier);
WITH Ranked AS (
    SELECT r.tier3_mapping_id,
        FIRST_VALUE(r.tier3_mapping_id) OVER (PARTITION BY r.header_hash ORDER BY
            r.active DESC, COALESCE(s.active,0) DESC, r.updated_at DESC, r.tier3_mapping_id) AS kept_id
    FROM agent_mapper.tier3_mapping_registry r
    LEFT JOIN agent_mapper.output_schemas s ON s.output_schema_id=r.output_schema_id
)
INSERT INTO @superseded
SELECT tier3_mapping_id,kept_id FROM Ranked WHERE tier3_mapping_id<>kept_id;

DECLARE @operation uniqueidentifier = NEWID();
INSERT INTO agent_mapper.audit_events
    (audit_event_id,operation_id,entity_type,entity_id,event_type,actor_type,
     before_state_json,metadata_json)
SELECT NEWID(),@operation,'tier3_registry',CONVERT(varchar(36),r.tier3_mapping_id),
    'tier3_registry_superseded','system',
    (SELECT r.* FOR JSON PATH, WITHOUT_ARRAY_WRAPPER),
    (SELECT d.kept_id AS kept_registry_id FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)
FROM agent_mapper.tier3_mapping_registry r JOIN @superseded d ON d.registry_id=r.tier3_mapping_id;

UPDATE s SET review_status='pending',reviewed_at=NULL,reviewed_by=NULL,
    discovery_key=NULL,updated_at=SYSUTCDATETIME()
FROM agent_mapper.tier3_mapping_staging s
JOIN agent_mapper.tier3_mapping_registry r ON r.approved_from_staging_id=s.tier3_staging_id
JOIN @superseded d ON d.registry_id=r.tier3_mapping_id
WHERE s.review_status='approved' AND s.archived=0 AND NOT EXISTS (
    SELECT 1 FROM agent_mapper.tier3_mapping_registry kept
    WHERE kept.approved_from_staging_id=s.tier3_staging_id
    AND NOT EXISTS (SELECT 1 FROM @superseded removed WHERE removed.registry_id=kept.tier3_mapping_id)
);

DELETE r FROM agent_mapper.tier3_mapping_registry r
JOIN @superseded d ON d.registry_id=r.tier3_mapping_id;
CREATE UNIQUE INDEX UQ_registry_normalized_header ON agent_mapper.tier3_mapping_registry(header_hash);

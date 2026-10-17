CREATE TABLE agent_mapper.mapping_policy_versions (
    policy_version_id uniqueidentifier NOT NULL PRIMARY KEY,
    policy_name nvarchar(120) NOT NULL,
    rule_set_version varchar(40) NOT NULL,
    datatype_matrix_version varchar(40) NOT NULL,
    negative_keyword_policy_version varchar(40) NOT NULL,
    confidence_calibration_version varchar(80) NULL,
    confidence_thresholds_json nvarchar(max) NOT NULL CHECK(ISJSON(confidence_thresholds_json)=1),
    calibration_dataset_hash char(64) NULL,
    policy_config_json nvarchar(max) NOT NULL CHECK(ISJSON(policy_config_json)=1),
    active bit NOT NULL DEFAULT 1,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
ALTER TABLE agent_mapper.audit_events DROP CONSTRAINT CK_audit_phase6_entities;
ALTER TABLE agent_mapper.audit_events ADD CONSTRAINT CK_audit_phase9_entities CHECK(entity_type IN
    ('mapping_decision','canonical_column','canonical_alias','lob_target','canonical_lob_applicability',
    'catalogue','source_sheet','tier3_staging','tier3_registry','mapping_policy'));
CREATE UNIQUE INDEX UQ_active_mapping_policy ON agent_mapper.mapping_policy_versions(active) WHERE active=1;
-- Activated configuration is immutable, including after supersession. Only active can change.
EXEC(N'CREATE TRIGGER agent_mapper.mapping_policy_immutable ON agent_mapper.mapping_policy_versions
AFTER UPDATE, DELETE AS BEGIN
 SET NOCOUNT ON;
 IF EXISTS(SELECT 1 FROM deleted d LEFT JOIN inserted i ON i.policy_version_id=d.policy_version_id
 WHERE i.policy_version_id IS NULL OR i.policy_name<>d.policy_name OR i.rule_set_version<>d.rule_set_version
 OR i.datatype_matrix_version<>d.datatype_matrix_version
 OR i.negative_keyword_policy_version<>d.negative_keyword_policy_version
 OR ISNULL(i.confidence_calibration_version,'''')<>ISNULL(d.confidence_calibration_version,'''')
 OR i.confidence_thresholds_json<>d.confidence_thresholds_json
 OR ISNULL(i.calibration_dataset_hash,'''')<>ISNULL(d.calibration_dataset_hash,'''')
 OR i.policy_config_json<>d.policy_config_json OR i.created_at<>d.created_at)
 THROW 51009, ''Activated mapping policy versions are immutable.'', 1;
END');

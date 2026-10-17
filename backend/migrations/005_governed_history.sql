ALTER TABLE agent_mapper.mapping_decisions ADD revision_number int NOT NULL
    CONSTRAINT DF_mapping_revision DEFAULT 1 CONSTRAINT CK_mapping_revision CHECK(revision_number>0);
ALTER TABLE agent_mapper.source_sheets ADD current_extraction_revision int NOT NULL
    CONSTRAINT DF_sheet_revision DEFAULT 0 CONSTRAINT CK_sheet_revision CHECK(current_extraction_revision>=0);
ALTER TABLE agent_mapper.source_headers ADD extraction_revision int NOT NULL
    CONSTRAINT DF_header_revision DEFAULT 1,
    active bit NOT NULL CONSTRAINT DF_header_active DEFAULT 1,
    superseded_at datetime2 NULL;
ALTER TABLE agent_mapper.source_headers DROP CONSTRAINT UQ_source_headers_position;
ALTER TABLE agent_mapper.source_headers ADD CONSTRAINT UQ_source_headers_revision_position
    UNIQUE(source_sheet_id,extraction_revision,column_index);
CREATE INDEX IX_headers_active_revision
    ON agent_mapper.source_headers(source_sheet_id,active,extraction_revision);
CREATE INDEX IX_mapping_status_activity ON agent_mapper.mapping_decisions(status,updated_at);

CREATE TABLE agent_mapper.audit_events (
    audit_event_id uniqueidentifier NOT NULL CONSTRAINT PK_audit_events PRIMARY KEY,
    operation_id uniqueidentifier NOT NULL,
    entity_type varchar(40) NOT NULL CHECK(entity_type IN
        ('mapping_decision','canonical_column','canonical_alias','lob_target',
         'canonical_lob_applicability','catalogue','source_sheet')),
    entity_id varchar(200) NOT NULL,
    event_type varchar(60) NOT NULL,
    actor_type varchar(12) NOT NULL CHECK(actor_type IN ('user','system','import')),
    actor_id nvarchar(120) NULL,
    before_state_json nvarchar(max) NULL CHECK(before_state_json IS NULL OR ISJSON(before_state_json)=1),
    after_state_json nvarchar(max) NULL CHECK(after_state_json IS NULL OR ISJSON(after_state_json)=1),
    metadata_json nvarchar(max) NOT NULL CHECK(ISJSON(metadata_json)=1),
    catalogue_version_id uniqueidentifier NULL REFERENCES agent_mapper.catalogue_versions(catalogue_version_id),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE INDEX IX_audit_entity_activity ON agent_mapper.audit_events(entity_type,entity_id,created_at);
CREATE INDEX IX_audit_operation ON agent_mapper.audit_events(operation_id);
CREATE INDEX IX_audit_catalogue ON agent_mapper.audit_events(catalogue_version_id);
EXEC(N'CREATE TRIGGER agent_mapper.audit_events_immutable
ON agent_mapper.audit_events INSTEAD OF UPDATE, DELETE AS
THROW 51006, ''Audit events are append-only.'', 1;');

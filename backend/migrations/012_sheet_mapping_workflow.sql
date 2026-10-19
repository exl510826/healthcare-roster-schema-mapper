-- CR-002: additive state only. No historical backfill or business-data changes.
CREATE TABLE agent_mapper.sheet_workflows (
    source_sheet_id uniqueidentifier NOT NULL PRIMARY KEY
        REFERENCES agent_mapper.source_sheets(source_sheet_id),
    confirmed_revision int NULL,
    rejected bit NOT NULL DEFAULT 0,
    rejection_reason nvarchar(500) NULL,
    sheet_type nvarchar(80) NULL,
    state_version int NOT NULL DEFAULT 1,
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE TABLE agent_mapper.header_confirmations (
    confirmation_id uniqueidentifier NOT NULL PRIMARY KEY,
    source_sheet_id uniqueidentifier NOT NULL REFERENCES agent_mapper.source_sheets(source_sheet_id),
    extraction_revision int NOT NULL CHECK(extraction_revision>0),
    header_row int NOT NULL,
    snapshot_json nvarchar(max) NOT NULL CHECK(ISJSON(snapshot_json)=1),
    confirmed_by nvarchar(120) NOT NULL,
    confirmed_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_header_confirmation UNIQUE(source_sheet_id,extraction_revision)
);
CREATE TABLE agent_mapper.sheet_mapping_runs (
    run_id uniqueidentifier NOT NULL PRIMARY KEY,
    source_sheet_id uniqueidentifier NOT NULL REFERENCES agent_mapper.source_sheets(source_sheet_id),
    extraction_revision int NOT NULL,
    mapping_revision int NOT NULL CHECK(mapping_revision>0),
    catalogue_version_id uniqueidentifier NOT NULL REFERENCES agent_mapper.catalogue_versions(catalogue_version_id),
    status varchar(30) NOT NULL CHECK(status IN ('queued','running','draft','approved','failed')),
    edit_version int NOT NULL DEFAULT 1,
    rows_json nvarchar(max) NOT NULL CHECK(ISJSON(rows_json)=1),
    config_json nvarchar(max) NOT NULL CHECK(ISJSON(config_json)=1),
    approved_snapshot_json nvarchar(max) NULL CHECK(approved_snapshot_json IS NULL OR ISJSON(approved_snapshot_json)=1),
    approved_by nvarchar(120) NULL,
    approved_at datetime2 NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_sheet_mapping_revision UNIQUE(source_sheet_id,mapping_revision)
);
CREATE INDEX IX_sheet_runs_extraction ON agent_mapper.sheet_mapping_runs
    (source_sheet_id,extraction_revision,mapping_revision DESC) INCLUDE(status,edit_version);
EXEC(N'CREATE TRIGGER agent_mapper.header_confirmations_immutable
ON agent_mapper.header_confirmations INSTEAD OF UPDATE, DELETE AS
THROW 51021, ''Confirmed header snapshots are immutable.'', 1;');
EXEC(N'CREATE TRIGGER agent_mapper.sheet_approval_immutable
ON agent_mapper.sheet_mapping_runs AFTER UPDATE, DELETE AS
IF EXISTS(SELECT 1 FROM deleted WHERE approved_at IS NOT NULL)
THROW 51022, ''Approved sheet snapshots are immutable; create a new revision.'', 1;');

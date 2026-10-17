ALTER TABLE agent_mapper.source_files ADD
    lob nvarchar(80) NULL, state nvarchar(80) NULL, roster_id nvarchar(80) NULL,
    provider_name nvarchar(80) NULL, source_datetime datetime2 NULL,
    filename_parse_status varchar(20) NOT NULL CONSTRAINT DF_filename_parse DEFAULT 'invalid_format'
        CONSTRAINT CK_filename_parse CHECK(filename_parse_status IN ('parsed','partial','invalid_format'));
ALTER TABLE agent_mapper.mapping_decisions ADD provenance_json nvarchar(max) NULL
    CONSTRAINT CK_mapping_provenance CHECK(provenance_json IS NULL OR ISJSON(provenance_json)=1);
ALTER TABLE agent_mapper.mapping_decisions DROP CONSTRAINT CK_mapping_manual;
ALTER TABLE agent_mapper.mapping_decisions ADD CONSTRAINT CK_mapping_tiers
    CHECK(tier_used IN ('manual','tier_0','tier_1','tier_2','tier_3'));
ALTER TABLE agent_mapper.mapping_decisions DROP CONSTRAINT CK_mapping_selection;
-- A negative memory suggestion is an unreviewed draft until explicitly confirmed.
EXEC(N'ALTER TABLE agent_mapper.mapping_decisions ADD CONSTRAINT CK_mapping_memory_selection CHECK (
    (status=''no_mapping'' AND standardized_col_id IS NULL AND lob_target_id IS NULL)
    OR (status IN (''draft'',''approved'',''rejected'') AND standardized_col_id IS NOT NULL AND lob_target_id IS NOT NULL)
    OR (status=''draft'' AND standardized_col_id IS NULL AND lob_target_id IS NULL
        AND tier_used<>''manual'' AND provenance_json IS NOT NULL
        AND JSON_VALUE(provenance_json,''$.decision_kind'')=''no_mapping'')
);');

CREATE TABLE agent_mapper.structure_fingerprints (
    structure_fingerprint_id uniqueidentifier NOT NULL PRIMARY KEY,
    source_sheet_id uniqueidentifier NOT NULL REFERENCES agent_mapper.source_sheets(source_sheet_id),
    extraction_revision int NOT NULL CHECK(extraction_revision>0),
    exact_structure_hash char(64) NOT NULL,
    ordered_headers_json nvarchar(max) NOT NULL CHECK(ISJSON(ordered_headers_json)=1),
    header_multiset_json nvarchar(max) NOT NULL CHECK(ISJSON(header_multiset_json)=1),
    header_count int NOT NULL CHECK(header_count>0),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_fingerprint_revision UNIQUE(source_sheet_id,extraction_revision)
);
CREATE INDEX IX_fingerprint_exact ON agent_mapper.structure_fingerprints(exact_structure_hash);

CREATE TABLE agent_mapper.approved_mapping_memory (
    memory_entry_id uniqueidentifier NOT NULL PRIMARY KEY,
    mapping_decision_id uniqueidentifier NOT NULL REFERENCES agent_mapper.mapping_decisions(mapping_decision_id),
    mapping_revision_number int NOT NULL CHECK(mapping_revision_number>0),
    source_header_id uniqueidentifier NOT NULL REFERENCES agent_mapper.source_headers(source_header_id),
    structure_fingerprint_id uniqueidentifier NOT NULL REFERENCES agent_mapper.structure_fingerprints(structure_fingerprint_id),
    normalized_header nvarchar(max) NOT NULL,
    header_hash char(64) NOT NULL,
    canonical_id varchar(80) NULL REFERENCES agent_mapper.canonical_columns(canonical_id),
    lob_target_id varchar(80) NULL REFERENCES agent_mapper.lob_targets(lob_target_id),
    decision_kind varchar(16) NOT NULL CHECK(decision_kind IN ('mapping','no_mapping')),
    lob nvarchar(80) NULL, state nvarchar(80) NULL, roster_id nvarchar(80) NULL, provider_name nvarchar(80) NULL,
    catalogue_version_id uniqueidentifier NOT NULL REFERENCES agent_mapper.catalogue_versions(catalogue_version_id),
    active bit NOT NULL DEFAULT 1,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(), invalidated_at datetime2 NULL,
    CONSTRAINT UQ_memory_revision UNIQUE(mapping_decision_id,mapping_revision_number),
    CONSTRAINT CK_memory_outcome CHECK (
        (decision_kind='mapping' AND canonical_id IS NOT NULL AND lob_target_id IS NOT NULL)
        OR (decision_kind='no_mapping' AND canonical_id IS NULL AND lob_target_id IS NULL))
);
CREATE INDEX IX_memory_context ON agent_mapper.approved_mapping_memory(active,header_hash,lob,state,roster_id,provider_name);
CREATE INDEX IX_memory_fingerprint ON agent_mapper.approved_mapping_memory(structure_fingerprint_id,active);

CREATE TABLE agent_mapper.tier3_mapping_staging (
    tier3_staging_id uniqueidentifier NOT NULL PRIMARY KEY,
    normalized_header nvarchar(max) NOT NULL,
    canonical_id varchar(80) NULL REFERENCES agent_mapper.canonical_columns(canonical_id),
    lob_target_id varchar(80) NULL REFERENCES agent_mapper.lob_targets(lob_target_id),
    decision_kind varchar(16) NOT NULL CHECK(decision_kind IN ('mapping','no_mapping')),
    lob nvarchar(80) NULL, state nvarchar(80) NULL, provider_name nvarchar(80) NULL,
    source_mapping_decision_id uniqueidentifier NULL REFERENCES agent_mapper.mapping_decisions(mapping_decision_id),
    source_header_id uniqueidentifier NULL REFERENCES agent_mapper.source_headers(source_header_id),
    discovered_by varchar(20) NOT NULL DEFAULT 'manual',
    model_name nvarchar(120) NULL, model_version nvarchar(120) NULL, model_confidence float NULL,
    reasoning_summary nvarchar(500) NOT NULL,
    review_status varchar(16) NOT NULL DEFAULT 'pending' CHECK(review_status IN ('pending','approved','rejected')),
    reviewed_at datetime2 NULL, reviewed_by nvarchar(120) NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(), updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_staging_scope CHECK ((state IS NULL OR lob IS NOT NULL) AND (provider_name IS NULL OR state IS NOT NULL)),
    CONSTRAINT CK_staging_outcome CHECK ((decision_kind='mapping' AND canonical_id IS NOT NULL AND lob_target_id IS NOT NULL)
        OR (decision_kind='no_mapping' AND canonical_id IS NULL AND lob_target_id IS NULL))
);
CREATE INDEX IX_staging_review ON agent_mapper.tier3_mapping_staging(review_status,created_at);

CREATE TABLE agent_mapper.tier3_mapping_registry (
    tier3_mapping_id uniqueidentifier NOT NULL PRIMARY KEY,
    normalized_header nvarchar(max) NOT NULL, header_hash char(64) NOT NULL,
    canonical_id varchar(80) NULL REFERENCES agent_mapper.canonical_columns(canonical_id),
    lob_target_id varchar(80) NULL REFERENCES agent_mapper.lob_targets(lob_target_id),
    lob nvarchar(80) NULL, state nvarchar(80) NULL, provider_name nvarchar(80) NULL,
    decision_kind varchar(16) NOT NULL CHECK(decision_kind IN ('mapping','no_mapping')),
    support_count int NOT NULL DEFAULT 1 CHECK(support_count>0),
    source_count int NOT NULL DEFAULT 1 CHECK(source_count>0),
    approved_from_staging_id uniqueidentifier NOT NULL UNIQUE REFERENCES agent_mapper.tier3_mapping_staging(tier3_staging_id),
    active bit NOT NULL DEFAULT 1,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(), updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_registry_scope CHECK ((state IS NULL OR lob IS NOT NULL) AND (provider_name IS NULL OR state IS NOT NULL)),
    CONSTRAINT CK_registry_outcome CHECK ((decision_kind='mapping' AND canonical_id IS NOT NULL AND lob_target_id IS NOT NULL)
        OR (decision_kind='no_mapping' AND canonical_id IS NULL AND lob_target_id IS NULL))
);
CREATE INDEX IX_registry_scope ON agent_mapper.tier3_mapping_registry(active,header_hash,lob,state,provider_name);

-- Phase 5 used an unnamed entity-type check. Discover only that column's check.
DECLARE @check_name sysname;
SELECT @check_name=name FROM sys.check_constraints
WHERE parent_object_id=OBJECT_ID(N'agent_mapper.audit_events')
    AND COL_NAME(parent_object_id,parent_column_id)='entity_type';
IF @check_name IS NOT NULL BEGIN
    DECLARE @drop_check nvarchar(500)=N'ALTER TABLE agent_mapper.audit_events DROP CONSTRAINT '+QUOTENAME(@check_name);
    EXEC(@drop_check);
END;
ALTER TABLE agent_mapper.audit_events ADD CONSTRAINT CK_audit_phase6_entities CHECK(entity_type IN
    ('mapping_decision','canonical_column','canonical_alias','lob_target','canonical_lob_applicability',
    'catalogue','source_sheet','tier3_staging','tier3_registry'));

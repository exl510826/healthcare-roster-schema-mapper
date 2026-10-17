ALTER TABLE agent_mapper.canonical_columns ADD
    business_definition nvarchar(4000) NOT NULL CONSTRAINT DF_canonical_definition DEFAULT '',
    negative_keywords_json nvarchar(max) NOT NULL CONSTRAINT DF_canonical_negative DEFAULT '[]',
    example_values_json nvarchar(max) NOT NULL CONSTRAINT DF_canonical_examples DEFAULT '[]',
    CONSTRAINT CK_canonical_negative CHECK (ISJSON(negative_keywords_json)=1),
    CONSTRAINT CK_canonical_examples CHECK (ISJSON(example_values_json)=1);

CREATE TABLE agent_mapper.canonical_aliases (
    alias_id uniqueidentifier NOT NULL CONSTRAINT PK_canonical_aliases PRIMARY KEY,
    canonical_id varchar(80) NOT NULL REFERENCES agent_mapper.canonical_columns(canonical_id),
    alias_text nvarchar(200) NOT NULL,
    normalized_alias nvarchar(200) NOT NULL,
    alias_type varchar(16) NOT NULL CHECK (alias_type IN ('alias','abbreviation')),
    active bit NOT NULL DEFAULT 1,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_canonical_alias UNIQUE(canonical_id, normalized_alias, alias_type)
);
CREATE INDEX IX_alias_lookup ON agent_mapper.canonical_aliases(normalized_alias, active);

CREATE TABLE agent_mapper.canonical_lob_applicability (
    canonical_id varchar(80) NOT NULL REFERENCES agent_mapper.canonical_columns(canonical_id),
    lob_target_id varchar(80) NOT NULL REFERENCES agent_mapper.lob_targets(lob_target_id),
    active bit NOT NULL DEFAULT 1,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_canonical_applicability PRIMARY KEY(canonical_id,lob_target_id)
);
CREATE INDEX IX_applicability_lob ON agent_mapper.canonical_lob_applicability(lob_target_id,active);

CREATE TABLE agent_mapper.catalogue_versions (
    catalogue_version_id uniqueidentifier NOT NULL CONSTRAINT PK_catalogue_versions PRIMARY KEY,
    version_number int NOT NULL CONSTRAINT UQ_catalogue_number UNIQUE,
    snapshot_json nvarchar(max) NOT NULL CHECK (ISJSON(snapshot_json)=1),
    snapshot_hash char(64) NOT NULL,
    change_summary nvarchar(500) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
EXEC(N'CREATE TRIGGER agent_mapper.catalogue_versions_immutable
ON agent_mapper.catalogue_versions INSTEAD OF UPDATE, DELETE AS
THROW 51004, ''Catalogue versions are immutable.'', 1;');

ALTER TABLE agent_mapper.mapping_decisions ADD catalogue_version_id uniqueidentifier NULL
    CONSTRAINT FK_mapping_catalogue REFERENCES agent_mapper.catalogue_versions(catalogue_version_id);
CREATE INDEX IX_mapping_catalogue ON agent_mapper.mapping_decisions(catalogue_version_id);

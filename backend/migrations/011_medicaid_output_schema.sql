CREATE TABLE agent_mapper.output_schemas (
    output_schema_id varchar(80) NOT NULL PRIMARY KEY,
    source_lob varchar(80) NOT NULL,
    schema_name varchar(120) NOT NULL,
    version int NOT NULL CHECK(version>0),
    active bit NOT NULL DEFAULT 1,
    is_demo bit NOT NULL DEFAULT 0,
    source_manifest_hash char(64) NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_output_schema_version UNIQUE(source_lob,schema_name,version)
);
ALTER TABLE agent_mapper.lob_targets ADD
    output_schema_id varchar(80) NULL REFERENCES agent_mapper.output_schemas(output_schema_id),
    ordinal_position int NULL CHECK(ordinal_position>0),
    output_data_type varchar(20) NULL;
EXEC(N'CREATE UNIQUE INDEX UQ_output_column_name ON agent_mapper.lob_targets(output_schema_id,lob_target_name)
    WHERE output_schema_id IS NOT NULL;');
EXEC(N'CREATE UNIQUE INDEX UQ_output_column_ordinal ON agent_mapper.lob_targets(output_schema_id,ordinal_position)
    WHERE output_schema_id IS NOT NULL AND ordinal_position IS NOT NULL;');
CREATE TABLE agent_mapper.canonical_transformation_rules (
    canonical_id varchar(80) NOT NULL PRIMARY KEY REFERENCES agent_mapper.canonical_columns(canonical_id),
    rule_version varchar(40) NOT NULL,
    description nvarchar(1000) NOT NULL,
    rules_json nvarchar(max) NOT NULL CHECK(ISJSON(rules_json)=1)
);
ALTER TABLE agent_mapper.source_files ADD
    output_schema_id varchar(80) NULL REFERENCES agent_mapper.output_schemas(output_schema_id),
    is_demo bit NOT NULL DEFAULT 0,
    demo_suite varchar(80) NULL,
    archived bit NOT NULL DEFAULT 0;
ALTER TABLE agent_mapper.tier3_mapping_staging ADD
    output_schema_id varchar(80) NULL REFERENCES agent_mapper.output_schemas(output_schema_id),
    demo_suite varchar(80) NULL,
    archived bit NOT NULL DEFAULT 0;
ALTER TABLE agent_mapper.tier3_mapping_registry ADD
    output_schema_id varchar(80) NULL REFERENCES agent_mapper.output_schemas(output_schema_id),
    demo_suite varchar(80) NULL;
CREATE INDEX IX_source_schema_visibility ON agent_mapper.source_files(archived,output_schema_id,created_at);
CREATE INDEX IX_registry_output_scope ON agent_mapper.tier3_mapping_registry(active,output_schema_id);

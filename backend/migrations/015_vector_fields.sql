ALTER TABLE agent_mapper.canonical_columns ADD
    field_type varchar(6) NOT NULL CONSTRAINT DF_canonical_field_type DEFAULT 'scalar',
    vector_target_template nvarchar(120) NULL;
EXEC(N'ALTER TABLE agent_mapper.canonical_columns ADD CONSTRAINT CK_canonical_field_type
    CHECK ((field_type=''scalar'' AND vector_target_template IS NULL)
        OR (field_type=''vector'' AND vector_target_template IS NOT NULL));');
ALTER TABLE agent_mapper.lob_targets ADD
    vector_canonical_id varchar(80) NULL
        REFERENCES agent_mapper.canonical_columns(canonical_id),
    vector_occurrence bigint NULL;
EXEC(N'ALTER TABLE agent_mapper.lob_targets ADD CONSTRAINT CK_vector_instance
    CHECK ((vector_canonical_id IS NULL AND vector_occurrence IS NULL)
        OR (vector_canonical_id IS NOT NULL AND vector_occurrence IS NOT NULL AND vector_occurrence>0));');
EXEC(N'CREATE UNIQUE INDEX UQ_vector_occurrence ON agent_mapper.lob_targets
    (vector_canonical_id,vector_occurrence) WHERE vector_canonical_id IS NOT NULL;');

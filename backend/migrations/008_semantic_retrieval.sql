CREATE TABLE agent_mapper.semantic_index_versions (
    semantic_index_version_id uniqueidentifier NOT NULL PRIMARY KEY,
    catalogue_version_id uniqueidentifier NOT NULL REFERENCES agent_mapper.catalogue_versions(catalogue_version_id),
    embedding_model_name nvarchar(200) NOT NULL,
    embedding_model_revision nvarchar(200) NOT NULL,
    embedding_dimension int NOT NULL CHECK(embedding_dimension BETWEEN 1 AND 4096),
    document_template_version varchar(20) NOT NULL,
    query_instruction_version varchar(20) NOT NULL,
    status varchar(16) NOT NULL CHECK(status IN ('building','ready','stale','failed')),
    status_detail nvarchar(300) NULL,
    canonical_count int NOT NULL DEFAULT 0 CHECK(canonical_count>=0),
    index_hash char(64) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    completed_at datetime2 NULL
);
CREATE INDEX IX_semantic_catalogue_status ON agent_mapper.semantic_index_versions(catalogue_version_id,status);
CREATE INDEX IX_semantic_hash ON agent_mapper.semantic_index_versions(index_hash,status);
CREATE TABLE agent_mapper.canonical_embeddings (
    canonical_embedding_id uniqueidentifier NOT NULL PRIMARY KEY,
    semantic_index_version_id uniqueidentifier NOT NULL REFERENCES agent_mapper.semantic_index_versions(semantic_index_version_id),
    canonical_id varchar(80) NOT NULL REFERENCES agent_mapper.canonical_columns(canonical_id),
    content_hash char(64) NOT NULL,
    embedding_vector varbinary(max) NOT NULL,
    embedding_dimension int NOT NULL CHECK(embedding_dimension BETWEEN 1 AND 4096),
    embedding_dtype varchar(12) NOT NULL CHECK(embedding_dtype='float32'),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_semantic_canonical UNIQUE(semantic_index_version_id,canonical_id),
    CONSTRAINT CK_semantic_vector_size CHECK(DATALENGTH(embedding_vector)=embedding_dimension*4)
);
EXEC(N'CREATE TRIGGER agent_mapper.semantic_catalogue_stale ON agent_mapper.catalogue_versions
AFTER INSERT AS
UPDATE agent_mapper.semantic_index_versions SET status=''stale'',
    status_detail=N''Catalogue changed; rebuild the semantic index.''
WHERE status IN (''ready'',''building'') AND catalogue_version_id NOT IN
    (SELECT catalogue_version_id FROM inserted);');

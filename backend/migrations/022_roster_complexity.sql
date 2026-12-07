CREATE TABLE agent_mapper.roster_header_layout_versions (
    scope_hash char(64) NOT NULL,
    header_version int NOT NULL CHECK (header_version > 0),
    layout_hash char(32) NOT NULL,
    header_json nvarchar(max) NOT NULL CHECK (ISJSON(header_json) = 1),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_roster_header_layout_versions PRIMARY KEY (scope_hash, header_version)
);

CREATE TABLE agent_mapper.roster_complexity_runs (
    source_file_id uniqueidentifier NOT NULL CONSTRAINT PK_roster_complexity_runs PRIMARY KEY
        REFERENCES agent_mapper.source_files(source_file_id),
    split_id uniqueidentifier NOT NULL REFERENCES agent_mapper.roster_file_splits(split_id),
    complexity varchar(7) NOT NULL CHECK (complexity IN ('SIMPLE', 'MEDIUM', 'COMPLEX')),
    state varchar(6) NOT NULL CHECK (state IN ('ready', 'held', 'failed')),
    split_storage_token varchar(80) NOT NULL,
    transformed_storage_token varchar(80) NULL,
    scope_hash char(64) NULL,
    header_version int NULL,
    result_json nvarchar(max) NOT NULL CHECK (ISJSON(result_json) = 1),
    started_at datetime2 NOT NULL,
    finished_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT FK_roster_complexity_layout FOREIGN KEY (scope_hash, header_version)
        REFERENCES agent_mapper.roster_header_layout_versions(scope_hash, header_version)
);
CREATE INDEX IX_roster_complexity_split ON agent_mapper.roster_complexity_runs(split_id);

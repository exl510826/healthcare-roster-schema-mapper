CREATE TABLE agent_mapper.roster_file_splits (
    split_id uniqueidentifier NOT NULL CONSTRAINT PK_roster_file_splits PRIMARY KEY,
    original_filename nvarchar(255) NOT NULL,
    original_storage_token varchar(80) NOT NULL,
    original_sha256 char(64) NOT NULL,
    manifest_json nvarchar(max) NOT NULL CHECK (ISJSON(manifest_json) = 1),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);

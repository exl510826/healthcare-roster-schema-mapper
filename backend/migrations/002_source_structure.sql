CREATE TABLE agent_mapper.source_files (
    source_file_id uniqueidentifier NOT NULL CONSTRAINT PK_source_files PRIMARY KEY,
    original_filename nvarchar(255) NOT NULL,
    stored_filename varchar(80) NOT NULL CONSTRAINT UQ_source_file_storage UNIQUE,
    file_hash char(64) NOT NULL,
    file_type varchar(4) NOT NULL CHECK (file_type IN ('xlsx','csv')),
    file_size_bytes bigint NOT NULL CHECK (file_size_bytes > 0),
    status varchar(16) NOT NULL CHECK (status IN ('uploaded','parsed','error')),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
CREATE INDEX IX_source_files_hash ON agent_mapper.source_files(file_hash);

CREATE TABLE agent_mapper.source_sheets (
    source_sheet_id uniqueidentifier NOT NULL CONSTRAINT PK_source_sheets PRIMARY KEY,
    source_file_id uniqueidentifier NOT NULL,
    sheet_name nvarchar(128) NOT NULL,
    sheet_index int NOT NULL CHECK (sheet_index >= 0),
    selected_header_row int NULL CHECK (selected_header_row >= 0),
    header_detection_status varchar(16) NULL
        CHECK (header_detection_status IN ('confident','ambiguous','no_candidate')),
    is_selected bit NOT NULL DEFAULT 0,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT FK_source_sheets_file FOREIGN KEY (source_file_id)
        REFERENCES agent_mapper.source_files(source_file_id),
    CONSTRAINT UQ_source_sheets_position UNIQUE (source_file_id, sheet_index)
);
CREATE UNIQUE INDEX IX_source_sheets_selected ON agent_mapper.source_sheets(source_file_id)
    WHERE is_selected = 1;

CREATE TABLE agent_mapper.source_headers (
    source_header_id uniqueidentifier NOT NULL CONSTRAINT PK_source_headers PRIMARY KEY,
    source_sheet_id uniqueidentifier NOT NULL,
    column_index int NOT NULL CHECK (column_index >= 0),
    column_letter varchar(8) NOT NULL,
    raw_header nvarchar(max) NOT NULL,
    normalized_header nvarchar(max) NOT NULL,
    inferred_data_type varchar(16) NOT NULL CHECK (inferred_data_type IN
        ('string','integer','decimal','date','datetime','boolean','unknown')),
    sample_values_json nvarchar(max) NOT NULL CHECK (ISJSON(sample_values_json) = 1),
    neighbor_headers_json nvarchar(max) NOT NULL CHECK (ISJSON(neighbor_headers_json) = 1),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT FK_source_headers_sheet FOREIGN KEY (source_sheet_id)
        REFERENCES agent_mapper.source_sheets(source_sheet_id),
    CONSTRAINT UQ_source_headers_position UNIQUE (source_sheet_id, column_index)
);

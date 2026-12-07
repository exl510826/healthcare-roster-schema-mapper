CREATE TABLE agent_mapper.split_sheet_pipeline (
    source_sheet_id uniqueidentifier NOT NULL CONSTRAINT PK_split_sheet_pipeline PRIMARY KEY
        REFERENCES agent_mapper.source_sheets(source_sheet_id),
    split_id uniqueidentifier NOT NULL REFERENCES agent_mapper.roster_file_splits(split_id),
    header_state varchar(16) NOT NULL DEFAULT 'pending'
        CHECK (header_state IN ('pending','detected','review','failed')),
    suggested_row int NULL CHECK (suggested_row >= 0),
    message nvarchar(250) NULL
);
CREATE INDEX IX_split_sheet_pipeline_split ON agent_mapper.split_sheet_pipeline(split_id);

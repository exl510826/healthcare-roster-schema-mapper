CREATE TABLE agent_mapper.mapping_decisions (
    mapping_decision_id uniqueidentifier NOT NULL CONSTRAINT PK_mapping_decisions PRIMARY KEY,
    source_header_id uniqueidentifier NOT NULL CONSTRAINT UQ_mapping_source_header UNIQUE,
    standardized_col_id varchar(80) NULL,
    lob_target_id varchar(80) NULL,
    tier_used varchar(16) NOT NULL CONSTRAINT CK_mapping_manual CHECK (tier_used='manual'),
    reasoning_summary nvarchar(200) NOT NULL,
    status varchar(16) NOT NULL CHECK (status IN ('draft','approved','rejected','no_mapping')),
    confidence float NULL CONSTRAINT CK_mapping_no_confidence CHECK (confidence IS NULL),
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    reviewed_at datetime2 NULL,
    CONSTRAINT FK_mapping_source_header FOREIGN KEY (source_header_id)
        REFERENCES agent_mapper.source_headers(source_header_id),
    CONSTRAINT FK_mapping_canonical FOREIGN KEY (standardized_col_id)
        REFERENCES agent_mapper.canonical_columns(canonical_id),
    CONSTRAINT FK_mapping_lob FOREIGN KEY (lob_target_id)
        REFERENCES agent_mapper.lob_targets(lob_target_id),
    CONSTRAINT CK_mapping_selection CHECK (
        (status='no_mapping' AND standardized_col_id IS NULL AND lob_target_id IS NULL)
        OR (status IN ('draft','approved','rejected') AND standardized_col_id IS NOT NULL
            AND lob_target_id IS NOT NULL)
    ),
    CONSTRAINT CK_mapping_approved_review CHECK (status<>'approved' OR reviewed_at IS NOT NULL)
);
CREATE INDEX IX_mapping_canonical ON agent_mapper.mapping_decisions(standardized_col_id);
CREATE INDEX IX_mapping_lob ON agent_mapper.mapping_decisions(lob_target_id);

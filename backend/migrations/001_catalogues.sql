CREATE TABLE agent_mapper.canonical_columns (
    canonical_id varchar(80) NOT NULL CONSTRAINT PK_agent_mapper_canonical PRIMARY KEY,
    canonical_name nvarchar(120) NOT NULL,
    description nvarchar(1000) NOT NULL,
    domain nvarchar(80) NOT NULL,
    data_type varchar(40) NOT NULL,
    active bit NOT NULL DEFAULT 1,
    is_synthetic bit NOT NULL DEFAULT 0,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);

CREATE TABLE agent_mapper.lob_targets (
    lob_target_id varchar(80) NOT NULL CONSTRAINT PK_agent_mapper_lob PRIMARY KEY,
    lob_target_name nvarchar(120) NOT NULL,
    lob nvarchar(80) NOT NULL,
    entity nvarchar(80) NULL,
    state nvarchar(80) NULL,
    active bit NOT NULL DEFAULT 1,
    is_synthetic bit NOT NULL DEFAULT 0,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);

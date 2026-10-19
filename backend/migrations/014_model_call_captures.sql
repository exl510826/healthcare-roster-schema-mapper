-- Actual bounded model requests and visible answer fields, separate from polling rows.
-- No historical backfill and no existing business record changes.
CREATE TABLE agent_mapper.model_call_captures (
    request_id char(64) NOT NULL PRIMARY KEY,
    run_id uniqueidentifier NOT NULL REFERENCES agent_mapper.sheet_mapping_runs(run_id),
    provider varchar(8) NOT NULL CHECK(provider IN ('jev','qwen')),
    attempt int NOT NULL CHECK(attempt>=1),
    status varchar(32) NOT NULL,
    header_ids_json nvarchar(max) NOT NULL CHECK(ISJSON(header_ids_json)=1),
    request_json nvarchar(max) NOT NULL CHECK(ISJSON(request_json)=1),
    response_json nvarchar(max) NULL CHECK(response_json IS NULL OR ISJSON(response_json)=1),
    timeout_seconds float NOT NULL,
    latency_ms float NULL,
    started_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    completed_at datetime2 NULL
);
CREATE INDEX IX_model_calls_run ON agent_mapper.model_call_captures(run_id,provider,started_at);
EXEC(N'CREATE TRIGGER agent_mapper.model_call_captures_immutable
ON agent_mapper.model_call_captures AFTER UPDATE, DELETE AS
IF EXISTS(SELECT 1 FROM deleted WHERE completed_at IS NOT NULL)
THROW 51024, ''Completed model call captures are immutable.'', 1;');

-- User-approved clarification: one explicit default, optional allowed alternatives.
ALTER TABLE agent_mapper.canonical_columns ADD default_lob_target_id varchar(80) NULL
    CONSTRAINT FK_canonical_default_lob REFERENCES agent_mapper.lob_targets(lob_target_id);
EXEC(N'UPDATE c SET default_lob_target_id=p.lob_target_id
FROM agent_mapper.canonical_columns c JOIN
 (SELECT p.canonical_id,MIN(p.lob_target_id) lob_target_id
  FROM agent_mapper.canonical_lob_applicability p JOIN agent_mapper.lob_targets l
   ON l.lob_target_id=p.lob_target_id AND l.active=1
  WHERE p.active=1 GROUP BY p.canonical_id HAVING COUNT(*)=1) p
 ON p.canonical_id=c.canonical_id;');
EXEC(N'UPDATE agent_mapper.canonical_columns SET default_lob_target_id=''synthetic.demographics''
WHERE canonical_id IN (''synthetic.member_id'',''synthetic.member_first_name'',
''synthetic.member_last_name'',''synthetic.member_date_of_birth'',''synthetic.provider_npi'')
AND EXISTS(SELECT 1 FROM agent_mapper.lob_targets
 WHERE lob_target_id=''synthetic.demographics'' AND active=1);');
ALTER TABLE agent_mapper.mapping_decisions DROP CONSTRAINT CK_mapping_tiers;
ALTER TABLE agent_mapper.mapping_decisions ADD CONSTRAINT CK_mapping_tiers
    CHECK(tier_used IN ('manual','tier_0','tier_1','tier_2','tier_3','jev','slm'));
ALTER TABLE agent_mapper.tier3_mapping_staging ADD
    decision_source varchar(8) NULL CHECK(decision_source IN ('jev','qwen')),
    semantic_index_version_id uniqueidentifier NULL
        REFERENCES agent_mapper.semantic_index_versions(semantic_index_version_id),
    candidate_rank int NULL CHECK(candidate_rank BETWEEN 1 AND 10),
    jev_model nvarchar(120) NULL,
    jev_probability float NULL CHECK(jev_probability BETWEEN 0 AND 1),
    jev_runner_up_probability float NULL CHECK(jev_runner_up_probability BETWEEN 0 AND 1),
    prompt_version varchar(20) NULL,
    input_hash char(64) NULL,
    discovery_key char(64) NULL,
    occurrence_count int NOT NULL DEFAULT 1 CHECK(occurrence_count>0),
    first_seen_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    last_seen_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    provenance_json nvarchar(max) NULL CHECK(provenance_json IS NULL OR ISJSON(provenance_json)=1);
EXEC(N'CREATE UNIQUE INDEX UQ_pending_ai_discovery ON agent_mapper.tier3_mapping_staging(discovery_key)
 WHERE review_status=''pending'' AND discovery_key IS NOT NULL;');

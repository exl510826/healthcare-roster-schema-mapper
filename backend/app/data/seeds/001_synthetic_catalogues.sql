-- Development fixtures only. Stable synthetic IDs never overwrite existing catalogue entries.
INSERT INTO agent_mapper.canonical_columns
    (canonical_id, canonical_name, description, domain, data_type, is_synthetic)
SELECT seed.* FROM (VALUES
    ('synthetic.member_id', N'MEMBER_ID', N'Synthetic member identifier for development.', N'Demographics', 'string', 1),
    ('synthetic.member_first_name', N'MEMBER_FIRST_NAME', N'Synthetic member given-name concept.', N'Demographics', 'string', 1),
    ('synthetic.member_last_name', N'MEMBER_LAST_NAME', N'Synthetic member family-name concept.', N'Demographics', 'string', 1),
    ('synthetic.member_date_of_birth', N'MEMBER_DATE_OF_BIRTH', N'Synthetic member birth-date concept.', N'Demographics', 'date', 1),
    ('synthetic.provider_npi', N'PROVIDER_NPI', N'Synthetic provider identifier concept; no validation rules yet.', N'Provider', 'string', 1)
) AS seed(canonical_id, canonical_name, description, domain, data_type, is_synthetic)
WHERE NOT EXISTS (
    SELECT 1 FROM agent_mapper.canonical_columns existing
    WHERE existing.canonical_id = seed.canonical_id
);

IF NOT EXISTS (SELECT 1 FROM agent_mapper.lob_targets WHERE lob_target_id = 'synthetic.demographics')
INSERT INTO agent_mapper.lob_targets
    (lob_target_id, lob_target_name, lob, entity, state, is_synthetic)
VALUES ('synthetic.demographics', N'Demographics', N'Demographics', NULL, NULL, 1);

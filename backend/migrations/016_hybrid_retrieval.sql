-- Applied transactionally by app.semantic.meanings.apply_meanings after V1/V2 exist.
-- No uploaded files, decisions or memory are seeded.
IF OBJECT_ID(N'agent_mapper.canonical_columns', N'U') IS NULL
    THROW 51001, 'Catalogue required before hybrid retrieval meanings.', 1;

-- Versioned business catalogue update, applied in this transaction by
-- app.output_schema.v2_amendments.apply_v2_amendments after V2 is initialized.
-- No source files, decisions, approved memory or test fixtures are inserted.
IF OBJECT_ID(N'agent_mapper.canonical_columns', N'U') IS NULL
    THROW 51001, 'Catalogue required before Medicaid V2 amendments.', 1;

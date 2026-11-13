-- Forward-only V2 service/practice address meanings and aliases, kept distinct
-- from the new billing address fields. Applied transactionally by the migration hook.
IF OBJECT_ID(N'agent_mapper.canonical_columns', N'U') IS NULL
    THROW 51001, 'Catalogue required before Medicaid V2 address context.', 1;

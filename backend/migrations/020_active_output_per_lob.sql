-- Keep one active output version per line of business.
DROP INDEX UQ_single_active_output_schema ON agent_mapper.output_schemas;
CREATE UNIQUE INDEX UQ_active_output_schema_per_lob ON agent_mapper.output_schemas(source_lob)
    WHERE active=1;

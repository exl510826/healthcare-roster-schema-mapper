"""Queries are intentionally read-only and limited to application-owned tables."""


def check_database(connection) -> None:
    connection.execute("SELECT 1").fetchone()


def fetch_rows(connection, sql: str) -> list[dict]:
    cursor = connection.execute(sql)
    fields = [column[0] for column in cursor.description]
    return [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]


def fetch_active_canonical_columns(connection) -> list[dict]:
    return fetch_rows(
        connection,
        """
        SELECT canonical_id, canonical_name, description, domain, data_type,
               field_type,vector_target_template,
               active, is_synthetic, created_at, updated_at
        FROM agent_mapper.canonical_columns WHERE active = 1 ORDER BY canonical_name
    """,
    )


def fetch_active_lob_targets(connection) -> list[dict]:
    return fetch_rows(
        connection,
        """
        SELECT lob_target_id, lob_target_name, lob, entity, state,
               output_schema_id,ordinal_position,output_data_type,vector_canonical_id,vector_occurrence,
               active, is_synthetic, created_at, updated_at
        FROM agent_mapper.lob_targets WHERE active = 1 ORDER BY lob_target_name
    """,
    )

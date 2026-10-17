def row_dict(cursor, row) -> dict:
    return dict(zip([column[0] for column in cursor.description], row, strict=True))


def list_source_files(connection) -> list[dict]:
    cursor = connection.execute("""
        SELECT TOP (50) source_file_id, original_filename, file_type, status, created_at
        FROM agent_mapper.source_files WHERE archived=0 ORDER BY created_at DESC, source_file_id
    """)
    fields = [column[0] for column in cursor.description]
    return [
        {**dict(zip(fields, row, strict=True)), "source_file_id": str(row[0]).lower()}
        for row in cursor.fetchall()
    ]


def get_source_file(connection, file_id: str) -> dict | None:
    cursor = connection.execute(
        "SELECT * FROM agent_mapper.source_files WHERE source_file_id = ?",
        file_id,
    )
    row = cursor.fetchone()
    if row is None:
        return None
    result = row_dict(cursor, row)
    result["source_file_id"] = str(result["source_file_id"]).lower()
    result["source_lob"] = result.get("lob")
    if result.get("output_schema_id"):
        row = connection.execute(
            "SELECT version,schema_name FROM agent_mapper.output_schemas WHERE output_schema_id=?",
            result["output_schema_id"],
        ).fetchone()
        result["output_schema_version"] = row[0] if row else None
        result["output_schema_name"] = row[1] if row else None
    cursor = connection.execute(
        "SELECT * FROM agent_mapper.source_sheets WHERE source_file_id = ? ORDER BY sheet_index",
        file_id,
    )
    fields = [column[0] for column in cursor.description]
    result["sheets"] = [
        {
            **dict(zip(fields, row, strict=True)),
            "source_sheet_id": str(row[0]).lower(),
            "source_file_id": file_id,
        }
        for row in cursor.fetchall()
    ]
    return result


def insert_source_file(connection, metadata: dict) -> dict:
    from app.memory.filename_context import parse_source_filename

    try:
        connection.execute("SET XACT_ABORT ON;")
        connection.execute(
            """
            INSERT INTO agent_mapper.source_files
                (source_file_id, original_filename, stored_filename, file_hash,
                 file_type, file_size_bytes, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            metadata["source_file_id"],
            metadata["original_filename"],
            metadata["stored_filename"],
            metadata["file_hash"],
            metadata["file_type"],
            metadata["file_size_bytes"],
            "uploaded",
        )
        context = parse_source_filename(metadata["original_filename"])
        from app.output_schema.catalogue import DEMO_SUITE, verified_demo_fixture

        if verified_demo_fixture(metadata["original_filename"], metadata["file_hash"]):
            connection.execute(
                "UPDATE agent_mapper.source_files SET is_demo=1,demo_suite=? "
                "WHERE source_file_id=?",
                DEMO_SUITE,
                metadata["source_file_id"],
            )
        schema_id = metadata.get("output_schema_id")
        if schema_id:
            schema = connection.execute(
                "SELECT source_lob,output_schema_id FROM agent_mapper.output_schemas "
                "WHERE output_schema_id=? AND active=1",
                schema_id,
            ).fetchone()
            if not schema:
                raise ValueError("Choose an active output schema.")
            if context.get("lob") and context["lob"] != schema[0]:
                raise ValueError(
                    "The source filename LOB conflicts with the selected output schema."
                )
            context["lob"] = schema[0]
            schema_id = schema[1]
        connection.execute(
            "UPDATE agent_mapper.source_files SET output_schema_id=? WHERE source_file_id=?",
            schema_id,
            metadata["source_file_id"],
        )
        connection.execute(
            "UPDATE agent_mapper.source_files SET lob=?,state=?,roster_id=?,provider_name=?,"
            "source_datetime=?,filename_parse_status=? WHERE source_file_id=?",
            *(
                context[field]
                for field in (
                    "lob",
                    "state",
                    "roster_id",
                    "provider_name",
                    "source_datetime",
                    "filename_parse_status",
                )
            ),
            metadata["source_file_id"],
        )
        for sheet in metadata["sheets"]:
            connection.execute(
                """
                INSERT INTO agent_mapper.source_sheets
                    (source_sheet_id, source_file_id, sheet_name, sheet_index)
                VALUES (?, ?, ?, ?)
            """,
                sheet["source_sheet_id"],
                metadata["source_file_id"],
                sheet["sheet_name"],
                sheet["sheet_index"],
            )
        result = get_source_file(connection, metadata["source_file_id"])
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise

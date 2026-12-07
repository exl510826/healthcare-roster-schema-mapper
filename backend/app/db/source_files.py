def row_dict(cursor, row) -> dict:
    return dict(zip([column[0] for column in cursor.description], row, strict=True))


SOURCE_HEADER_STATS = """OUTER APPLY (
    SELECT COUNT(*) AS header_count,MIN(extraction_revision) AS min_header_revision,
        MAX(extraction_revision) AS max_header_revision,
        SUM(CASE WHEN LEN(LTRIM(RTRIM(raw_header)))>0 THEN 1 ELSE 0 END) AS named_header_count
    FROM agent_mapper.source_headers WHERE source_sheet_id=s.source_sheet_id AND active=1
) h"""

ROSTER_ID_FILTER = """(?='' OR CASE WHEN ?=1
    THEN CASE WHEN LOWER(f.roster_id)=LOWER(?) THEN 1 ELSE 0 END
    ELSE CHARINDEX(LOWER(?),LOWER(f.roster_id)) END > 0)"""


def list_source_files(
    connection,
    output_schema_id=None,
    offset=0,
    limit=50,
    *,
    include_sheets=False,
    roster_id="",
    roster_id_exact=False,
) -> list[dict]:
    cursor = connection.execute(
        f"""
        SELECT source_file_id, original_filename, file_type, status, created_at,
            output_schema_id,lob AS source_lob,roster_id
        FROM agent_mapper.source_files f WHERE archived=0
        AND (? IS NULL OR COALESCE(output_schema_id,'')=?)
        AND {ROSTER_ID_FILTER}
        ORDER BY created_at DESC, source_file_id OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
    """,
        output_schema_id,
        output_schema_id,
        roster_id,
        int(roster_id_exact),
        roster_id,
        roster_id,
        offset,
        limit,
    )
    fields = [column[0] for column in cursor.description]
    files = [
        {**dict(zip(fields, row, strict=True)), "source_file_id": str(row[0]).lower()}
        for row in cursor.fetchall()
    ]
    if files:
        sheets = extraction_sheets(connection, [file["source_file_id"] for file in files])
        from app.services.extraction_state import project_extraction

        by_file = {}
        for sheet in sheets:
            by_file.setdefault(sheet["source_file_id"], []).append(sheet)
        for file in files:
            file_sheets = by_file.get(file["source_file_id"], [])
            file["extraction"] = project_extraction(file, file_sheets)
            if include_sheets:
                file["sheets"] = file_sheets
    return files


def extraction_sheets(connection, identifiers):
    placeholders = ",".join("?" for _ in identifiers)
    cursor = connection.execute(
        "SELECT s.*,h.header_count,h.min_header_revision,h.max_header_revision,"
        "h.named_header_count FROM agent_mapper.source_sheets s "
        f"{SOURCE_HEADER_STATS} "
        f"WHERE s.source_file_id IN ({placeholders}) ORDER BY s.sheet_index",
        *identifiers,
    )
    fields = [column[0] for column in cursor.description]
    return [
        {
            **dict(zip(fields, row, strict=True)),
            "source_sheet_id": str(row[0]).lower(),
            "source_file_id": str(row[1]).lower(),
        }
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
    result["sheets"] = extraction_sheets(connection, [file_id])
    from app.services.extraction_state import project_extraction

    result["extraction"] = project_extraction(result, result["sheets"])
    return result


def insert_source_file(connection, metadata: dict, *, commit=True) -> dict:
    from app.memory.filename_context import parse_source_filename
    from app.output_schema.catalogue import USABLE_OUTPUT_FORMAT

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
        context = {
            **parse_source_filename(metadata["original_filename"]),
            **metadata.get("filename_context", {}),
        }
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
                "SELECT source_lob,output_schema_id FROM agent_mapper.output_schemas s "
                f"WHERE output_schema_id=? AND active=1 AND {USABLE_OUTPUT_FORMAT}",
                schema_id,
            ).fetchone()
            if not schema:
                raise ValueError(
                    "Choose an active output format with at least one standard column."
                )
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
        from app.services.header_reuse import reuse_confirmed_headers

        reuse_confirmed_headers(connection, metadata["source_file_id"])
        result = get_source_file(connection, metadata["source_file_id"])
        if commit:
            connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise

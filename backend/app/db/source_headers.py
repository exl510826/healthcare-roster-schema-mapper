import json
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException

from app.db.audit import append_event


def get_source_headers(connection, sheet_id: str) -> list[dict]:
    cursor = connection.execute(
        """
        SELECT source_header_id, source_sheet_id, column_index, column_letter, raw_header,
               normalized_header, inferred_data_type, sample_values_json, neighbor_headers_json,
               created_at, updated_at, extraction_revision, active, superseded_at
        FROM agent_mapper.source_headers WHERE source_sheet_id = ? AND active=1
        ORDER BY column_index
    """,
        sheet_id,
    )
    fields = [column[0] for column in cursor.description]
    records = [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]
    return [
        {
            **{
                key: value
                for key, value in row.items()
                if key not in {"sample_values_json", "neighbor_headers_json"}
            },
            "source_header_id": str(row["source_header_id"]).lower(),
            "source_sheet_id": str(row["source_sheet_id"]).lower(),
            "sample_values": json.loads(row["sample_values_json"]),
            "neighbor_headers": json.loads(row["neighbor_headers_json"]),
        }
        for row in records
    ]


def replace_source_headers(
    connection,
    file_id: str,
    sheet_id: str,
    header_row: int,
    detection_status: str,
    headers: list[dict],
    discard_mappings: bool = False,
    expected_revision: int | None = None,
    commit: bool = True,
) -> list[dict]:
    from app.db.memory import fingerprint_revision, lock_memory

    try:
        connection.execute("SET XACT_ABORT ON;")
        lock_memory(connection)
        # Serialize changes to the active extraction of this file.
        connection.execute(
            "SELECT source_file_id FROM agent_mapper.source_files WITH (UPDLOCK, HOLDLOCK) "
            "WHERE source_file_id = ?",
            file_id,
        ).fetchone()
        cursor = connection.execute(
            "SELECT selected_header_row,current_extraction_revision "
            "FROM agent_mapper.source_sheets WHERE source_sheet_id=?",
            sheet_id,
        )
        old = cursor.fetchone()
        before = {"selected_header_row": old[0], "current_extraction_revision": old[1]}
        if expected_revision is not None and expected_revision != old[1]:
            raise HTTPException(
                409, "Extraction changed. Reload the saved headers before retrying."
            )
        existing = connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.mapping_decisions d "
            "JOIN agent_mapper.source_headers h ON h.source_header_id=d.source_header_id "
            "WHERE h.source_sheet_id=? AND h.active=1",
            sheet_id,
        ).fetchone()[0]
        existing += connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.sheet_mapping_runs "
            "WHERE source_sheet_id=? AND extraction_revision=?",
            sheet_id,
            old[1],
        ).fetchone()[0]
        if existing and not discard_mappings:
            raise HTTPException(
                409,
                "Re-extraction preserves saved mappings in history. "
                "Confirm before creating a new extraction revision.",
            )
        previous_count = connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.source_headers WHERE source_sheet_id=? AND active=1",
            sheet_id,
        ).fetchone()[0]
        revision = before["current_extraction_revision"] + 1
        connection.execute(
            "UPDATE agent_mapper.source_headers SET active=0, "
            "superseded_at=SYSUTCDATETIME() WHERE source_sheet_id=? AND active=1",
            sheet_id,
        )
        connection.execute(
            "UPDATE agent_mapper.source_sheets SET is_selected=0 WHERE source_file_id=?", file_id
        )
        connection.execute(
            "UPDATE agent_mapper.source_sheets SET current_extraction_revision=? "
            "WHERE source_sheet_id=?",
            revision,
            sheet_id,
        )
        connection.execute(
            """
            UPDATE agent_mapper.source_sheets SET is_selected=1, selected_header_row=?,
                header_detection_status=?, updated_at=SYSUTCDATETIME()
            WHERE source_sheet_id=? AND source_file_id=?
        """,
            header_row,
            detection_status,
            sheet_id,
            file_id,
        )
        for header in headers:
            connection.execute(
                """
                INSERT INTO agent_mapper.source_headers
                    (source_header_id, source_sheet_id, column_index, column_letter,
                     raw_header, normalized_header, inferred_data_type,
                     sample_values_json, neighbor_headers_json,extraction_revision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                str(
                    uuid5(UUID(sheet_id), f"extraction:{revision}:column:{header['column_index']}")
                ),
                sheet_id,
                header["column_index"],
                header["column_letter"],
                header["raw_header"],
                header["normalized_header"],
                header["inferred_data_type"],
                json.dumps(header["sample_values"], ensure_ascii=False),
                json.dumps(header["neighbor_headers"], ensure_ascii=False),
                revision,
            )
        connection.execute(
            "UPDATE agent_mapper.source_files SET status='parsed', updated_at=SYSUTCDATETIME() "
            "WHERE source_file_id=?",
            file_id,
        )
        if before["current_extraction_revision"] > 0:
            append_event(
                connection,
                str(uuid4()),
                "source_sheet",
                sheet_id,
                "source_sheet_reextracted",
                before,
                {"selected_header_row": header_row, "current_extraction_revision": revision},
                {"previous_header_count": previous_count, "new_header_count": len(headers)},
            )
        fingerprint_revision(connection, sheet_id, revision)
        result = get_source_headers(connection, sheet_id)
        if commit:
            connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise

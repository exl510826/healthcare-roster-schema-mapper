import json

from fastapi import HTTPException

from app.complexity.layout import describe_layout, header_document, scope_hash


def save_run(connection, split_id, file, item, run, context):
    result = {**run["result"], "transformed": run["transformed"] is not None}
    scope, version = None, None
    layouts = run["layouts"]
    if layouts:
        scope = scope_hash(context, item["change_type"], file["original_filename"])
        # The SQL transaction protects version assignment, including the first insert.
        previous = connection.execute(
            "SELECT TOP (1) header_version, layout_hash "
            "FROM agent_mapper.roster_header_layout_versions WITH (UPDLOCK,HOLDLOCK) "
            "WHERE scope_hash=? ORDER BY header_version DESC",
            scope,
        ).fetchone()
        layout = describe_layout(layouts, tuple(previous) if previous else None)
        version = layout["header_version"]
        if layout["header_version_status"] == "NEW":
            document = header_document(
                layout,
                layouts,
                {
                    "roster_id": context.get("roster_id"),
                    "sheet_type": item["change_type"],
                    "file_name": file["original_filename"],
                    "organization": context["roster_name"],
                    "state": context.get("state"),
                    "file_size": file["file_size_bytes"],
                    "creation_date": run["started"].isoformat() + "Z",
                    "detection_method": "FIRST_ROW_LAYOUT",
                },
            )
            connection.execute(
                "INSERT INTO agent_mapper.roster_header_layout_versions "
                "(scope_hash, header_version, layout_hash, header_json) VALUES (?, ?, ?, ?)",
                scope,
                version,
                layout["hash_key"],
                json.dumps(document, indent=2),
            )
        result.update({key: value for key, value in layout.items() if key != "column_names"})
    connection.execute(
        "INSERT INTO agent_mapper.roster_complexity_runs "
        "(source_file_id, split_id, complexity, state, split_storage_token, "
        "transformed_storage_token, scope_hash, header_version, result_json, started_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        file["source_file_id"],
        split_id,
        result["complexity"],
        result["state"],
        run["original"],
        run["transformed"],
        scope,
        version,
        json.dumps(result),
        run["started"],
    )
    return result


def get_run(connection, split_id, file_id):
    row = connection.execute(
        "SELECT c.result_json,c.split_storage_token,c.transformed_storage_token,"
        "f.stored_filename,f.original_filename,f.file_type,h.header_json "
        "FROM agent_mapper.roster_complexity_runs c "
        "JOIN agent_mapper.source_files f ON c.source_file_id=f.source_file_id "
        "LEFT JOIN agent_mapper.roster_header_layout_versions h "
        "ON h.scope_hash=c.scope_hash AND h.header_version=c.header_version "
        "WHERE c.split_id=? AND c.source_file_id=? AND f.archived=0",
        split_id,
        file_id,
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Complexity result was not found.")
    result, original, transformed, prepared, filename, file_type, header = row
    return {
        "result": json.loads(result),
        "original": original,
        "transformed": transformed,
        "prepared": prepared,
        "filename": filename,
        "file_type": file_type,
        "header": header,
    }

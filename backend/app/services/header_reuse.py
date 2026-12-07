"""Reuse an explicit header confirmation only for byte-identical workbook/sheet identity."""

import json
from uuid import uuid4

from app.db.audit import append_event
from app.db.catalogue import rows
from app.db.source_files import get_source_file
from app.db.source_headers import replace_source_headers
from app.services.sheet_workflow import encode, ensure_state, inferred_sheet_type


def matching_confirmation(connection, file, sheet):
    matches = rows(
        connection,
        "SELECT hc.confirmation_id,hc.snapshot_json,s.header_detection_status,w.sheet_type,"
        "f.source_file_id FROM agent_mapper.source_files f "
        "JOIN agent_mapper.source_sheets s ON s.source_file_id=f.source_file_id "
        "JOIN agent_mapper.sheet_workflows w ON w.source_sheet_id=s.source_sheet_id "
        "JOIN agent_mapper.header_confirmations hc ON hc.source_sheet_id=s.source_sheet_id "
        "AND hc.extraction_revision=w.confirmed_revision "
        "WHERE f.file_hash=? AND f.file_type=? AND f.original_filename=? "
        "AND f.source_file_id<>? AND f.archived=0 AND f.status='parsed' "
        "AND COALESCE(f.output_schema_id,'')=COALESCE(?,'') "
        "AND hc.confirmed_by<>'roster_pipeline' "
        "AND s.sheet_index=? AND s.sheet_name=? AND w.rejected=0 "
        "AND w.confirmed_revision=s.current_extraction_revision ORDER BY hc.confirmed_at DESC",
        file["file_hash"],
        file["file_type"],
        file["original_filename"],
        file["source_file_id"],
        file.get("output_schema_id") or "",
        sheet["sheet_index"],
        sheet["sheet_name"],
    )
    if not matches:
        return None
    snapshots = [json.loads(m["snapshot_json"]) for m in matches]
    identities = {
        encode(
            {
                "row": s["header_row"],
                "headers": [(h["column_index"], h["raw_header"]) for h in s["headers"]],
            }
        )
        for s in snapshots
    }
    # Multiple reviewer-confirmed interpretations of identical bytes require fresh review.
    if len(identities) != 1 or not snapshots[0]["headers"]:
        return None
    return {**matches[0], "snapshot": snapshots[0]}


def reuse_confirmed_headers(connection, file_id):
    """No commit: upload owns the entire transaction, including file and sheet rows."""
    file = get_source_file(connection, file_id)
    for sheet in file["sheets"]:
        previous = matching_confirmation(connection, file, sheet)
        if not previous:
            continue
        snapshot = previous["snapshot"]
        headers = replace_source_headers(
            connection,
            file_id,
            sheet["source_sheet_id"],
            snapshot["header_row"],
            previous["header_detection_status"] or "confident",
            snapshot["headers"],
            expected_revision=0,
            commit=False,
        )
        source = {
            "source_confirmation_id": str(previous["confirmation_id"]).lower(),
            "source_file_id": str(previous["source_file_id"]).lower(),
        }
        kind = previous["sheet_type"] or inferred_sheet_type(sheet["sheet_name"])
        ensure_state(connection, sheet["source_sheet_id"])
        connection.execute(
            "UPDATE agent_mapper.sheet_workflows SET confirmed_revision=1,sheet_type=?,"
            "state_version=state_version+1,updated_at=SYSUTCDATETIME() WHERE source_sheet_id=?",
            kind,
            sheet["source_sheet_id"],
        )
        confirmation = {
            **snapshot,
            "file_id": file_id,
            "parent_filename": file["original_filename"],
            "sheet_id": sheet["source_sheet_id"],
            "sheet_name": sheet["sheet_name"],
            "revision": 1,
            "headers": headers,
            "reused_from": source,
        }
        connection.execute(
            "INSERT agent_mapper.header_confirmations(confirmation_id,source_sheet_id,"
            "extraction_revision,header_row,snapshot_json,confirmed_by) VALUES(?,?,1,?,?,?)",
            str(uuid4()),
            sheet["source_sheet_id"],
            snapshot["header_row"],
            encode(confirmation),
            "system:confirmed_header_reuse",
        )
        append_event(
            connection,
            str(uuid4()),
            "source_sheet",
            sheet["source_sheet_id"],
            "headers_reused",
            metadata={**source, "extraction_revision": 1},
            actor_type="system",
            actor_id=None,
        )

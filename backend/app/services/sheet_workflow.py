"""Sheet-scoped confirmation, history and deterministic workflow projections."""

import json
import re
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

from app.db.audit import append_event
from app.db.catalogue import rows
from app.db.source_files import get_source_file
from app.db.source_headers import get_source_headers


def encode(value):
    return json.dumps(jsonable_encoder(value), ensure_ascii=True, sort_keys=True)


def sheet_lock(connection, sheet_id):
    connection.execute("SET XACT_ABORT ON")
    connection.execute(
        "DECLARE @r int; EXEC @r=sys.sp_getapplock @Resource=?,@LockMode='Exclusive',"
        "@LockOwner='Transaction',@LockTimeout=10000;"
        "IF @r<0 THROW 51020,'Sheet is busy. Retry.',1;",
        "sheet_workflow:" + sheet_id,
    )


def sheet_context(connection, file_id, sheet_id):
    file = get_source_file(connection, file_id)
    sheet = next(
        (s for s in (file or {}).get("sheets", []) if s["source_sheet_id"] == sheet_id), None
    )
    if not sheet or file.get("archived"):
        raise HTTPException(404, "Active workbook/sheet not found.")
    return file, sheet


def state_for(connection, sheet_id):
    found = rows(
        connection, "SELECT * FROM agent_mapper.sheet_workflows WHERE source_sheet_id=?", sheet_id
    )
    return (
        found[0]
        if found
        else {
            "confirmed_revision": None,
            "rejected": False,
            "rejection_reason": None,
            "sheet_type": None,
            "state_version": 0,
        }
    )


def ensure_state(connection, sheet_id):
    connection.execute(
        "IF NOT EXISTS(SELECT 1 FROM agent_mapper.sheet_workflows WHERE source_sheet_id=?) "
        "INSERT agent_mapper.sheet_workflows(source_sheet_id) VALUES(?)",
        sheet_id,
        sheet_id,
    )


def inferred_sheet_type(name):
    normalized = re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")
    return {
        "DEMOGRAPHICS": "DEMOGRAPHICS",
        "PROVIDER_DEMOGRAPHICS": "DEMOGRAPHICS",
        "DEMOGRAPHICFEED": "DEMOGRAPHICS",
        "ENROLLMENT": "ENROLLMENT",
        "PROVIDER_ENROLLMENT": "ENROLLMENT",
        "LOCATIONS": "LOCATIONS",
        "SERVICE_LOCATIONS": "LOCATIONS",
    }.get(normalized)


def display_filename(file, sheet, kind):
    name = file["original_filename"]
    if len(file["sheets"]) == 1:
        return name
    stem, extension = name.rsplit(".", 1)
    parts = stem.rsplit("_", 1)
    token = re.sub(r"[^A-Z0-9_-]+", "_", (kind or "SHEETTYPE_REQUIRED").upper())
    return (
        f"{parts[0]}_{token}_{parts[1]}.{extension}"
        if len(parts) == 2
        else f"{stem}_{token}.{extension}"
    )


def sheet_card(connection, file, sheet):
    state = state_for(connection, sheet["source_sheet_id"])
    revision = sheet.get("current_extraction_revision", 0)
    valid = bool(
        file.get("status") == "parsed"
        and revision
        and sheet.get("header_count")
        and sheet.get("named_header_count")
        and sheet.get("min_header_revision") == revision
        and sheet.get("max_header_revision") == revision
    )
    saved = bool(valid and state["confirmed_revision"] == revision and not state["rejected"])
    runs = rows(
        connection,
        "SELECT TOP(1) run_id,status,mapping_revision,extraction_revision "
        "FROM agent_mapper.sheet_mapping_runs WHERE source_sheet_id=? "
        "AND extraction_revision=? ORDER BY mapping_revision DESC",
        sheet["source_sheet_id"],
        revision,
    )
    kind = state["sheet_type"] or inferred_sheet_type(sheet["sheet_name"])
    reuse = None
    if saved:
        confirmation = connection.execute(
            "SELECT snapshot_json FROM agent_mapper.header_confirmations "
            "WHERE source_sheet_id=? AND extraction_revision=?",
            sheet["source_sheet_id"],
            revision,
        ).fetchone()
        reuse = json.loads(confirmation[0]).get("reused_from") if confirmation else None
    mapping = None
    if runs:
        from app.services.bulk_mapping import get_run, public_run

        run = public_run(get_run(connection, str(runs[0]["run_id"]).lower()))
        mapping = {
            "run_id": run["run_id"],
            "status": run["status"],
            "mapping_revision": run["mapping_revision"],
            "metrics": run["metrics"],
            "approved_at": run["approved_at"],
        }
    return {
        "source_file_id": file["source_file_id"],
        "source_sheet_id": sheet["source_sheet_id"],
        "parent_filename": file["original_filename"],
        "sheet_name": sheet["sheet_name"],
        "display_filename": display_filename(file, sheet, kind),
        "sheet_type": kind,
        "sheet_type_required": len(file["sheets"]) > 1 and not kind,
        "source_lob": file.get("source_lob"),
        "output_schema_id": file.get("output_schema_id"),
        "header_status": "rejected"
        if state["rejected"]
        else "headers_saved"
        if saved
        else "extracted_unconfirmed"
        if valid
        else "pending",
        "mapping_enabled": saved and (len(file["sheets"]) == 1 or bool(kind)),
        "revision": revision,
        "header_row": sheet["selected_header_row"],
        "header_count": sheet.get("header_count", 0),
        "rejection_reason": state["rejection_reason"],
        "state_version": state["state_version"],
        "mapping": mapping,
        "header_reuse": reuse,
    }


def require_confirmed(connection, file_id, sheet_id, revision):
    file, sheet = sheet_context(connection, file_id, sheet_id)
    card = sheet_card(connection, file, sheet)
    if not card["mapping_enabled"] or card["revision"] != revision:
        raise HTTPException(409, "Save Header for this current sheet revision before mapping.")
    return file, sheet


def change_headers(connection, file_id, sheet_id, action, request):
    try:
        sheet_lock(connection, sheet_id)
        file, sheet = sheet_context(connection, file_id, sheet_id)
        state = state_for(connection, sheet_id)
        if (
            action == "confirm"
            and not state["rejected"]
            and state["confirmed_revision"] == request["expected_revision"]
            and sheet.get("current_extraction_revision") == request["expected_revision"]
            and sheet.get("selected_header_row") == request.get("header_row")
        ):
            connection.rollback()
            return sheet_card(connection, file, sheet)
        if request["state_version"] != state["state_version"]:
            raise HTTPException(409, "Sheet changed elsewhere. Refresh before retrying.")
        revision = sheet.get("current_extraction_revision", 0)
        if request["expected_revision"] != revision:
            raise HTTPException(409, "Extraction changed. Reload before saving.")
        ensure_state(connection, sheet_id)
        kind = (
            request.get("sheet_type")
            or state["sheet_type"]
            or inferred_sheet_type(sheet["sheet_name"])
        )
        if action == "confirm":
            card = sheet_card(connection, file, sheet)
            if state["rejected"] or card["header_status"] not in {
                "extracted_unconfirmed",
                "headers_saved",
            }:
                raise HTTPException(409, "Extract valid headers before Save Header.")
            if request.get("header_row") != sheet["selected_header_row"]:
                raise HTTPException(409, "Header row changed. Re-extract before Save Header.")
            if len(file["sheets"]) > 1 and not kind:
                raise ValueError("Choose a sheet type before saving this sheet.")
            if state["confirmed_revision"] == revision:
                connection.rollback()
                return card
            snapshot = {
                "file_id": file_id,
                "parent_filename": file["original_filename"],
                "sheet_id": sheet_id,
                "sheet_name": sheet["sheet_name"],
                "display_filename": display_filename(file, sheet, kind),
                "revision": revision,
                "header_row": sheet["selected_header_row"],
                "headers": get_source_headers(connection, sheet_id),
            }
            connection.execute(
                "IF NOT EXISTS(SELECT 1 FROM agent_mapper.header_confirmations "
                "WHERE source_sheet_id=? AND extraction_revision=?) "
                "INSERT agent_mapper.header_confirmations(confirmation_id,source_sheet_id,"
                "extraction_revision,header_row,snapshot_json,confirmed_by) VALUES(?,?,?,?,?,?)",
                sheet_id,
                revision,
                str(uuid4()),
                sheet_id,
                revision,
                sheet["selected_header_row"],
                encode(snapshot),
                "local_user",
            )
            connection.execute(
                "UPDATE agent_mapper.sheet_workflows SET confirmed_revision=?,"
                "sheet_type=?,state_version=state_version+1,updated_at=SYSUTCDATETIME() "
                "WHERE source_sheet_id=?",
                revision,
                kind,
                sheet_id,
            )
        else:
            reason = request.get("reason", "").strip()
            if not reason:
                raise ValueError("A reason is required.")
            connection.execute(
                "UPDATE agent_mapper.sheet_workflows SET rejected=?,"
                "rejection_reason=?,confirmed_revision=NULL,state_version=state_version+1,"
                "updated_at=SYSUTCDATETIME() WHERE source_sheet_id=?",
                action == "reject",
                reason,
                sheet_id,
            )
        append_event(
            connection,
            str(uuid4()),
            "source_sheet",
            sheet_id,
            {"confirm": "headers_saved", "reject": "sheet_rejected", "reopen": "sheet_reopened"}[
                action
            ],
            metadata={
                "extraction_revision": revision,
                "reason": request.get("reason"),
                "sheet_type": kind,
            },
        )
        result = sheet_card(connection, file, sheet)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise

"""Sheet-scoped confirmation, history and deterministic workflow projections."""

import json
import re
from collections import Counter
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

from app.db.audit import append_event
from app.db.catalogue import rows
from app.db.source_files import SOURCE_HEADER_STATS, get_source_file
from app.db.source_headers import get_source_headers

MAPPING_COMPLETION_JOIN = """OUTER APPLY (
    SELECT MAX(a.created_at) AS processed_at FROM agent_mapper.audit_events a
    WHERE a.operation_id=r.run_id AND a.event_type='mapping_run_completed'
) completion"""

HISTORICAL_MAPPING_RUN = """(r.status IN ('approved','failed') OR
    (r.status='draft' AND (r.extraction_revision<>s.current_extraction_revision OR
        EXISTS (SELECT 1 FROM agent_mapper.sheet_mapping_runs newer
            WHERE newer.source_sheet_id=r.source_sheet_id
              AND newer.extraction_revision=r.extraction_revision
              AND newer.mapping_revision>r.mapping_revision))))"""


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


def header_stage(file_status, sheet, facts):
    revision = sheet.get("current_extraction_revision", 0)
    valid = bool(
        file_status == "parsed"
        and revision
        and sheet.get("header_count")
        and sheet.get("named_header_count")
        and sheet.get("min_header_revision") == revision
        and sheet.get("max_header_revision") == revision
    )
    rejected = bool(facts.get("rejected"))
    saved = bool(valid and facts.get("confirmed_revision") == revision and not rejected)
    status = (
        "rejected"
        if rejected
        else "headers_saved"
        if saved
        else "extracted_unconfirmed"
        if valid
        else "pending"
    )
    return status, valid


def project_sheet_card(file, sheet, facts):
    from app.services.bulk_mapping import run_metrics

    revision = sheet.get("current_extraction_revision", 0)
    header_status, valid = header_stage(file.get("status"), sheet, facts)
    saved = header_status == "headers_saved"
    kind = facts.get("sheet_type") or inferred_sheet_type(sheet["sheet_name"])
    current_facts = facts.get("extraction_revision") == revision
    reuse = (
        json.loads(facts["reused_from"])
        if saved and current_facts and facts.get("reused_from")
        else None
    )
    mapping = None
    if current_facts and facts.get("run_id"):
        metrics = json.loads(facts["approved_metrics"] or "null")
        mapping = {
            "run_id": str(facts["run_id"]).lower(),
            "status": facts["run_status"],
            "mapping_revision": facts["mapping_revision"],
            "metrics": metrics or run_metrics({"rows": json.loads(facts["run_rows"])}),
            "approved_at": facts["approved_at"],
            "processed_at": facts.get("processed_at"),
            "created_at": facts.get("run_created_at"),
            "updated_at": facts.get("run_updated_at"),
            "approval_mode": (facts["approval_mode"] or "manual")
            if facts["run_status"] == "approved"
            else None,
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
        "roster_id": file.get("roster_id"),
        "uploaded_at": file.get("created_at"),
        "headers_extracted_at": sheet.get("updated_at") if valid else None,
        "headers_saved_at": facts.get("confirmed_at") if saved else None,
        "sheet_rejected_at": facts.get("workflow_updated_at")
        if header_status == "rejected"
        else None,
        "output_schema_id": file.get("output_schema_id"),
        "header_status": header_status,
        "mapping_enabled": saved and (len(file["sheets"]) == 1 or bool(kind)),
        "revision": revision,
        "header_row": sheet["selected_header_row"],
        "header_count": sheet.get("header_count", 0),
        "rejection_reason": facts.get("rejection_reason"),
        "state_version": facts.get("state_version") or 0,
        "mapping": mapping,
        "header_reuse": reuse,
    }


def roster_counts(connection, view, output_schema_id):
    if view == "mapping-history":
        matching = rows(
            connection,
            f"""SELECT f.roster_id FROM agent_mapper.sheet_mapping_runs r
            JOIN agent_mapper.source_sheets s ON s.source_sheet_id=r.source_sheet_id
            JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
            WHERE f.archived=0 AND f.roster_id IS NOT NULL
                AND (? IS NULL OR COALESCE(f.output_schema_id,'')=?)
                AND {HISTORICAL_MAPPING_RUN}""",
            output_schema_id,
            output_schema_id,
        )
    else:
        candidates = rows(
            connection,
            f"""SELECT f.roster_id,f.status AS file_status,s.sheet_name,
                s.current_extraction_revision,
                COUNT(*) OVER(PARTITION BY s.source_file_id) AS sheet_count,
                w.confirmed_revision,w.rejected,w.sheet_type,r.run_status,
                h.header_count,h.named_header_count,h.min_header_revision,h.max_header_revision
            FROM agent_mapper.source_sheets s
            JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
            LEFT JOIN agent_mapper.sheet_workflows w ON w.source_sheet_id=s.source_sheet_id
            {SOURCE_HEADER_STATS}
            OUTER APPLY (SELECT TOP(1) status AS run_status FROM agent_mapper.sheet_mapping_runs
                WHERE source_sheet_id=s.source_sheet_id
                    AND extraction_revision=s.current_extraction_revision
                ORDER BY mapping_revision DESC) r
            WHERE f.archived=0 AND f.roster_id IS NOT NULL
                AND (? IS NULL OR COALESCE(f.output_schema_id,'')=?)""",
            output_schema_id,
            output_schema_id,
        )
        matching = []
        for candidate in candidates:
            status, _ = header_stage(candidate["file_status"], candidate, candidate)
            if (
                view == "lifecycle"
                or (view == "headers" and status in {"pending", "extracted_unconfirmed"})
                or (view == "header-history" and status in {"headers_saved", "rejected"})
                or (
                    view == "mapping"
                    and status == "headers_saved"
                    and candidate["run_status"] != "approved"
                    and (
                        candidate["sheet_count"] == 1
                        or candidate["sheet_type"]
                        or inferred_sheet_type(candidate["sheet_name"])
                    )
                )
            ):
                matching.append(candidate)
    counts = Counter(item["roster_id"].upper() for item in matching if item["roster_id"])
    return [{"roster_id": roster_id, "count": count} for roster_id, count in sorted(counts.items())]


def load_card_facts(connection, file_ids):
    if not file_ids:
        return {}
    placeholders = ",".join("?" for _ in file_ids)
    found = rows(
        connection,
        f"""SELECT s.source_sheet_id,s.current_extraction_revision AS extraction_revision,
        w.confirmed_revision,w.rejected,w.sheet_type,
        w.rejection_reason,w.state_version,w.updated_at AS workflow_updated_at,h.confirmed_at,
        JSON_QUERY(h.snapshot_json,'$.reused_from') AS reused_from,
        r.run_id,r.run_status,r.mapping_revision,r.approved_at,r.approval_mode,r.approved_metrics,
        r.run_rows,r.run_created_at,r.run_updated_at,completion.processed_at
        FROM agent_mapper.source_sheets s
        LEFT JOIN agent_mapper.sheet_workflows w ON w.source_sheet_id=s.source_sheet_id
        LEFT JOIN agent_mapper.header_confirmations h ON h.source_sheet_id=s.source_sheet_id
            AND h.extraction_revision=s.current_extraction_revision
        OUTER APPLY (
            SELECT TOP(1) run_id,status AS run_status,mapping_revision,approved_at,
                created_at AS run_created_at,updated_at AS run_updated_at,
                JSON_VALUE(approved_snapshot_json,'$.approval_mode') AS approval_mode,
                JSON_QUERY(approved_snapshot_json,'$.metrics') AS approved_metrics,
                CASE WHEN NULLIF(JSON_QUERY(approved_snapshot_json,'$.metrics'),'{{}}') IS NULL
                    THEN rows_json END AS run_rows
            FROM agent_mapper.sheet_mapping_runs
            WHERE source_sheet_id=s.source_sheet_id
                AND extraction_revision=s.current_extraction_revision
            ORDER BY mapping_revision DESC
        ) r
        {MAPPING_COMPLETION_JOIN}
        WHERE s.source_file_id IN ({placeholders})""",
        *file_ids,
    )
    return {str(item["source_sheet_id"]).lower(): item for item in found}


def sheet_cards(connection, files):
    facts = load_card_facts(connection, [file["source_file_id"] for file in files])
    return [
        project_sheet_card(file, sheet, facts.get(sheet["source_sheet_id"], {}))
        for file in files
        for sheet in file["sheets"]
    ]


def sheet_card(connection, file, sheet):
    facts = load_card_facts(connection, [file["source_file_id"]])
    return project_sheet_card(file, sheet, facts.get(sheet["source_sheet_id"], {}))


def require_confirmed(connection, file_id, sheet_id, revision):
    file, sheet = sheet_context(connection, file_id, sheet_id)
    facts = state_for(connection, sheet_id)
    status, _ = header_stage(file.get("status"), sheet, facts)
    kind = facts.get("sheet_type") or inferred_sheet_type(sheet["sheet_name"])
    if (
        status != "headers_saved"
        or sheet["current_extraction_revision"] != revision
        or (len(file["sheets"]) > 1 and not kind)
    ):
        raise HTTPException(409, "Save Header for this current sheet revision before mapping.")
    return file, sheet


def change_headers(connection, file_id, sheet_id, action, request, *, automatic=False):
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
                "roster_pipeline" if automatic else "local_user",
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
            actor_type="system" if automatic else "user",
            actor_id="roster_pipeline" if automatic else "local_user",
        )
        result = sheet_card(connection, file, sheet)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise

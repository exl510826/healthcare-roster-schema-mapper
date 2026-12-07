"""Detect all prepared sheets, then run the existing mapping draft workflow."""

import logging

from app.db.catalogue import header_detection_labels, rows
from app.db.memory import lock_memory
from app.db.source_headers import replace_source_headers
from app.extraction.header_row import detect_header_row
from app.extraction.headers import extract_headers
from app.parsing.files import read_rows
from app.services.bulk_mapping import ensure_run
from app.services.sheet_workflow import (
    change_headers,
    inferred_sheet_type,
    sheet_context,
    sheet_lock,
    state_for,
)

logger = logging.getLogger(__name__)


def pipeline_sheets(connection, split_id):
    return rows(
        connection,
        """SELECT LOWER(CONVERT(varchar(36),f.source_file_id)) AS file_id,
        LOWER(CONVERT(varchar(36),s.source_sheet_id)) AS sheet_id,
        s.sheet_name,p.header_state,p.suggested_row,p.message,
        s.current_extraction_revision AS revision,w.confirmed_revision,w.rejected,
        r.mapping_status,LOWER(CONVERT(varchar(36),r.run_id)) AS run_id
        FROM agent_mapper.split_sheet_pipeline p
        JOIN agent_mapper.source_sheets s ON s.source_sheet_id=p.source_sheet_id
        JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
        LEFT JOIN agent_mapper.sheet_workflows w ON w.source_sheet_id=s.source_sheet_id
        OUTER APPLY (
            SELECT TOP(1) status AS mapping_status,run_id
            FROM agent_mapper.sheet_mapping_runs
            WHERE source_sheet_id=s.source_sheet_id
            AND extraction_revision=s.current_extraction_revision
            ORDER BY mapping_revision DESC
        ) r
        WHERE p.split_id=? AND f.archived=0
        ORDER BY f.created_at,f.source_file_id,s.sheet_index""",
        split_id,
    )


def set_header_state(connection, sheet_id, state, row=None, message=None):
    connection.execute(
        "UPDATE agent_mapper.split_sheet_pipeline SET header_state=?,suggested_row=?,message=? "
        "WHERE source_sheet_id=?",
        state,
        row,
        message,
        sheet_id,
    )
    connection.commit()


def pipeline_manages_sheet(connection, sheet_id):
    return (
        connection.execute(
            "SELECT 1 FROM agent_mapper.split_sheet_pipeline WHERE source_sheet_id=?", sheet_id
        ).fetchone()
        is not None
    )


def scan_sheet(factory, item, settings):
    file_id, sheet_id = item["file_id"], item["sheet_id"]
    with factory() as connection:
        file, sheet = sheet_context(connection, file_id, sheet_id)
        state = state_for(connection, sheet_id)
        revision = sheet["current_extraction_revision"]
        if state["rejected"] or revision:
            saved = not state["rejected"] and state["confirmed_revision"] == revision
            set_header_state(
                connection,
                sheet_id,
                "detected" if saved else "review",
                sheet["selected_header_row"],
            )
            return
        labels = header_detection_labels(connection)
    records, _ = read_rows(file, sheet, settings, settings["max_rows"])
    detection = detect_header_row(records, settings["scan_rows"], labels)
    row = detection["suggested_header_row"]
    with factory() as connection:
        lock_memory(connection)
        sheet_lock(connection, sheet_id)
        _, current = sheet_context(connection, file_id, sheet_id)
        state = state_for(connection, sheet_id)
        if state["rejected"] or current["current_extraction_revision"]:
            set_header_state(connection, sheet_id, "review", current["selected_header_row"])
            return
        if detection["detection_status"] != "confident" or row is None:
            set_header_state(
                connection,
                sheet_id,
                "review",
                row,
                "Check the header row and use Save Header to continue mapping.",
            )
            return
        headers = extract_headers(
            records, row, sheet_id, settings["sample_count"], settings["sample_length"]
        )
        replace_source_headers(
            connection,
            file_id,
            sheet_id,
            row,
            "confident",
            headers,
            expected_revision=0,
            commit=False,
        )
        change_headers(
            connection,
            file_id,
            sheet_id,
            "confirm",
            {
                "expected_revision": 1,
                "state_version": state["state_version"],
                "header_row": row,
                "sheet_type": state["sheet_type"]
                or inferred_sheet_type(sheet["sheet_name"])
                or "OTHER",
            },
            automatic=True,
        )
        set_header_state(connection, sheet_id, "detected", row)


def start_draft(factory, worker, file_id, sheet_id, revision):
    try:
        with factory() as connection:
            run = ensure_run(connection, file_id, sheet_id, revision, require_manual_approval=True)
            connection.execute(
                "UPDATE agent_mapper.split_sheet_pipeline SET message=NULL WHERE source_sheet_id=?",
                sheet_id,
            )
            connection.commit()
        if run["status"] in {"queued", "running"}:
            worker(run["run_id"])
    except Exception as error:
        logger.warning("Split sheet mapping did not start (%s).", type(error).__name__)
        with factory() as connection:
            connection.execute(
                "UPDATE agent_mapper.split_sheet_pipeline SET message=? WHERE source_sheet_id=?",
                "Mapping could not start. Resume processing or open the sheet in Map Columns.",
                sheet_id,
            )
            connection.commit()


def process_split(factory, worker, split_id, settings):
    # A session lock serializes retries for this split without holding an SQL
    # transaction during file I/O or model inference.
    with factory() as owner:
        resource = "split_pipeline:" + split_id
        lock = owner.execute(
            "DECLARE @r int; EXEC @r=sys.sp_getapplock @Resource=?,"
            "@LockMode='Exclusive',@LockOwner='Session',@LockTimeout=0; SELECT @r",
            resource,
        ).fetchone()[0]
        owner.commit()
        if lock < 0:
            return
        try:
            with factory() as connection:
                pending = pipeline_sheets(connection, split_id)
            for sheet in pending:
                if sheet["header_state"] in {"pending", "failed"}:
                    try:
                        scan_sheet(factory, sheet, settings)
                    except Exception as error:
                        logger.warning(
                            "Split sheet header detection failed (%s).", type(error).__name__
                        )
                        with factory() as connection:
                            set_header_state(
                                connection,
                                sheet["sheet_id"],
                                "failed",
                                message=(
                                    "Header detection could not finish. "
                                    "Resume processing or review this sheet manually."
                                ),
                            )
            with factory() as connection:
                detected = pipeline_sheets(connection, split_id)
            for sheet in detected:
                if (
                    not sheet["rejected"]
                    and sheet["revision"]
                    and sheet["confirmed_revision"] == sheet["revision"]
                    and sheet["mapping_status"] in {None, "queued", "running"}
                ):
                    start_draft(
                        factory, worker, sheet["file_id"], sheet["sheet_id"], sheet["revision"]
                    )
        finally:
            owner.execute("EXEC sys.sp_releaseapplock @Resource=?, @LockOwner='Session'", resource)
            owner.commit()

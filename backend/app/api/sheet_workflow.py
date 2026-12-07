"""Additive sheet workflow API. Legacy ingestion/history/export callers remain supported."""

import io
import json
from functools import partial
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from pydantic import Field
from typing_extensions import NotRequired, TypedDict

from app.db.audit import append_event
from app.db.catalogue import rows
from app.db.source_files import ROSTER_ID_FILTER, list_source_files
from app.services.bulk_mapping import (
    approve_run,
    ensure_run,
    evaluate_run,
    get_run,
    public_run,
    retry_run,
    run_pending,
    save_draft,
)
from app.services.model_calls import get_model_calls, model_calls_document
from app.services.sheet_workflow import (
    HISTORICAL_MAPPING_RUN,
    change_headers,
    encode,
    roster_counts,
    sheet_card,
    sheet_cards,
    sheet_context,
)
from app.services.split_pipeline import pipeline_manages_sheet, set_header_state, start_draft
from app.validation.mapping import RuleOverride

HeaderAction = TypedDict(
    "HeaderAction",
    {
        "expected_revision": Annotated[int, Field(ge=0)],
        "state_version": Annotated[int, Field(ge=0)],
        "header_row": NotRequired[Annotated[int, Field(ge=0)]],
        "reason": NotRequired[Annotated[str, Field(max_length=500)]],
        "sheet_type": NotRequired[Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,80}$")]],
    },
    closed=True,
)
RunAction = TypedDict(
    "RunAction",
    {
        "expected_revision": Annotated[int, Field(ge=1)],
        "action": NotRequired[Literal["ensure", "edit", "rerun"]],
        "expected_run": NotRequired[UUID],
    },
    closed=True,
)
RowEdit = TypedDict(
    "RowEdit",
    {
        "source_header_id": UUID,
        "standardized_col_id": Annotated[str, Field(max_length=80)] | None,
        "lob_target_id": NotRequired[Annotated[str, Field(max_length=80)] | None],
        "no_mapping": bool,
        "rule_overrides": NotRequired[Annotated[list[RuleOverride], Field(max_length=10)]],
        "conflict_resolution": NotRequired[Annotated[str, Field(max_length=500)]],
    },
    closed=True,
)
DraftRequest = TypedDict(
    "DraftRequest",
    {
        "edit_version": Annotated[int, Field(ge=1)],
        "edits": Annotated[list[RowEdit], Field(min_length=1, max_length=512)],
    },
    closed=True,
)
RetryRequest = TypedDict(
    "RetryRequest",
    {
        "edit_version": Annotated[int, Field(ge=1)],
        "header_ids": Annotated[list[UUID], Field(min_length=1, max_length=512)],
    },
    closed=True,
)
VectorRequest = TypedDict(
    "VectorRequest",
    {
        "source_header_id": UUID,
        "canonical_id": Annotated[str, Field(max_length=80)],
        "expected_revision": Annotated[int, Field(ge=1)],
        "occurrence": NotRequired[Annotated[int, Field(strict=True, ge=1, le=9223372036854775807)]],
    },
    closed=True,
)
ApproveRequest = TypedDict(
    "ApproveRequest",
    {
        "edit_version": Annotated[int, Field(ge=1)],
        "reviewer": Annotated[str, Field(min_length=1, max_length=120)],
        "attested": Literal[True],
    },
    closed=True,
)


def export_response(snapshot, format, filename, phase):
    if format == "json":
        exported = {
            **snapshot,
            "headers": [
                {
                    key: value
                    for key, value in header.items()
                    if key not in {"sample_values", "neighbor_headers"}
                }
                for header in snapshot["headers"]
            ],
        }
        payload, mime = encode(exported).encode(), "application/json"
    else:
        book = Workbook()
        page = book.active
        page.title = "Headers" if phase == "headers" else "Mapping"
        headers = {h["source_header_id"]: h for h in snapshot["headers"]}
        if phase == "headers":
            page.append(["Sheet", "Header revision", "Position", "Raw header", "Normalized header"])
            for h in snapshot["headers"]:
                page.append(
                    [
                        snapshot["sheet_name"],
                        snapshot["revision"],
                        h["column_letter"],
                        h["raw_header"],
                        h["normalized_header"],
                    ]
                )
        else:
            page.append(
                [
                    "Mapping revision",
                    "Position",
                    "Raw header",
                    "Canonical",
                    "LOB Target",
                    "Tier",
                    "Reasoning",
                    "Status",
                ]
            )
            for d in snapshot["decisions"]:
                h = headers[d["source_header_id"]]
                page.append(
                    [
                        snapshot["mapping_revision"],
                        h["column_letter"],
                        h["raw_header"],
                        d["standardized_col_name"] or "NO_VALID_MAPPING",
                        d["lob_target_name"],
                        d["tier_used"],
                        d["reasoning_summary"],
                        d["status"],
                    ]
                )
        # Raw spreadsheet text is exported as text, never executable formulas.
        for row in page:
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        page.freeze_panes = "A2"
        page.auto_filter.ref = page.dimensions
        output = io.BytesIO()
        book.save(output)
        payload = output.getvalue()
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        payload,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}.{format}"',
            "Cache-Control": "no-store",
        },
    )


def create_sheet_workflow_router(
    factory, embed=None, jev=None, qwen=None, jev_batch=None, qwen_batch=None
):
    router = APIRouter(prefix="/api", tags=["Sheet workflow and bulk mapping"])

    @router.get("/sheet-cards")
    def cards(
        output_schema_id: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
        roster_id: str = Query("", max_length=80),
        roster_id_exact: bool = False,
    ):
        with factory() as connection:
            files = list_source_files(
                connection,
                output_schema_id,
                offset,
                limit,
                include_sheets=True,
                roster_id=roster_id.strip(),
                roster_id_exact=roster_id_exact,
            )
            return {"cards": sheet_cards(connection, files), "has_more": len(files) == limit}

    @router.get("/sheet-roster-counts")
    def roster_facets(
        view: Literal["headers", "mapping", "lifecycle", "header-history", "mapping-history"],
        output_schema_id: str | None = None,
    ):
        with factory() as connection:
            return roster_counts(connection, view, output_schema_id)

    path = "/files/{file_id}/sheets/{sheet_id}/workflow"

    @router.get(path)
    def state(file_id: UUID, sheet_id: UUID):
        with factory() as connection:
            file, sheet = sheet_context(connection, str(file_id), str(sheet_id))
            return sheet_card(connection, file, sheet)

    @router.get(path + "/headers-export")
    def headers_export(
        file_id: UUID,
        sheet_id: UUID,
        revision: int = Query(ge=1),
        format: Literal["json", "xlsx"] = "json",
    ):
        with factory() as connection:
            sheet_context(connection, str(file_id), str(sheet_id))
            record = connection.execute(
                "SELECT snapshot_json FROM agent_mapper.header_confirmations "
                "WHERE source_sheet_id=? AND extraction_revision=?",
                str(sheet_id),
                revision,
            ).fetchone()
            if not record:
                raise HTTPException(409, "Save Header before exporting this revision.")
            snapshot = json.loads(record[0])
            append_event(
                connection,
                str(uuid4()),
                "source_sheet",
                sheet_id,
                "export_generated",
                metadata={"phase": "headers", "revision": revision, "format": format},
            )
            connection.commit()
        return export_response(snapshot, format, f"headers-{sheet_id}-H{revision}", "headers")

    @router.get(path + "/confirmations")
    def confirmations(file_id: UUID, sheet_id: UUID):
        with factory() as connection:
            sheet_context(connection, str(file_id), str(sheet_id))
            return rows(
                connection,
                "SELECT confirmation_id,extraction_revision,header_row,confirmed_at,"
                "confirmed_by FROM agent_mapper.header_confirmations WHERE source_sheet_id=? "
                "ORDER BY extraction_revision DESC",
                str(sheet_id),
            )

    @router.post(path + "/runs")
    def start(file_id: UUID, sheet_id: UUID, request: RunAction, tasks: BackgroundTasks):
        with factory() as connection:
            run = ensure_run(
                connection,
                str(file_id),
                str(sheet_id),
                request["expected_revision"],
                request.get("action", "ensure"),
                str(request["expected_run"]) if request.get("expected_run") else None,
            )
        if run["status"] in {"queued", "running"}:
            tasks.add_task(
                run_pending,
                factory,
                run["run_id"],
                embed,
                jev,
                qwen,
                jev_batch,
                qwen_batch,
            )
        return run

    @router.get("/sheet-runs")
    def history(
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
        historical: bool = False,
        roster_id: str = Query("", max_length=80),
        roster_id_exact: bool = False,
    ):
        roster = roster_id.strip()
        with factory() as connection:
            found = rows(
                connection,
                "SELECT r.run_id,f.source_file_id,f.original_filename,s.sheet_name,f.roster_id "
                "FROM agent_mapper.sheet_mapping_runs r "
                "JOIN agent_mapper.source_sheets s ON s.source_sheet_id=r.source_sheet_id "
                "JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id "
                f"WHERE f.archived=0 AND {ROSTER_ID_FILTER} "
                f"AND (?=0 OR {HISTORICAL_MAPPING_RUN}) "
                "ORDER BY r.created_at DESC,r.run_id "
                "OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
                roster,
                int(roster_id_exact),
                roster,
                roster,
                int(historical),
                offset,
                limit,
            )
            return [
                {
                    **public_run(
                        get_run(connection, str(item["run_id"]).lower(), include_activity=True)
                    ),
                    "filename": item["original_filename"],
                    "sheet_name": item["sheet_name"],
                    "file_id": str(item["source_file_id"]).lower(),
                    "roster_id": item["roster_id"],
                }
                for item in found
            ]

    @router.get("/sheet-runs/auto-approvals")
    def recent_auto_approvals(response: Response):
        response.headers["Cache-Control"] = "no-store"
        with factory() as connection:
            return rows(
                connection,
                """SELECT TOP(50) LOWER(CONVERT(varchar(36),r.run_id)) AS run_id,
                LOWER(CONVERT(varchar(36),f.source_file_id)) AS file_id,
                LOWER(CONVERT(varchar(36),s.source_sheet_id)) AS sheet_id,
                r.extraction_revision,f.original_filename AS filename,s.sheet_name,
                CONVERT(varchar(33),r.approved_at,126)+'Z' AS approved_at
                FROM agent_mapper.sheet_mapping_runs r
                JOIN agent_mapper.source_sheets s ON s.source_sheet_id=r.source_sheet_id
                JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
                WHERE r.status='approved' AND f.archived=0
                AND r.approved_at>=DATEADD(minute,-15,SYSUTCDATETIME())
                AND JSON_VALUE(r.approved_snapshot_json,'$.approval_mode')='automatic_tier_0'
                ORDER BY r.approved_at DESC,r.run_id DESC""",
            )

    @router.get("/sheet-runs/{run_id}")
    def result(run_id: UUID):
        with factory() as connection:
            return public_run(get_run(connection, str(run_id), include_activity=True))

    @router.get("/sheet-runs/{run_id}/model-calls")
    def model_calls(run_id: UUID, provider: Literal["jev", "qwen"], response: Response):
        response.headers["Cache-Control"] = "no-store"
        with factory() as connection:
            return get_model_calls(connection, str(run_id), provider)

    @router.get("/sheet-runs/{run_id}/model-calls/download")
    def model_calls_download(
        run_id: UUID, provider: Literal["jev", "qwen"], format: Literal["txt", "md"] = "txt"
    ):
        with factory() as connection:
            data = get_model_calls(connection, str(run_id), provider)
        return Response(
            model_calls_document(data, format),
            media_type="text/markdown" if format == "md" else "text/plain",
            headers={
                "Content-Disposition": f'attachment; filename="{provider}-{run_id}.{format}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/sheet-runs/{run_id}/validation")
    def validate(run_id: UUID):
        with factory() as connection:
            run = get_run(connection, str(run_id))
            if run["approved_snapshot"]:
                return run["approved_snapshot"]["governance"]
            checks, _ = evaluate_run(connection, run)
            return checks

    @router.put("/sheet-runs/{run_id}")
    def draft(run_id: UUID, request: DraftRequest):
        with factory() as connection:
            return save_draft(connection, str(run_id), request["edit_version"], request["edits"])

    @router.post("/sheet-runs/{run_id}/retry")
    def retry(run_id: UUID, request: RetryRequest, tasks: BackgroundTasks):
        with factory() as connection:
            run = retry_run(
                connection,
                str(run_id),
                request["edit_version"],
                [str(value) for value in request["header_ids"]],
            )
        tasks.add_task(run_pending, factory, run["run_id"], embed, jev, qwen, jev_batch, qwen_batch)
        return run

    @router.post("/sheet-runs/{run_id}/approve")
    def approve(run_id: UUID, request: ApproveRequest):
        if not request["reviewer"].strip():
            raise ValueError("Reviewer is required.")
        with factory() as connection:
            return approve_run(
                connection, str(run_id), request["edit_version"], request["reviewer"].strip()
            )

    @router.get("/sheet-runs/{run_id}/export")
    def mapping_export(run_id: UUID, format: Literal["json", "xlsx"] = "json"):
        with factory() as connection:
            run = get_run(connection, str(run_id))
            if run["status"] != "approved":
                raise HTTPException(409, "Approve File Mapping before exporting this revision.")
            append_event(
                connection,
                str(uuid4()),
                "source_sheet",
                run["source_sheet_id"],
                "export_generated",
                metadata={"phase": "mapping", "run_id": str(run_id), "format": format},
            )
            connection.commit()
        return export_response(
            run["approved_snapshot"],
            format,
            f"mapping-{run_id}-M{run['mapping_revision']}",
            "mapping",
        )

    @router.post(path + "/{action}")
    def headers_action(
        file_id: UUID,
        sheet_id: UUID,
        action: Literal["confirm", "reject", "reopen"],
        request: HeaderAction,
        tasks: BackgroundTasks,
    ):
        with factory() as connection:
            card = change_headers(connection, str(file_id), str(sheet_id), action, request)
            if action == "confirm" and pipeline_manages_sheet(connection, str(sheet_id)):
                set_header_state(connection, str(sheet_id), "detected", card["header_row"])
                tasks.add_task(
                    start_draft, factory,
                    partial(run_pending, factory, embed=embed, jev=jev, qwen=qwen,
                            jev_batch=jev_batch, qwen_batch=qwen_batch),
                    str(file_id), str(sheet_id), card["revision"],
                )
            return card

    @router.post("/files/{file_id}/sheets/{sheet_id}/vector-target")
    def vector_target(file_id: UUID, sheet_id: UUID, request: VectorRequest):
        from app.db.catalogue import lock_catalogue
        from app.db.mapping_decisions import get_mapping_workspace
        from app.services.sheet_workflow import require_confirmed
        from app.services.vector_fields import ensure_vector_target

        with factory() as connection:
            lock_catalogue(connection, "Shared")
            require_confirmed(connection, str(file_id), str(sheet_id), request["expected_revision"])
            workspace = get_mapping_workspace(connection, str(file_id), str(sheet_id))
            header = next(
                (
                    h
                    for h in workspace["headers"]
                    if h["source_header_id"] == str(request["source_header_id"])
                ),
                None,
            )
            if not header or request["canonical_id"] not in {
                c["canonical_id"] for c in workspace["canonical_columns"]
            }:
                raise HTTPException(
                    422, "Choose a current header and a field from this output schema."
                )
            target = ensure_vector_target(
                connection, request["canonical_id"], header["raw_header"], request.get("occurrence")
            )
            connection.commit()
            return target

    return router

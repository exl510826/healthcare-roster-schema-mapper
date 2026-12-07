import logging
from collections.abc import Callable
from typing import Annotated, Literal
from uuid import UUID

import pyodbc
from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import Field
from typing_extensions import NotRequired, TypedDict

from app.complexity.store import get_run as get_complexity_run
from app.db.catalogue import header_detection_labels
from app.db.diagnostics import database_failure, log_database_error
from app.db.source_files import get_source_file, insert_source_file, list_source_files
from app.db.source_headers import get_source_headers, replace_source_headers
from app.extraction.header_row import detect_header_row
from app.extraction.headers import extract_headers
from app.file_splitter.service import download_output, get_split_result, run_splitter
from app.ingestion_config import IngestionSettings
from app.parsing.files import delete_stored_file, preview_rows, read_rows, store_upload, stored_path
from app.services.split_pipeline import pipeline_sheets, process_split

ExtractRequest = TypedDict(
    "ExtractRequest",
    {
        "header_row": Annotated[int, Field(ge=0, strict=True)],
        "discard_mappings": NotRequired[Annotated[bool, Field(strict=True)]],
        "confirm_reextraction": NotRequired[Annotated[bool, Field(strict=True)]],
        "expected_revision": NotRequired[Annotated[int, Field(ge=0, strict=True)]],
    },
)
logger = logging.getLogger(__name__)


def create_ingestion_router(
    connection_factory: Callable, settings: IngestionSettings, mapping_worker: Callable
) -> APIRouter:
    router = APIRouter(prefix="/api/files", tags=["Roster ingestion"])

    def file_and_sheet(connection, file_id: str, sheet_id: str | None = None):
        file = get_source_file(connection, file_id)
        if file is None:
            raise HTTPException(404, "Uploaded file was not found. Choose a file to upload.")
        sheet = next(
            (sheet for sheet in file["sheets"] if sheet["source_sheet_id"] == sheet_id), None
        )
        if sheet_id is not None and sheet is None:
            raise HTTPException(404, "Sheet was not found in this file. Choose an available sheet.")
        return file, sheet

    @router.post("", status_code=201)
    def upload(
        file: UploadFile,
        tasks: BackgroundTasks,
        output_schema_id: Annotated[str | None, Form(max_length=80)] = None,
        splitter_mode: Annotated[Literal["auto", "keep"] | None, Form()] = None,
        run_complexity: Annotated[bool, Form()] = False,
        run_sheet_pipeline: Annotated[bool, Form()] = False,
    ):
        metadata = None
        try:
            if file.size is not None and file.size > settings["max_upload_bytes"]:
                raise OverflowError(
                    "File exceeds the configured upload size limit. Use a smaller file."
                )
            metadata = store_upload(file.file, file.filename or "", settings)
            metadata["output_schema_id"] = output_schema_id
            if splitter_mode is not None or run_complexity or run_sheet_pipeline:
                result = run_splitter(
                    connection_factory,
                    metadata,
                    settings,
                    keep_workbook=splitter_mode == "keep",
                    run_complexity=run_complexity or run_sheet_pipeline,
                    run_sheet_pipeline=run_sheet_pipeline,
                )
                if result["split"].get("sheet_pipeline"):
                    tasks.add_task(
                        process_split,
                        connection_factory,
                        mapping_worker,
                        result["split"]["split_id"],
                        settings,
                    )
                return result
            with connection_factory() as connection:
                return insert_source_file(connection, metadata)
        except Exception:
            if metadata is not None:
                delete_stored_file(
                    stored_path(settings["storage_dir"], metadata["stored_filename"])
                )
            raise
        finally:
            file.file.close()

    @router.get("")
    def stored_files(
        output_schema_id: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
    ):
        with connection_factory() as connection:
            return list_source_files(connection, output_schema_id, offset, limit)

    @router.get("/splits/{split_id}")
    def split_result(split_id: UUID):
        with connection_factory() as connection:
            return get_split_result(connection, str(split_id))

    @router.get("/splits/{split_id}/pipeline")
    def split_pipeline(split_id: UUID, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with connection_factory() as connection:
            return pipeline_sheets(connection, str(split_id))

    @router.post("/splits/{split_id}/pipeline", status_code=202)
    def resume_split_pipeline(split_id: UUID, tasks: BackgroundTasks):
        with connection_factory() as connection:
            manifest = get_split_result(connection, str(split_id))
        if not manifest.get("sheet_pipeline"):
            raise HTTPException(409, "Automatic sheet processing is unavailable for this upload.")
        tasks.add_task(process_split, connection_factory, mapping_worker, str(split_id), settings)
        return {"status": "accepted"}

    @router.get("/splits/{split_id}/outputs/{file_id}/download")
    def split_download(split_id: UUID, file_id: UUID):
        with connection_factory() as connection:
            token, filename, file_type = download_output(connection, str(split_id), str(file_id))
        return send_workbook(token, filename, file_type)

    def send_workbook(token, filename, file_type):
        path = stored_path(settings["storage_dir"], token)
        if not path.is_file():
            raise HTTPException(404, "The stored splitter output is missing.")
        media_type = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            if file_type == "xlsx"
            else "text/csv"
        )
        return FileResponse(
            path, media_type=media_type, filename=filename, headers={"Cache-Control": "no-store"}
        )

    @router.get("/splits/{split_id}/outputs/{file_id}/complexity/{artifact}")
    def complexity_download(
        split_id: UUID,
        file_id: UUID,
        artifact: Literal["prepared", "transformed", "header"],
    ):
        with connection_factory() as connection:
            result = get_complexity_run(connection, str(split_id), str(file_id))
        if artifact == "header" and result["header"]:
            version = result["result"]["header_version"]
            return Response(
                result["header"],
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="header-v{version:03d}.json"',
                    "Cache-Control": "no-store",
                },
            )
        if artifact == "transformed" and result["transformed"]:
            return send_workbook(result["transformed"], result["filename"][:-5] + "-T.xlsx", "xlsx")
        if artifact == "prepared" and result["result"]["state"] == "ready":
            return send_workbook(result["prepared"], result["filename"], result["file_type"])
        raise HTTPException(404, "This complexity artifact is unavailable.")

    @router.get("/{file_id}")
    def file_details(file_id: UUID):
        with connection_factory() as connection:
            return file_and_sheet(connection, str(file_id))[0]

    @router.get("/{file_id}/sheets/{sheet_id}/preview")
    def preview(file_id: UUID, sheet_id: UUID, row: int | None = Query(default=None, ge=0)):
        if row is not None and row >= settings["max_rows"]:
            raise HTTPException(
                422, "Row exceeds MAX_PARSE_ROWS. Split the file or raise the configured limit."
            )
        with connection_factory() as connection:
            file, sheet = file_and_sheet(connection, str(file_id), str(sheet_id))
        limit = min(settings["max_rows"], max(settings["scan_rows"] + 5, (row or 0) + 6))
        rows, truncated = read_rows(file, sheet, settings, limit)
        from app.services.sheet_workflow import state_for

        with connection_factory() as connection:
            saved = state_for(connection, str(sheet_id))
            labels = (
                ()
                if saved["confirmed_revision"] == sheet["current_extraction_revision"]
                and not saved["rejected"]
                else header_detection_labels(connection)
            )
        if (
            saved["confirmed_revision"] == sheet["current_extraction_revision"]
            and not saved["rejected"]
        ):
            detection = {
                "suggested_header_row": sheet["selected_header_row"],
                "detection_status": "confident",
                "candidate_scores": [],
                "suggestion_source": "confirmed_header",
            }
        else:
            detection = detect_header_row(rows, settings["scan_rows"], labels)
        center = row if row is not None else detection["suggested_header_row"] or 0
        return {
            **detection,
            "rows": preview_rows(rows, center, settings["preview_columns"]),
            "preview_max_columns": settings["preview_columns"],
            "available_rows": len(rows),
            "rows_truncated": truncated,
            "max_header_row": settings["max_rows"] - 1,
            "column_count": max((len(record) for record in rows), default=0),
            "notice": "Showing a bounded preview. Confirm or override the suggested row.",
        }

    @router.post("/{file_id}/sheets/{sheet_id}/extract")
    def extract(file_id: UUID, sheet_id: UUID, request: ExtractRequest):
        if request["header_row"] >= settings["max_rows"]:
            raise HTTPException(
                422, "Header row exceeds MAX_PARSE_ROWS. Split the file or raise the limit."
            )
        with connection_factory() as connection:
            file, sheet = file_and_sheet(connection, str(file_id), str(sheet_id))
            labels = header_detection_labels(connection)
        rows, truncated = read_rows(file, sheet, settings, settings["max_rows"])
        detection = detect_header_row(rows, settings["scan_rows"], labels)
        headers = extract_headers(
            rows,
            request["header_row"],
            str(sheet_id),
            settings["sample_count"],
            settings["sample_length"],
        )
        with connection_factory() as connection:
            persisted = replace_source_headers(
                connection,
                str(file_id),
                str(sheet_id),
                request["header_row"],
                detection["detection_status"],
                headers,
                discard_mappings=request.get("confirm_reextraction", False)
                or request.get("discard_mappings", False),
                expected_revision=request.get("expected_revision"),
            )
            return {
                "header_row": request["header_row"],
                "headers": persisted,
                "extraction": get_source_file(connection, str(file_id))["extraction"],
                "sampling_truncated": truncated,
                "sampling_notice": (
                    f"Samples come from the first {settings['max_rows']} rows at most."
                ),
            }

    @router.get("/{file_id}/sheets/{sheet_id}/headers")
    def headers(file_id: UUID, sheet_id: UUID):
        with connection_factory() as connection:
            file_and_sheet(connection, str(file_id), str(sheet_id))
            return get_source_headers(connection, str(sheet_id))

    return router


def install_ingestion_errors(app) -> None:
    @app.exception_handler(pyodbc.Error)
    async def database_error(_request, error):
        log_database_error(error)
        status, detail = database_failure(error)
        return JSONResponse(status_code=status, content={"detail": detail})

    @app.exception_handler(ValueError)
    async def invalid_file(_request, error):
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @app.exception_handler(OverflowError)
    async def oversized_file(_request, _error):
        return JSONResponse(
            status_code=413,
            content={"detail": "File exceeds the configured size limit. Use a smaller file."},
        )

    @app.exception_handler(OSError)
    async def storage_error(_request, error):
        logger.error("Local roster storage failed (%s).", type(error).__name__)
        detail = (
            "The stored upload is missing. Upload the roster again."
            if isinstance(error, FileNotFoundError)
            else "Local file storage is unavailable. Check the upload directory and permissions."
        )
        return JSONResponse(status_code=503, content={"detail": detail})

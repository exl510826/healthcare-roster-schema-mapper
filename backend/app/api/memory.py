import csv
import io
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response

from app.db.memory import resolve_sheet
from app.db.tier3 import (
    create_staging,
    list_entries,
    return_to_staging,
    review_staging,
    set_registry_active,
    staging_export_rows,
)
from app.memory.config import load_overlap_threshold
from app.services.extraction_state import extraction_guard
from app.services.mapping_export import csv_safe


def create_memory_router(connection_factory):
    threshold = load_overlap_threshold()
    router = APIRouter(prefix="/api", tags=["Mapping memory"])
    guard = extraction_guard(connection_factory)

    @router.post("/files/{file_id}/sheets/{sheet_id}/memory/resolve")
    def resolve(file_id: UUID, sheet_id: UUID, context: dict = Depends(guard)):
        with connection_factory() as connection:
            return resolve_sheet(connection, str(file_id), str(sheet_id), threshold)

    @router.get("/tier3/{kind}")
    def entries(
        kind: Literal["staging", "registry"],
        review_status: Literal["pending", "approved", "rejected"] | None = None,
        normalized_header: Annotated[str, Query(max_length=200)] = "",
        lob: Annotated[str, Query(max_length=80)] = "",
        state: Annotated[str, Query(max_length=80)] = "",
        provider_name: Annotated[str, Query(max_length=80)] = "",
        canonical_id: Annotated[str, Query(max_length=80)] = "",
        start_date: date | None = None,
        end_date: date | None = None,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    ):
        if start_date and end_date and start_date > end_date:
            raise ValueError("Start date must not be after end date.")
        filters = {
            "review_status": review_status,
            "normalized_header": normalized_header,
            "lob": lob,
            "state": state,
            "provider_name": provider_name,
            "canonical_id": canonical_id,
            "start_date": start_date,
            "end_date": end_date,
        }
        with connection_factory() as connection:
            return list_entries(connection, kind, filters, page, page_size)

    @router.get("/tier3/staging/export")
    def export_staging():
        stream = io.StringIO(newline="")
        writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
        with connection_factory() as connection:
            cursor = staging_export_rows(connection)
            writer.writerow(column[0] for column in cursor.description)
            writer.writerows([csv_safe(value) for value in row] for row in cursor)
        return Response(
            stream.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="tier3-staging.csv"',
                "Cache-Control": "no-store",
            },
        )

    @router.post("/tier3/staging", status_code=201)
    def stage(payload: Annotated[dict, Body()]):
        with connection_factory() as connection:
            return create_staging(connection, payload)

    @router.post("/tier3/staging/{identifier}/{action}")
    def review(identifier: UUID, action: Literal["approve", "reject"]):
        with connection_factory() as connection:
            return review_staging(connection, str(identifier), action)

    @router.post("/tier3/registry/{identifier}/{action}")
    def activate(identifier: UUID, action: Literal["activate", "deactivate", "return-to-staging"]):
        with connection_factory() as connection:
            if action == "return-to-staging":
                return return_to_staging(connection, str(identifier))
            return set_registry_active(connection, str(identifier), action == "activate")

    return router

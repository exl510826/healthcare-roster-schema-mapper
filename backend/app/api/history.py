import csv
import io
import json
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response

from app.db import history as db
from app.services.mapping_export import csv_safe


def history_filters(
    raw_header: str = Query("", max_length=200),
    filename: str = Query("", max_length=255),
    sheet: str = Query("", max_length=128),
    roster_id: str = Query("", max_length=80),
    status: Literal["", "draft", "approved", "rejected", "no_mapping"] = "",
    canonical_id: str = Query("", max_length=80),
    lob_target_id: str = Query("", max_length=80),
    catalogue_version_id: UUID | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    include_archived: bool = False,
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, "Start date must not be later than end date.")
    return {
        "raw_header": raw_header,
        "filename": filename,
        "sheet": sheet,
        "roster_id": roster_id.strip(),
        "status": status,
        "canonical_id": canonical_id,
        "lob_target_id": lob_target_id,
        "catalogue_version_id": catalogue_version_id,
        "start_date": start_date,
        "end_date": end_date,
        "include_archived": include_archived,
    }


def create_history_router(connection_factory):
    router = APIRouter(prefix="/api")

    @router.get("/mapping-history")
    def history(
        filters: Annotated[dict, Depends(history_filters)],
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=200),
    ):
        with connection_factory() as connection:
            return db.list_history(connection, filters, page, page_size)

    @router.get("/mapping-history/export")
    def export(filters: Annotated[dict, Depends(history_filters)], format: Literal["csv", "json"]):
        with connection_factory() as connection:
            records = jsonable_encoder(db.export_history(connection, filters))
        if format == "json":
            content = json.dumps(records, ensure_ascii=False, indent=2)
        else:
            stream = io.StringIO(newline="")
            fields = (
                "audit_event_id",
                "operation_id",
                "event_type",
                "entity_type",
                "entity_id",
                "actor_type",
                "actor_id",
                "catalogue_version_id",
                "created_at",
                "before_state",
                "after_state",
                "metadata",
            )
            writer = csv.DictWriter(stream, fieldnames=fields, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            writer.writerows(
                {
                    key: csv_safe(
                        json.dumps(record[key], ensure_ascii=False)
                        if isinstance(record[key], (dict, list))
                        else record[key]
                    )
                    for key in fields
                }
                for record in records
            )
            content = stream.getvalue()
        return Response(
            content,
            media_type="application/json" if format == "json" else "text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="mapping-history.{format}"',
                "Cache-Control": "no-store",
            },
        )

    @router.get("/mapping-history/{identifier}")
    def detail(identifier: UUID):
        with connection_factory() as connection:
            return db.mapping_detail(connection, str(identifier))

    @router.get("/mapping-history/{identifier}/events")
    def events(
        identifier: UUID, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)
    ):
        with connection_factory() as connection:
            db.mapping_detail(connection, str(identifier))
            return db.list_events(
                connection, "mapping_decision", str(identifier), page=page, page_size=page_size
            )

    @router.get("/audit-events")
    def audit(
        entity_type: str = Query("", max_length=40),
        entity_id: str = Query("", max_length=200),
        operation_id: UUID | None = None,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=200),
    ):
        with connection_factory() as connection:
            return db.list_events(
                connection,
                entity_type,
                entity_id,
                str(operation_id) if operation_id else "",
                page,
                page_size,
            )

    return router

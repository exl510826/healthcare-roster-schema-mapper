import json
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response

from app.db import catalogue as db
from app.services.catalogue import (
    CANONICAL_FIELDS,
    LOB_FIELDS,
    parse_import,
    render_csv,
    validate_record,
)


def editable(record, kind="canonical"):
    fields = CANONICAL_FIELDS if kind == "canonical" else LOB_FIELDS
    result = {key: record[key] for key in fields}
    if kind == "canonical":
        result["alias_records"] = [
            {key: alias[key] for key in ("alias_text", "alias_type", "active")}
            for alias in record["alias_records"]
        ]
    return result


def create_catalogue_router(connection_factory):
    router = APIRouter(prefix="/api")

    @router.get("/canonical-columns/{identifier}/lob-default")
    def lob_default(identifier: str):
        from app.db.lob_defaults import resolve_default

        with connection_factory() as connection:
            db.lock_catalogue(connection, "Shared")
            return resolve_default(db.get_record(connection, identifier), db.list_lobs(connection))

    @router.get("/catalogue/version")
    def current():
        with connection_factory() as connection:
            return db.current_version(connection)

    @router.get("/catalogue/versions")
    def history():
        with connection_factory() as connection:
            return db.versions(connection)

    @router.get("/catalogue/versions/{identifier}")
    def version_detail(identifier: UUID):
        with connection_factory() as connection:
            records = db.versions(connection, str(identifier), details=True)
            if not records:
                raise HTTPException(404, "Catalogue version was not found.")
            return records[0]

    @router.post("/catalogue/import")
    async def import_catalogue(
        file: Annotated[UploadFile, File()],
        format: Literal["csv", "json"],
        output_schema_id: str | None = None,
    ):
        try:
            records, targets = parse_import(await file.read(5 * 1024 * 1024 + 1), format)
        finally:
            await file.close()
        with connection_factory() as connection:
            return db.save_records(
                connection,
                records,
                import_operation=True,
                output_schema_id=output_schema_id,
                lob_records=targets,
            )

    @router.get("/catalogue/export")
    def export_catalogue(
        format: Literal["csv", "json"],
        kind: Literal["canonical", "lob"] = "canonical",
        output_schema_id: str | None = None,
    ):
        with connection_factory() as connection:
            # One coherent configuration and version even while another client saves.
            db.lock_catalogue(connection, "Shared")
            records = [
                editable(record, kind)
                for record in (
                    db.list_canonicals(connection, output_schema_id=output_schema_id)
                    if kind == "canonical"
                    else [
                        t
                        for t in db.list_lobs(connection, output_schema_id=output_schema_id)
                        if not t.get("vector_canonical_id")
                    ]
                )
            ]
            version = db.current_version(connection)
            payload = {
                **version,
                "exported_at": datetime.now(timezone.utc),
                "canonical_columns" if kind == "canonical" else "lob_targets": records,
            }
        content = (
            json.dumps(jsonable_encoder(payload), ensure_ascii=False, indent=2)
            if format == "json"
            else render_csv(records, CANONICAL_FIELDS if kind == "canonical" else LOB_FIELDS)
        )
        return Response(
            content,
            media_type="application/json" if format == "json" else "text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="catalogue-{kind}.{format}"',
                "Cache-Control": "no-store",
            },
        )

    def register(kind, path):
        @router.get(path + "/{identifier}")
        def detail(identifier: str):
            with connection_factory() as connection:
                return db.get_record(connection, identifier, kind)

        @router.post(path, status_code=201)
        def create(payload: Annotated[dict, Body()], output_schema_id: str | None = None):
            targets = []
            if kind == "canonical" and "lob_target" in payload:
                payload = payload.copy()
                target = validate_record(payload.pop("lob_target"), "lob")
                if not target["active"]:
                    raise HTTPException(422, "The new default LOB target must be active.")
                targets.append(target)
                payload["default_lob_target_id"] = target["lob_target_id"]
                payload["valid_lob_target_ids"] = [target["lob_target_id"]]
            record = validate_record(payload, kind)
            with connection_factory() as connection:
                return db.save_records(
                    connection,
                    [record],
                    kind,
                    True,
                    f"Added {record['canonical_id' if kind == 'canonical' else 'lob_target_id']}",
                    output_schema_id=output_schema_id,
                    lob_records=targets,
                )

        @router.put(path + "/{identifier}")
        def update(
            identifier: str, payload: Annotated[dict, Body()], output_schema_id: str | None = None
        ):
            record = validate_record(payload, kind)
            key = "canonical_id" if kind == "canonical" else "lob_target_id"
            if record[key] != identifier:
                raise HTTPException(422, f"{key} is immutable and must match the URL.")
            with connection_factory() as connection:
                db.get_record(connection, identifier, kind)
                return db.save_records(
                    connection,
                    [record],
                    kind,
                    summary=f"Updated {identifier}",
                    output_schema_id=output_schema_id,
                )

        @router.post(path + "/{identifier}/{action}")
        def activate(identifier: str, action: Literal["activate", "deactivate"]):
            with connection_factory() as connection:
                try:
                    db.lock_catalogue(connection)
                    payload = editable(db.get_record(connection, identifier, kind), kind)
                    payload["active"] = action == "activate"
                    return db.save_records(
                        connection,
                        [validate_record(payload, kind)],
                        kind,
                        summary=f"{action.capitalize()} {identifier}",
                    )
                except Exception:
                    connection.rollback()
                    raise

    register("canonical", "/canonical-columns")
    register("lob", "/lob-targets")
    return router

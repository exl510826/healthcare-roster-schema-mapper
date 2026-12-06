from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, Field

from app.output_schema.catalogue import list_schemas, schema_details
from app.output_schema.versions import (
    IMPORT_SIZE,
    create_output_format,
    import_output_version,
    select_output_version,
)


class NewOutputFormat(BaseModel):
    source_lob: str = Field(max_length=60)
    schema_name: str = Field(max_length=120)


def create_output_schema_router(connection_factory):
    router = APIRouter(prefix="/api/output-schemas")

    @router.get("")
    def schemas(include_inactive: bool = False):
        with connection_factory() as connection:
            return list_schemas(
                connection, active_only=not include_inactive, upload_ready=not include_inactive
            )

    @router.post("", status_code=201)
    def create(request: NewOutputFormat):
        with connection_factory() as connection:
            return create_output_format(connection, request.source_lob, request.schema_name)

    @router.post("/import", status_code=201)
    def import_version(
        file: Annotated[UploadFile, File()],
        source_lob: Annotated[str, Form(max_length=60)] = "MEDICAID",
        schema_name: Annotated[str | None, Form(max_length=120)] = None,
    ):
        try:
            content = file.file.read(IMPORT_SIZE + 1)
        finally:
            file.file.close()
        with connection_factory() as connection:
            return import_output_version(connection, content, source_lob, schema_name)

    @router.post("/{identifier}/activate")
    def activate(identifier: str):
        with connection_factory() as connection:
            result = select_output_version(connection, identifier, actor_type="user")
            connection.commit()
            return result

    @router.get("/{identifier}")
    def details(identifier: str):
        with connection_factory() as connection:
            return schema_details(connection, identifier)

    return router

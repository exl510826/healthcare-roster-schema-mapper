from typing import Annotated

from fastapi import APIRouter, File, UploadFile

from app.output_schema.catalogue import list_schemas, schema_details
from app.output_schema.versions import IMPORT_SIZE, import_output_version, select_output_version


def create_output_schema_router(connection_factory):
    router = APIRouter(prefix="/api/output-schemas")

    @router.get("")
    def schemas(include_inactive: bool = False):
        with connection_factory() as connection:
            return list_schemas(connection, active_only=not include_inactive)

    @router.post("/import", status_code=201)
    def import_version(file: Annotated[UploadFile, File()]):
        try:
            content = file.file.read(IMPORT_SIZE + 1)
        finally:
            file.file.close()
        with connection_factory() as connection:
            return import_output_version(connection, content)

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

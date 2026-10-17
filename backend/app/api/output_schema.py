from fastapi import APIRouter, HTTPException

from app.output_schema.catalogue import list_schemas, schema_details


def create_output_schema_router(connection_factory):
    router = APIRouter(prefix="/api/output-schemas")

    @router.get("")
    def schemas():
        with connection_factory() as connection:
            return list_schemas(connection)

    @router.get("/{identifier}")
    def details(identifier: str):
        with connection_factory() as connection:
            result = schema_details(connection, identifier)
            if not result:
                raise HTTPException(404, "Output schema was not found.")
            return result

    return router

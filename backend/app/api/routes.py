from collections.abc import Callable
from typing import Literal

import pyodbc
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.db.catalogue import list_canonicals, list_lobs
from app.db.diagnostics import DATABASE_HELP, log_database_error
from app.db.queries import (
    check_database,
    fetch_active_canonical_columns,
    fetch_active_lob_targets,
)
from app.validation.contracts import LobTarget


def create_router(connection_factory: Callable) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/health")
    def health():
        try:
            with connection_factory() as connection:
                check_database(connection)
        except pyodbc.Error as error:
            log_database_error(error)
            return JSONResponse(
                status_code=503,
                content={
                    "status": "error",
                    "database": "disconnected",
                    "detail": DATABASE_HELP,
                },
            )
        return {"status": "ok", "database": "connected", "version": "0.1.0"}

    def read_catalogue(query: Callable) -> list[dict]:
        try:
            with connection_factory() as connection:
                return query(connection)
        except pyodbc.Error as error:
            log_database_error(error)
            raise HTTPException(status_code=503, detail=DATABASE_HELP) from None

    @router.get("/canonical-columns")
    def canonical_columns(
        q: str = "",
        active: Literal["all", "true", "false"] | None = None,
        domain: str = "",
        data_type: str = "",
        lob: str = "",
        output_schema_id: str | None = None,
    ):
        if active is None and not any((q, domain, data_type, lob, output_schema_id)):
            return read_catalogue(fetch_active_canonical_columns)
        return read_catalogue(
            lambda connection: list_canonicals(
                connection, q, active or "true", domain, data_type, lob, output_schema_id
            )
        )

    @router.get("/lob-targets", response_model=list[LobTarget])
    def lob_targets(
        q: str = "",
        active: Literal["all", "true", "false"] | None = None,
        output_schema_id: str | None = None,
    ):
        if active is None and not (q or output_schema_id):
            return read_catalogue(fetch_active_lob_targets)
        return read_catalogue(
            lambda connection: list_lobs(connection, q, active or "true", output_schema_id)
        )

    return router

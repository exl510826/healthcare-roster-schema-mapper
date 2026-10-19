from collections.abc import Callable
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.db.mapping_decisions import get_mapping_workspace, save_mapping_decisions
from app.services.extraction_state import extraction_guard
from app.services.mapping_export import export_mapping_rows, render_mapping_export
from app.validation.mapping import SaveDecisions


def create_mapping_router(
    connection_factory: Callable, semantic_embed=None, evidence_secret=None
) -> APIRouter:
    router = APIRouter(prefix="/api/files", tags=["Manual mapping"])
    route = "/{file_id}/sheets/{sheet_id}/mapping"
    guard = extraction_guard(connection_factory)

    @router.get(route)
    def workspace(file_id: UUID, sheet_id: UUID, context: dict = Depends(guard)):
        with connection_factory() as connection:
            return get_mapping_workspace(
                connection, str(file_id), str(sheet_id), expected_revision=context["revision"]
            )

    @router.put(route)
    def save(
        file_id: UUID,
        sheet_id: UUID,
        request: SaveDecisions,
        expected_revision: int | None = Query(None, ge=1),
        expected_header_row: int | None = Query(None, ge=0),
    ):
        return process(
            file_id,
            sheet_id,
            request,
            False,
            guard(file_id, sheet_id, expected_revision, expected_header_row),
        )

    @router.post(route + "/evaluate-policy")
    def evaluate(
        file_id: UUID,
        sheet_id: UUID,
        request: SaveDecisions,
        expected_revision: int | None = Query(None, ge=1),
        expected_header_row: int | None = Query(None, ge=0),
    ):
        return process(
            file_id,
            sheet_id,
            request,
            True,
            guard(file_id, sheet_id, expected_revision, expected_header_row),
        )

    def process(file_id, sheet_id, request, dry_run, context):
        semantic_result = None
        evidence = {}
        from app.reasoning.provenance import verify_evidence

        for item in request["decisions"]:
            if item.get("recommendation_token"):
                value = verify_evidence(
                    item["recommendation_token"],
                    evidence_secret,
                    allow_expired=not item.get("accept_ai"),
                )
                if (
                    value["file_id"] != str(file_id)
                    or value["sheet_id"] != str(sheet_id)
                    or value["source_header_id"] != str(item["source_header_id"])
                ):
                    raise HTTPException(409, "AI evidence belongs to a different source header.")
                evidence[str(item["source_header_id"])] = value
        if any(
            item.get("accept_semantic") or item.get("accept_ai") for item in request["decisions"]
        ):
            from app.semantic.config import load_semantic_settings
            from app.semantic.retrieval import retrieve_sheet

            semantic_result = retrieve_sheet(
                connection_factory,
                str(file_id),
                str(sheet_id),
                load_semantic_settings(),
                semantic_embed,
                [
                    str(item["source_header_id"])
                    for item in request["decisions"]
                    if item.get("accept_semantic") or item.get("accept_ai")
                ],
            )
            available = {
                row["source_header_id"] for row in semantic_result["rows"] if row.get("candidates")
            }
            if any(
                str(item["source_header_id"]) not in available
                for item in request["decisions"]
                if item.get("accept_semantic") or item.get("accept_ai")
            ):
                raise HTTPException(
                    409,
                    "Semantic evidence is unavailable or changed. "
                    "Retrieve again or choose a manual mapping.",
                )
        with connection_factory() as connection:
            return save_mapping_decisions(
                connection,
                str(file_id),
                str(sheet_id),
                request["decisions"],
                semantic_result,
                evidence,
                dry_run=dry_run,
                approval_mode=request.get("approval_mode"),
                expected_revision=context["revision"],
            )

    @router.get(route + "/export")
    def export(
        file_id: UUID,
        sheet_id: UUID,
        format: Literal["csv", "json"] = "csv",
        context: dict = Depends(guard),
    ):
        with connection_factory() as connection:
            workspace = get_mapping_workspace(
                connection, str(file_id), str(sheet_id), expected_revision=context["revision"]
            )
        payload = render_mapping_export(export_mapping_rows(workspace), format)
        return Response(
            payload,
            media_type="text/csv" if format == "csv" else "application/json",
            headers={
                "Content-Disposition": f'attachment; filename="mappings-{sheet_id}.{format}"',
                "Cache-Control": "no-store",
            },
        )

    return router

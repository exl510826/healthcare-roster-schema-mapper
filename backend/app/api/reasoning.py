from uuid import UUID

from fastapi import APIRouter, Depends
from typing_extensions import TypedDict

from app.reasoning.config import load_reasoning_settings, public_settings
from app.reasoning.service import reason_header
from app.semantic.config import load_semantic_settings
from app.services.extraction_state import extraction_guard

ReasonRequest = TypedDict("ReasonRequest", {"source_header_id": UUID}, closed=True)


def create_reasoning_router(connection_factory, secret, embed=None, jev=None, qwen=None):
    router = APIRouter(prefix="/api", tags=["Human-reviewed AI recommendations"])
    settings = load_reasoning_settings()
    semantic = load_semantic_settings()
    guard = extraction_guard(connection_factory)

    @router.get("/reasoning/status")
    def status():
        # No paid calls or heavy model probes on UI refresh/startup.
        return {
            **public_settings(settings),
            "jev_key_configured": bool(settings["jev_key"]),
            "human_review_required": True,
        }

    @router.post("/files/{file_id}/sheets/{sheet_id}/reason")
    def reason(
        file_id: UUID, sheet_id: UUID, request: ReasonRequest, context: dict = Depends(guard)
    ):
        return reason_header(
            connection_factory,
            str(file_id),
            str(sheet_id),
            str(request["source_header_id"]),
            semantic,
            settings,
            secret,
            embed,
            jev,
            qwen,
        )

    return router

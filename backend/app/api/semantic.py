from uuid import UUID

from fastapi import APIRouter, Depends

from app.semantic.config import load_semantic_settings
from app.semantic.embeddings import UNAVAILABLE, embed_texts, model_health
from app.semantic.index import index_status, rebuild_index
from app.semantic.retrieval import retrieve_sheet
from app.services.extraction_state import extraction_guard


def create_semantic_router(connection_factory, embed=None):
    settings = load_semantic_settings()
    invoke = embed or embed_texts
    router = APIRouter(prefix="/api", tags=["Semantic candidates"])
    guard = extraction_guard(connection_factory)

    @router.get("/semantic/status")
    def status():
        with connection_factory() as connection:
            result = index_status(connection, settings)
        available = model_health(settings, invoke)
        return {
            **result,
            "index_status": result["status"],
            "status": result["status"] if available else "model_unavailable",
            "model_available": available,
            "message": result["message"] if available else UNAVAILABLE,
        }

    @router.post("/semantic/rebuild")
    def rebuild():
        return rebuild_index(connection_factory, settings, invoke)

    @router.post("/files/{file_id}/sheets/{sheet_id}/semantic/retrieve")
    def retrieve(file_id: UUID, sheet_id: UUID, context: dict = Depends(guard)):
        return retrieve_sheet(connection_factory, str(file_id), str(sheet_id), settings, invoke)

    return router

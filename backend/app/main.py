from collections.abc import Callable
from functools import partial
from secrets import token_bytes

from fastapi import FastAPI

from app.api.catalogue import create_catalogue_router
from app.api.history import create_history_router
from app.api.ingestion import create_ingestion_router, install_ingestion_errors
from app.api.mapping import create_mapping_router
from app.api.memory import create_memory_router
from app.api.output_schema import create_output_schema_router
from app.api.policy import create_policy_router
from app.api.reasoning import create_reasoning_router
from app.api.routes import create_router
from app.api.semantic import create_semantic_router
from app.api.sheet_workflow import create_sheet_workflow_router
from app.api.upload_limit import limit_upload_body
from app.config import Settings, load_settings
from app.db.connection import open_connection
from app.ingestion_config import IngestionSettings, load_ingestion_settings
from app.services.bulk_mapping import run_pending


def create_app(
    settings: Settings | None = None,
    connection_factory: Callable | None = None,
    ingestion_settings: IngestionSettings | None = None,
    semantic_embed: Callable | None = None,
    jev_invoke: Callable | None = None,
    qwen_invoke: Callable | None = None,
    jev_batch_invoke: Callable | None = None,
    qwen_batch_invoke: Callable | None = None,
):
    if connection_factory is None:
        configuration = settings if settings is not None else load_settings()
        connection_factory = partial(open_connection, configuration)
    app = FastAPI(title="Mapper Agent", version="0.1.0")
    app.include_router(create_router(connection_factory))
    app.include_router(create_catalogue_router(connection_factory))
    app.include_router(create_history_router(connection_factory))
    app.include_router(create_policy_router(connection_factory))
    app.include_router(create_output_schema_router(connection_factory))
    ingestion = ingestion_settings if ingestion_settings is not None else load_ingestion_settings()
    worker = partial(
        run_pending, connection_factory, embed=semantic_embed, jev=jev_invoke, qwen=qwen_invoke,
        jev_batch=jev_batch_invoke, qwen_batch=qwen_batch_invoke,
    )
    app.include_router(create_ingestion_router(connection_factory, ingestion, worker))
    evidence_secret = token_bytes(32)
    app.include_router(create_mapping_router(connection_factory, semantic_embed, evidence_secret))
    app.include_router(
        create_sheet_workflow_router(
            connection_factory,
            semantic_embed,
            jev_invoke,
            qwen_invoke,
            jev_batch_invoke,
            qwen_batch_invoke,
        )
    )
    app.include_router(create_memory_router(connection_factory))
    app.include_router(create_semantic_router(connection_factory, semantic_embed))
    app.include_router(
        create_reasoning_router(
            connection_factory, evidence_secret, semantic_embed, jev_invoke, qwen_invoke
        )
    )
    install_ingestion_errors(app)
    app.add_middleware(limit_upload_body, max_bytes=ingestion["max_upload_bytes"])
    return app

"""Isolated SQL/browser fixture. Never opens the working database or paid providers."""

import json
import os
import re
from pathlib import Path

from app.config import load_settings
from app.db.connection import open_connection
from app.ingestion_config import load_ingestion_settings
from app.main import create_app
from app.semantic.config import load_semantic_settings
from app.semantic.index import rebuild_index


def embed(texts, settings):
    result = []
    for text in texts:
        match = re.search(r"(?:Source header|Canonical column): ([^\n]+)", text)
        concept = (match[1] if match else text).lower()
        position = 0 if "specialty" in concept else 1 if "language" in concept else 2
        values = [0.0] * settings["dimension"]
        values[position] = 1.0
        result.append(values)
    return result


def qwen(messages, items, settings):
    data = json.loads(messages[1][1])
    result = {}
    for index, source in enumerate(data["headers"]):
        name = (
            "PROVIDER_SPECIALTY"
            if "specialty" in source["source"]["raw_header"].lower()
            else "PROVIDER_LANGUAGE"
        )
        candidate = next(c for c in items[index]["candidates"] if c["canonical_name"] == name)
        result[f"h{index}"] = {
            "decision": "map",
            "canonical_id": candidate["canonical_id"],
            "confidence": 0.9,
            "reasoning_summary": "Synthetic vector fixture; human review required.",
        }
    return result


def create_browser_app():
    settings = load_settings()
    if settings["database"] != "agent_parser_cr001_test":
        raise ValueError("Vector tests refuse the working database.")
    os.environ["LOCAL_ONLY"] = "true"
    os.environ["EMBEDDING_MODEL_REVISION"] = "synthetic-vector-fields-v1"

    def factory():
        return open_connection(settings)

    rebuild_index(factory, load_semantic_settings(), embed)
    storage = Path(__file__).resolve().parents[2] / ".local/vector-fields/uploads"
    app = create_app(
        settings=settings,
        ingestion_settings={**load_ingestion_settings(), "storage_dir": storage},
        semantic_embed=embed,
        qwen_batch_invoke=qwen,
        jev_batch_invoke=lambda *_: (_ for _ in ()).throw(AssertionError("Paid calls forbidden")),
    )

    @app.middleware("http")
    async def database_identity(request, call_next):
        response = await call_next(request)
        response.headers["X-Mapper-Test-Database"] = settings["database"]
        return response

    return app

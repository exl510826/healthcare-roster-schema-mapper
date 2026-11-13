"""Isolated CR-001 app: real SQL/APIs, synthetic model responses, no paid calls."""

import hashlib
import json
import os
from pathlib import Path

from app.config import load_settings
from app.ingestion_config import load_ingestion_settings
from app.main import create_app


def fixture_embeddings(texts, settings):
    values = []
    for text in texts:
        lowered = text.lower()
        concept = next(
            (
                word
                for word in ["npi", "first name", "last name", "tax id", "birth"]
                if word in lowered or (word == "npi" and "national provider identifier" in lowered)
            ),
            None,
        )
        position = int.from_bytes(hashlib.sha256((concept or text).encode()).digest()[:4], "little")
        vector = [0.0] * settings["dimension"]
        vector[position % settings["dimension"]] = 1.0
        values.append(vector)
    return values


def fixture_qwen(messages, candidates, settings):
    source = json.loads(messages[1][1])["source"]["normalized_header"]
    selected = next(
        (c for c in candidates if "npi" in source and c["canonical_name"] == "PROVIDER_NPI"),
        candidates[0],
    )
    return {
        "decision": "map",
        "canonical_id": selected["canonical_id"],
        "confidence": 0.91,
        "reasoning_summary": "Synthetic CR-001 bounded response; human review required.",
    }


def create_browser_app():
    settings = load_settings()
    os.environ["EMBEDDING_MODEL_REVISION"] = "synthetic-cr001-fixture-v1"
    if settings["database"] != "agent_parser_cr001_test":
        raise ValueError("CR-001 tests refuse to connect to the working database.")
    os.environ["LOCAL_ONLY"] = "true"
    if os.environ.get("CR001_LEGACY") == "1":
        from app.db.catalogue import create_version, lock_catalogue
        from app.db.connection import open_connection

        with open_connection(settings) as connection:
            lock_catalogue(connection)
            connection.execute(
                "UPDATE agent_mapper.lob_targets SET active=1 "
                "WHERE lob_target_id='synthetic.demographics'"
            )
            connection.execute(
                "UPDATE agent_mapper.canonical_columns SET active=1,"
                "default_lob_target_id='synthetic.demographics' WHERE canonical_id IN "
                "('synthetic.member_id','synthetic.member_first_name',"
                "'synthetic.member_last_name','synthetic.member_date_of_birth',"
                "'synthetic.provider_npi')"
            )
            create_version(connection, "Isolated legacy browser fixture catalogue")
            connection.commit()
    storage = Path(__file__).resolve().parents[2] / ".local/cr001-tests/uploads"
    counters = {"embedding": 0, "qwen": 0, "jev": 0}

    def embed(texts, config):
        counters["embedding"] += 1
        return fixture_embeddings(texts, config)

    def qwen(messages, candidates, config):
        counters["qwen"] += 1
        return fixture_qwen(messages, candidates, config)

    app = create_app(
        settings=settings,
        ingestion_settings={**load_ingestion_settings(), "storage_dir": storage},
        semantic_embed=embed,
        jev_invoke=lambda *_: (_ for _ in ()).throw(AssertionError("Hosted inference forbidden")),
        qwen_invoke=qwen,
    )

    @app.middleware("http")
    async def test_database_header(request, call_next):
        response = await call_next(request)
        response.headers["X-Mapper-Test-Database"] = settings["database"]
        return response

    @app.get("/api/cr001/evidence")
    def evidence():
        from app.db.connection import open_connection

        with open_connection(settings) as connection:
            tables = connection.execute(
                "SELECT name FROM sys.tables WHERE schema_id=SCHEMA_ID('agent_mapper')"
            ).fetchall()
            counts = {
                name: connection.execute(
                    f"SELECT COUNT_BIG(*) FROM agent_mapper.[{name}]"
                ).fetchone()[0]
                for (name,) in tables
            }
        return {"database": settings["database"], "models": counters, "tables": counts}

    return app

"""Isolated real SQL/API app with explicitly synthetic batch provider responses."""

import json
import os
from pathlib import Path

from app.config import load_settings
from app.ingestion_config import load_ingestion_settings
from app.main import create_app
from tests.cr001_browser import fixture_embeddings


def create_browser_app():
    settings = load_settings()
    os.environ["EMBEDDING_MODEL_REVISION"] = "synthetic-cr001-fixture-v1"
    if settings["database"] != "agent_parser_cr001_test":
        raise ValueError("Follow-up tests refuse the working database.")
    fake_jev_enabled = os.environ.get("FOLLOWUP_FAKE_JEV") == "1"
    os.environ["LOCAL_ONLY"] = "false" if fake_jev_enabled else "true"
    counters = {"jev_batches": [], "qwen_batches": [], "embeddings": 0}

    def embed(texts, config):
        counters["embeddings"] += 1
        return fixture_embeddings(texts, config)

    def jev(payload, items, config, request_id):
        if not fake_jev_enabled:
            raise AssertionError("Hosted calls forbidden")
        counters["jev_batches"].append([i["source_header_id"] for i in items])
        answers = {}
        for index, item in enumerate(items):
            options = [c["canonical_id"] for c in item["candidates"]] + [
                "NO_VALID_MAPPING",
                "NEEDS_REVIEW",
            ]
            choice = (
                "NEEDS_REVIEW"
                if "vendor" in item["header"]["normalized_header"].lower()
                else item["candidates"][0]["canonical_id"]
            )
            answers[f"h{index}"] = {
                "type": "choice",
                "choice": choice,
                "probabilities": {
                    o: 0.96 if o == choice else 0.04 / (len(options) - 1) for o in options
                },
            }
        return {"model": "synthetic-jev-batch", "answers": answers, "usage": {"input_tokens": 100}}

    def qwen(messages, items, config):
        counters["qwen_batches"].append([i["source_header_id"] for i in items])
        if any("deadlineprobe" in item["header"]["normalized_header"].lower() for item in items):
            raise TimeoutError("Synthetic deadline fixture; no live inference")
        outcomes = {}
        for index, item in enumerate(items):
            header = item["header"]["normalized_header"].lower()
            expected = (
                "PROVIDER_NPI"
                if "npi" in header
                else "PROVIDER_FIRST_NAME"
                if "first" in header
                else None
            )
            selected = next(
                (c for c in item["candidates"] if c["canonical_name"] == expected), None
            )
            outcomes[f"h{index}"] = {
                "decision": "map" if selected else "no_valid_mapping",
                "canonical_id": selected["canonical_id"] if selected else None,
                "confidence": 0.91,
                "reasoning_summary": "Synthetic batch fixture; human review required.",
            }
        return outcomes

    app = create_app(
        settings=settings,
        ingestion_settings={
            **load_ingestion_settings(),
            "storage_dir": Path(__file__).resolve().parents[2] / ".local/cr002-followup/uploads",
        },
        semantic_embed=embed,
        jev_batch_invoke=jev,
        qwen_batch_invoke=qwen,
    )

    @app.middleware("http")
    async def identity(request, call_next):
        response = await call_next(request)
        response.headers["X-Mapper-Test-Database"] = settings["database"]
        return response

    @app.get("/api/cr002-followup/evidence")
    def evidence():
        return {
            "database": settings["database"],
            "providers_are_synthetic": True,
            "counts": json.loads(json.dumps(counters)),
        }

    return app

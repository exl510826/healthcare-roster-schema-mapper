import httpx

from app.db.catalogue import current_version
from app.db.lob_defaults import defaults_for_catalogue
from app.reasoning.jev import build_jev_payload, invoke_jev
from app.reasoning.qwen_ollama import decide_qwen
from app.reasoning.qwen_prompt import build_qwen_prompt
from app.semantic.embeddings import model_health
from app.semantic.index import index_status


def check_readiness(connection_factory, semantic, settings, probe_models=False, check_jev=False):
    result = {
        "jev_key_configured": bool(settings["jev_key"]),
        "jev_access": "not_probed",
        "qwen_invocation": "not_probed",
        "embedding_invocation": "not_probed",
    }
    try:
        with connection_factory() as connection:
            version = current_version(connection)
            status = index_status(connection, semantic)
            defaults = defaults_for_catalogue(connection)
            result.update(
                sql_server="connected",
                catalogue_version=version["version_number"],
                semantic_index=status["status"],
                invalid_lob_defaults=[
                    key for key, info in defaults.items() if info["lob_default_warning"]
                ],
            )
    except Exception:
        result.update(sql_server="unavailable", semantic_index="unavailable")
    try:
        response = httpx.get(settings["base_url"].rstrip("/") + "/api/tags", timeout=5)
        response.raise_for_status()
        models = {item["name"] for item in response.json()["models"]}
        result.update(
            ollama="reachable",
            qwen_installed=settings["model"] in models,
            embedding_installed=semantic["model"] in models,
        )
    except Exception:
        result.update(ollama="unavailable", qwen_installed=False, embedding_installed=False)
    synthetic = {
        "raw_header": "Member identifier",
        "normalized_header": "member identifier",
        "inferred_data_type": "string",
    }
    candidates = [
        {
            "canonical_id": "synthetic.member_id",
            "canonical_name": "MEMBER_ID",
            "description": "Member identifier",
            "business_definition": "Member identifier",
            "domain": "Member",
            "data_type": "string",
            "aliases": [],
            "abbreviations": [],
            "negative_keywords": [],
            "rank": 1,
            "similarity_score": 0.5,
        }
    ]
    if check_jev:
        jev = invoke_jev(
            build_jev_payload(synthetic, {}, candidates, settings), candidates, settings
        )
        result.update(jev_access=jev["status"], jev_model=jev.get("model"))
    if probe_models:
        result["embedding_invocation"] = model_health(semantic)
        qwen = decide_qwen(
            build_qwen_prompt(synthetic, {}, candidates, {"status": "not_probed"}),
            candidates,
            settings,
        )
        result["qwen_invocation"] = qwen["status"] == "ok"
    configured = (
        result.get("sql_server") == "connected"
        and result.get("semantic_index") == "ready"
        and result.get("qwen_installed")
        and result.get("embedding_installed")
        and not result.get("invalid_lob_defaults")
    )
    result["status"] = "ready" if configured else "not_ready"
    if probe_models and (
        result["qwen_invocation"] is not True or result["embedding_invocation"] is not True
    ):
        result["status"] = "not_ready"
    result["live_invocation_verified"] = bool(probe_models and result["status"] == "ready")
    return result

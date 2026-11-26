import os
from pathlib import Path

from dotenv import dotenv_values

from app.config import ENV_FILE
from app.semantic.config import load_semantic_settings

TYPESAFE_JEV_BASE_URL = "https://api.typesafe.ai"


def load_reasoning_settings(environment=None):
    supplied = os.environ if environment is None else environment
    secrets_path = Path(supplied.get("PHASE8_ENV_FILE", ENV_FILE.parent / "backend.env"))
    values = {**dotenv_values(ENV_FILE), **dotenv_values(secrets_path), **supplied}
    semantic = load_semantic_settings(values)
    result = {
        "local_only": str(values.get("LOCAL_ONLY", "false")).lower() == "true",
        "jev_enabled": str(values.get("JEV_ENABLED", "true")).lower() == "true",
        "jev_key": values.get("TYPESAFE_API_KEY", ""),
        "jev_base_url": values.get("JEV_BASE_URL", TYPESAFE_JEV_BASE_URL).rstrip("/"),
        "jev_model": values.get("JEV_MODEL", "jev-latest"),
        "threshold": float(values.get("JEV_QWEN_ESCALATION_THRESHOLD", "0.80")),
        "margin": float(values.get("JEV_QWEN_ESCALATION_MARGIN", "0.10")),
        "jev_timeout": float(values.get("JEV_TIMEOUT_SECONDS", "20")),
        "base_url": semantic["base_url"],
        "model": values.get("SLM_MODEL", "qwen3:8b"),
        "prompt_version": values.get("SLM_PROMPT_VERSION", "v1"),
        "temperature": float(values.get("SLM_TEMPERATURE", "0")),
        "retries": int(values.get("SLM_MAX_RETRIES", "1")),
        "timeout": float(values.get("SLM_TIMEOUT_SECONDS", "180")),
        "num_ctx": int(values.get("SLM_CONTEXT_LENGTH", "4096")),
        "num_predict": int(values.get("SLM_MAX_TOKENS", "2048")),
        "keep_alive": int(values.get("SLM_KEEP_ALIVE_SECONDS", "0")),
        "batch_enabled": str(values.get("MAPPING_BATCH_ENABLED", "true")).lower() == "true",
        "jev_batch_size": int(values.get("JEV_BATCH_SIZE", "4")),
        "qwen_batch_size": int(values.get("QWEN_BATCH_SIZE", "3")),
    }
    if result["local_only"]:
        result["jev_enabled"] = False
    if not 1 <= result["jev_batch_size"] <= 8 or not 1 <= result["qwen_batch_size"] <= 5:
        raise ValueError("JEV_BATCH_SIZE must be 1..8 and QWEN_BATCH_SIZE must be 1..5.")
    if result["jev_base_url"] != TYPESAFE_JEV_BASE_URL:
        raise ValueError(f"JEV_BASE_URL must be {TYPESAFE_JEV_BASE_URL}.")
    if not 0 <= result["threshold"] <= 1 or not 0 <= result["margin"] <= 1:
        raise ValueError("JEV routing threshold and margin must be between 0 and 1.")
    if (
        result["model"].split(":")[0] != "qwen3"
        or not result["model"].split(":")[-1].startswith("8b")
        or result["prompt_version"] != "v1"
        or result["temperature"] != 0
        or result["retries"] != 1
        or not 1 <= result["jev_timeout"] <= 60
        or not 1 <= result["timeout"] <= 600
        or not 2048 <= result["num_ctx"] <= 16384
        or not 128 <= result["num_predict"] <= 8192
        or not 0 <= result["keep_alive"] <= 3600
    ):
        raise ValueError("Invalid Phase 8 Qwen baseline configuration.")
    return result


def public_settings(settings):
    return {key: value for key, value in settings.items() if key != "jev_key"}

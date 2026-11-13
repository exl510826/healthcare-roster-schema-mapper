import os
from urllib.parse import urlparse

from dotenv import dotenv_values

from app.config import ENV_FILE

DOCUMENT_VERSION = "v1"
INSTRUCTION_VERSION = "v3-header-rrf10"
RETRIEVAL_VERSION = "bm25-cosine-rrf-v1"
RETRIEVAL_WINDOW = 10
RRF_CONSTANT = 60
INSTRUCTION = (
    "Retrieve the canonical healthcare roster column that best represents "
    "the source column and its context."
)


def load_semantic_settings(environment=None):
    values = {**dotenv_values(ENV_FILE), **(os.environ if environment is None else environment)}
    settings = {
        "base_url": values.get("OLLAMA_BASE_URL", "http://localhost:11434"),
        "model": values.get("EMBEDDING_MODEL", "qwen3-embedding:0.6b"),
        "revision": values.get("EMBEDDING_MODEL_REVISION", "ac6da0dfba84"),
        "dimension": int(values.get("EMBEDDING_DIMENSION", "1024")),
        "top_k": int(values.get("SEMANTIC_TOP_K", "5")),
        "timeout": float(values.get("EMBEDDING_TIMEOUT_SECONDS", "120")),
        "keep_alive": int(values.get("EMBEDDING_KEEP_ALIVE_SECONDS", "0")),
    }
    url = urlparse(settings["base_url"])
    if (
        url.scheme not in {"http", "https"}
        or url.hostname not in {"localhost", "127.0.0.1", "::1"}
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise ValueError("OLLAMA_BASE_URL must address a local loopback Ollama service.")
    if (
        not 1 <= settings["dimension"] <= 4096
        or not 1 <= settings["top_k"] <= 10
        or not 0 < settings["timeout"] <= 300
    ):
        raise ValueError("Invalid semantic dimension, Top-K, or timeout configuration.")
    if any(not settings[key] or len(settings[key]) > 200 for key in ("model", "revision")):
        raise ValueError(
            "Embedding model and revision must be nonempty and at most 200 characters."
        )
    if not 0 <= settings["keep_alive"] <= 3600:
        raise ValueError("EMBEDDING_KEEP_ALIVE_SECONDS must be between 0 and 3600.")
    return settings

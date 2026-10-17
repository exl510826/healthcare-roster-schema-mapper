"""The only model invocation boundary: LangChain → loopback Ollama."""

from app.semantic.similarity import normalize_vector


def embed_texts(texts, settings):
    from langchain_ollama import OllamaEmbeddings

    model = OllamaEmbeddings(
        model=settings["model"],
        base_url=settings["base_url"],
        dimensions=settings["dimension"],
        keep_alive=settings["keep_alive"],
        client_kwargs={"timeout": settings["timeout"]},
        num_ctx=8192,
    )
    values = model.embed_documents(texts)
    if len(values) != len(texts):
        raise ValueError("Embedding response has an invalid vector count.")
    return [normalize_vector(value, settings["dimension"]) for value in values]


def model_health(settings, embed=embed_texts):
    try:
        embed(
            ["Healthcare roster canonical column."],
            {**settings, "timeout": min(settings["timeout"], 30)},
        )
        return True
    except Exception:
        # Provider exceptions can contain the input; never log or expose their text.
        return False


UNAVAILABLE = (
    "Semantic retrieval unavailable. Check local Ollama, the configured embedding model, "
    "timeout and dimension; then rebuild the index if needed."
)

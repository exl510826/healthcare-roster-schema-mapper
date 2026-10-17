"""Local model calls exclusively through LangChain; discard hidden reasoning immediately."""

from app.reasoning.qwen_schema import output_schema, validate_qwen_output


def local_model_revision(settings):
    """Read model identity locally; no inference, paid API, or sample values."""
    import httpx

    try:
        response = httpx.get(settings["base_url"] + "/api/tags", timeout=2)
        response.raise_for_status()
        return next(
            item["digest"]
            for item in response.json()["models"]
            if item.get("name") == settings["model"]
        )
    except (httpx.HTTPError, KeyError, TypeError, ValueError, StopIteration):
        return None


def invoke_local_qwen(messages, candidates, settings):
    from langchain_ollama import ChatOllama

    model = ChatOllama(
        model=settings["model"],
        base_url=settings["base_url"],
        temperature=0,
        reasoning=True,
        format=output_schema(candidates),
        keep_alive=settings["keep_alive"],
        num_ctx=settings["num_ctx"],
        num_predict=settings["num_predict"],
        client_kwargs={"timeout": settings["timeout"]},
    )
    response = model.invoke(messages)
    # Never serialize/log AIMessage or additional_kwargs (contains thinking).
    return response.content


def decide_qwen(messages, candidates, settings, invoke=None):
    invoke = invoke or invoke_local_qwen
    for attempt in range(settings["retries"] + 1):
        try:
            value = invoke(messages, candidates, settings)
        except Exception:
            return {
                "status": "unavailable",
                "decision": "needs_review",
                "canonical_id": None,
                "reasoning_summary": "Local Qwen unavailable; select a candidate manually.",
            }
        try:
            return {
                "status": "ok",
                **validate_qwen_output(value, candidates),
                "model_revision": local_model_revision(settings)
                if invoke is invoke_local_qwen
                else None,
            }
        except (ValueError, TypeError, KeyError):
            if attempt < settings["retries"]:
                messages = [
                    *messages,
                    (
                        "human",
                        "The response failed validation. Return only "
                        "the required JSON schema with a supplied candidate or abstention.",
                    ),
                ]
    return {
        "status": "invalid",
        "decision": "needs_review",
        "canonical_id": None,
        "reasoning_summary": "Local Qwen output failed validation; human review is required.",
    }

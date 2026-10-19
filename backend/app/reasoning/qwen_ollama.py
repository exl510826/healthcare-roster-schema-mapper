"""Local model calls exclusively through LangChain; discard hidden reasoning immediately."""

import asyncio
import time

import httpx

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


def qwen_request(messages, schema, settings):
    """Record the exact prompt, structured answer schema, and effective generation settings."""
    return {
        "model": settings["model"],
        "messages": [
            {"role": "user" if role == "human" else role, "content": text}
            for role, text in messages
        ],
        "format": schema,
        "think": True,
        "stream": False,
        "options": {
            "temperature": 0,
            "num_ctx": settings["num_ctx"],
            "num_predict": settings["num_predict"],
        },
        "keep_alive": settings["keep_alive"],
    }


async def _invoke_with_deadline(messages, schema, settings):
    from langchain_ollama import ChatOllama

    # Cancellation closes the HTTP transport; no abandoned inference thread can
    # continue holding this worker. Non-streaming also avoids idle-timeout resets.
    async with asyncio.timeout(settings["timeout"]):
        async with httpx.AsyncHTTPTransport(retries=0) as transport:
            model = ChatOllama(
                model=settings["model"],
                base_url=settings["base_url"],
                temperature=0,
                reasoning=True,
                format=schema,
                keep_alive=settings["keep_alive"],
                num_ctx=settings["num_ctx"],
                num_predict=settings["num_predict"],
                client_kwargs={"timeout": settings["timeout"]},
                async_client_kwargs={"transport": transport},
            )
            response = await model.ainvoke(messages, stream=False)
            # Never retain AIMessage/additional_kwargs (private model thinking).
            return response.content


def invoke_qwen(messages, schema, settings):
    return asyncio.run(_invoke_with_deadline(messages, schema, settings))


def invoke_local_qwen(messages, candidates, settings):
    return invoke_qwen(messages, output_schema(candidates), settings)


def decide_qwen(messages, candidates, settings, invoke=None):
    invoke = invoke or invoke_local_qwen
    deadline = time.monotonic() + settings["timeout"]
    for attempt in range(settings["retries"] + 1):
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            value = invoke(messages, candidates, {**settings, "timeout": remaining})
        except (TimeoutError, httpx.TimeoutException):
            return {
                "status": "timeout",
                "attempt_count": attempt + 1,
                "decision": "needs_review",
                "canonical_id": None,
                "reasoning_summary": "Qwen reached its total time limit; review or retry manually.",
            }
        except Exception:
            return {
                "status": "unavailable",
                "attempt_count": attempt + 1,
                "decision": "needs_review",
                "canonical_id": None,
                "reasoning_summary": "Local Qwen unavailable; select a candidate manually.",
            }
        try:
            return {
                "status": "ok",
                "attempt_count": attempt + 1,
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
        "attempt_count": settings["retries"] + 1,
        "decision": "needs_review",
        "canonical_id": None,
        "reasoning_summary": "Local Qwen output failed validation; human review is required.",
    }

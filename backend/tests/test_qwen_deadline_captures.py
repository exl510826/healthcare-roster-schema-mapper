"""No live providers: exercise real LangChain HTTP deadline and private-output filtering."""

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from app.reasoning.batch import qwen_results
from app.reasoning.qwen_ollama import invoke_qwen
from app.services.model_calls import model_calls_document, visible_response
from tests.test_batch_reasoning import config, items


def test_real_langchain_http_has_total_deadline_and_closes_connection():
    import socket
    import threading
    from concurrent.futures import ThreadPoolExecutor

    configured = config()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(5)
    observed = {}
    disconnected = threading.Event()

    def server():
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(3)
            received = b""
            while b"\r\n\r\n" not in received:
                received += conn.recv(65536)
            head, body = received.split(b"\r\n\r\n", 1)
            length = next(
                int(line.split(b":", 1)[1])
                for line in head.split(b"\r\n")
                if line.lower().startswith(b"content-length:")
            )
            while len(body) < length:
                body += conn.recv(65536)
            observed.update(json.loads(body))
            # Send data periodically: an idle read timeout alone would never expire.
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
            )
            try:
                for _ in range(100):
                    conn.sendall(b"1\r\n \r\n")
                    time.sleep(0.03)
            except (OSError, ConnectionError):
                disconnected.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(server)
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            invoke_qwen(
                [("human", "Synthetic header")],
                {"type": "object"},
                {
                    **configured,
                    "base_url": f"http://127.0.0.1:{listener.getsockname()[1]}",
                    "timeout": 0.5,
                },
            )
        assert time.monotonic() - started < 2.5
        assert disconnected.wait(3), "Cancellation must close the live HTTP connection"
        future.result(timeout=5)
    listener.close()
    assert observed["stream"] is False and observed["think"] is True
    assert observed["messages"][0]["content"] == "Synthetic header"


def test_deadline_cancels_provider_coroutine(monkeypatch):
    import langchain_ollama

    cancelled = []

    async def ainvoke(*_, **kwargs):
        assert kwargs["stream"] is False
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.append(True)

    monkeypatch.setattr(
        langchain_ollama, "ChatOllama", lambda **_: SimpleNamespace(ainvoke=ainvoke)
    )
    with pytest.raises(TimeoutError):
        invoke_qwen([], {}, {**config(), "timeout": 0.02})
    assert cancelled == [True]


def test_batch_timeout_is_not_automatically_retried_and_capture_is_finished():
    calls = []
    captures = []

    def slow(*_):
        calls.append(1)
        raise TimeoutError("PRIVATE provider error")

    result, requests = qwen_results(
        items(2),
        {},
        config(),
        slow,
        "synthetic",
        lambda phase, value: captures.append((phase, value)),
    )
    assert calls == [1] and len(requests) == 1
    assert all(v["status"] == "timeout" for v in result.values())
    assert [p for p, _ in captures] == ["start", "finish"]
    assert captures[0][1]["request"]["stream"] is False
    assert captures[1][1]["status"] == "timeout"
    assert "PRIVATE provider error" not in str(captures)


def test_invalid_retry_shares_one_deadline(monkeypatch):
    from app.reasoning import batch

    # First response consumes almost the entire budget; no new full timeout is granted.
    settings = {**config(), "timeout": 1}
    now = [0]
    monkeypatch.setattr(batch.time, "monotonic", lambda: now[0])
    budgets = []

    def invoke(_, pending, settings):
        budgets.append(settings["timeout"])
        now[0] += 0.7
        return "invalid json"

    result, _ = qwen_results(items(1), {}, settings, invoke, "shared")
    assert budgets == pytest.approx([1, 0.3])
    assert all(v["decision"] == "needs_review" for v in result.values())


@pytest.mark.parametrize("value", ["<think>PRIVATE</think>", "{broken", None, ["PRIVATE"]])
def test_unstructured_qwen_output_is_never_retained(value):
    captured = visible_response("qwen", value, {"format": {"properties": {"h0": {}}}})
    assert "PRIVATE" not in str(captured) and "capture_note" in captured


def test_visible_answer_fields_only_and_no_private_metadata():
    request = {"format": {"properties": {"h0": {}}}}
    value = {
        "h0": {
            "decision": "map",
            "canonical_id": "npi",
            "confidence": 0.9,
            "reasoning_summary": "Header and sample format agree.",
            "thinking": "PRIVATE",
        },
        "reasoning_content": "PRIVATE",
    }
    assert "PRIVATE" not in json.dumps(visible_response("qwen", value, request))
    value["h0"]["reasoning_summary"] = "<think>PRIVATE</think>"
    assert visible_response("qwen", value, request)["h0"]["reasoning_summary"] is None
    response = visible_response(
        "jev",
        {
            "model": "jev",
            "answers": {
                "h0": {
                    "type": "choice",
                    "choice": "npi",
                    "probabilities": {"npi": 0.9, "NO_VALID_MAPPING": 0.1, "PRIVATE": 1},
                    "reasoning_content": "PRIVATE",
                }
            },
            "error": "SECRET",
            "usage": {"input_tokens": 23, "private": "PRIVATE"},
        },
        {"questions": {"h0": {"criteria": {"npi": "NPI", "NO_VALID_MAPPING": "none"}}}},
    )
    assert response["answers"]["h0"]["probabilities"] == {"npi": 0.9, "NO_VALID_MAPPING": 0.1}
    assert "PRIVATE" not in str(response) and "SECRET" not in str(response)


def test_markdown_download_does_not_allow_source_text_to_escape_code_fence():
    data = {
        "provider": "qwen",
        "extraction_revision": 1,
        "mapping_revision": 2,
        "notice": "Saved calls",
        "columns": [{"raw_header": "```\n<script>alert(1)</script>"}],
        "calls": [],
    }
    text = model_calls_document(data, "md")
    assert "\n````json\n" in text and "\n````\n" in text
    assert "No captured calls" in text

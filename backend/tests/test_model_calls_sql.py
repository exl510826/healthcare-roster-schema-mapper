"""Durable captures and fair queue regression, always isolated SQL and fake providers."""

import json
import os
from uuid import uuid4

import pyodbc
import pytest

from app.config import load_settings
from app.db.connection import open_connection
from app.services.bulk_mapping import ensure_run, get_run, run_pending
from tests.cr001_browser import fixture_embeddings
from tests.test_cr002_followup_sql import api as api
from tests.test_cr002_followup_sql import save_headers, upload

pytestmark = pytest.mark.skipif(os.environ.get("RUN_CR002_SQL") != "1", reason="Isolated SQL only")


def factory():
    settings = load_settings()
    assert settings["database"] == "agent_parser_cr001_test"
    return open_connection(settings)


def queued(api, label, count=1):
    token = uuid4().hex
    file, root = upload(
        api,
        f"capture_{token}_{label}.csv",
        (
            ",".join(f"{token} {label} Vendor {i}" for i in range(count))
            + "\n"
            + ",".join(["Synthetic"] * count)
            + "\n"
        ).encode(),
    )
    save_headers(api, root)
    with factory() as connection:
        return ensure_run(
            connection, file["source_file_id"], file["sheets"][0]["source_sheet_id"], 1
        )


def no_mapping(_, pending, config):
    return {
        f"h{i}": {
            "decision": "no_valid_mapping",
            "canonical_id": None,
            "confidence": 0.8,
            "reasoning_summary": "Synthetic unsupported vendor field.",
        }
        for i in range(len(pending))
    }


def test_timeout_finishes_one_file_and_queue_advances_without_browser_poll(api):
    assert api.post("/api/semantic/rebuild").status_code == 200
    first = queued(api, "slow")
    second = queued(api, "next")
    attempted = []

    def qwen(messages, pending, settings):
        attempted.append(pending[0]["source_header_id"])
        if pending[0]["source_header_id"] == first["rows"][0]["source_header_id"]:
            raise TimeoutError("PRIVATE")
        return no_mapping(messages, pending, settings)

    run_pending(factory, first["run_id"], fixture_embeddings, qwen_batch=qwen)
    with factory() as connection:
        a = get_run(connection, first["run_id"])
        b = get_run(connection, second["run_id"])
    assert a["status"] == b["status"] == "draft"
    assert a["rows"][0]["provenance_json"]["qwen_status"] == "timeout"
    assert "time limit" in a["rows"][0]["error"]
    assert b["rows"][0]["decision_kind"] == "no_mapping"
    assert attempted == [
        first["rows"][0]["source_header_id"],
        second["rows"][0]["source_header_id"],
    ]
    response = api.get(f"/api/sheet-runs/{first['run_id']}/model-calls?provider=qwen")
    assert response.status_code == 200, response.text
    call = response.json()["calls"][0]
    assert call["status"] == "timeout" and call["response"]["capture_note"]
    assert call["request"]["stream"] is False
    assert "PRIVATE" not in response.text
    run_pending(factory, first["run_id"], fixture_embeddings, qwen_batch=qwen)
    assert len(attempted) == 2


def test_fair_queue_yields_between_batches_and_failure_does_not_stall_other_files(api, monkeypatch):
    assert api.post("/api/semantic/rebuild").status_code == 200
    monkeypatch.setenv("QWEN_BATCH_SIZE", "1")
    a = queued(api, "large", 3)
    b = queued(api, "small", 1)
    order = []

    def qwen(messages, pending, settings):
        order.append(pending[0]["source_header_id"])
        return no_mapping(messages, pending, settings)

    run_pending(factory, a["run_id"], fixture_embeddings, qwen_batch=qwen)
    assert order[0] == a["rows"][0]["source_header_id"]
    assert order[1] == b["rows"][0]["source_header_id"]
    assert len(order) == 4 and len(set(order)) == 4
    # A pre-inference operational failure must also release the next queued file.
    c = queued(api, "broken")
    d = queued(api, "healthy")
    from app.services import bulk_mapping

    original = bulk_mapping._process_run

    def process(factory, identifier, *args):
        if identifier == c["run_id"]:
            raise RuntimeError("synthetic failure")
        return original(factory, identifier, *args)

    monkeypatch.setattr(bulk_mapping, "_process_run", process)
    run_pending(factory, c["run_id"], fixture_embeddings, qwen_batch=no_mapping)
    with factory() as connection:
        assert get_run(connection, c["run_id"])["status"] == "failed"
        assert get_run(connection, d["run_id"])["status"] == "draft"


def test_capture_actual_payload_downloads_inheritance_and_immutable_rows(api, monkeypatch):
    assert api.post("/api/semantic/rebuild").status_code == 200
    monkeypatch.setenv("LOCAL_ONLY", "false")
    monkeypatch.setenv("JEV_ENABLED", "true")
    a = queued(api, "both", 2)
    path = f"/api/sheet-runs/{a['run_id']}/model-calls"
    assert api.get(path + "?provider=jev").status_code == 409
    payloads = []
    messages = []

    def jev(payload, pending, settings, request_id):
        payloads.append(payload)
        return {
            "model": "synthetic-jev",
            "answers": {
                k: {
                    "type": "choice",
                    "choice": "NEEDS_REVIEW",
                    "probabilities": {o: 1 if o == "NEEDS_REVIEW" else 0 for o in q["criteria"]},
                    "thinking": "PRIVATE",
                }
                for k, q in payload["questions"].items()
            },
            "error": "SECRET",
        }

    def qwen(prompt, pending, settings):
        messages.append(prompt)
        return no_mapping(prompt, pending, settings)

    run_pending(factory, a["run_id"], fixture_embeddings, jev_batch=jev, qwen_batch=qwen)
    for provider in ("jev", "qwen"):
        response = api.get(path + f"?provider={provider}")
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        data = response.json()
        assert len(data["calls"]) == 1
        call = data["calls"][0]
        assert call["status"] == "returned" and len(call["header_ids"]) == 2
        assert len(data["columns"]) == 2 and all(c["call_count"] == 1 for c in data["columns"])
        assert "PRIVATE" not in response.text and "SECRET" not in response.text
        if provider == "jev":
            assert call["request"] == payloads[0]
        else:
            assert call["request"]["messages"][0]["content"] == messages[0][0][1]
            assert call["request"]["messages"][1]["content"] == messages[0][1][1]
        for format in ("txt", "md"):
            download = api.get(path + f"/download?provider={provider}&format={format}")
            assert download.status_code == 200
            assert "attachment;" in download.headers["content-disposition"]
            assert download.headers["x-content-type-options"] == "nosniff"
            assert "Request / prompt" in download.text and "Visible response" in download.text
            assert "Synthetic" in download.text
        with factory() as connection:
            with pytest.raises(pyodbc.Error):
                connection.execute(
                    "UPDATE agent_mapper.model_call_captures SET status='invalid' "
                    "WHERE request_id=?",
                    call["request_id"],
                )
            connection.rollback()
    original = api.get(f"/api/sheet-runs/{a['run_id']}").json()
    selected = original["rows"][0]["source_header_id"]
    # Selective retry uses the fixture's synthetic providers, never the paid network.
    retry = api.post(
        f"/api/sheet-runs/{a['run_id']}/retry",
        json={"edit_version": original["edit_version"], "header_ids": [selected]},
    )
    assert retry.status_code == 200, retry.text
    newer = retry.json()["run_id"]
    for provider in ("jev", "qwen"):
        current = api.get(f"/api/sheet-runs/{newer}/model-calls?provider={provider}").json()
        assert any(c["inherited"] and c["mapping_revision"] == 1 for c in current["calls"])
    assert len(payloads) == len(messages) == 1
    assert api.get(path + "?provider=jev").json() == api.get(path + "?provider=jev").json()
    # Another sheet must never inherit captures merely because IDs are referenced.
    other = queued(api, "other")
    with factory() as connection:
        connection.execute(
            "UPDATE agent_mapper.sheet_mapping_runs SET status='draft',rows_json=? WHERE run_id=?",
            json.dumps(original["rows"]),
            other["run_id"],
        )
        connection.commit()
    assert (
        api.get(f"/api/sheet-runs/{other['run_id']}/model-calls?provider=jev").json()["calls"] == []
    )


def test_approved_capture_downloads_stay_fixed_and_legacy_run_is_honest(api):
    from tests.test_cr002_sql import approve

    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    _, root = upload(api, f"approved_capture_{token}.csv", f"{token} NPI\n0123456789\n".encode())
    save_headers(api, root)
    started = api.post(root + "/workflow/runs", json={"expected_revision": 1})
    run = api.get("/api/sheet-runs/" + started.json()["run_id"]).json()
    path = f"/api/sheet-runs/{run['run_id']}/model-calls"
    prior = api.get(path + "/download?provider=qwen&format=md").text
    assert "Synthetic batch fixture" in prior
    approved = approve(api, run)
    assert approved.status_code == 200, approved.text
    assert api.get(path + "/download?provider=qwen&format=md").text == prior
    counts = api.get("/api/cr002-followup/evidence").json()["counts"]
    # Edit a snapshot: preserve its original captured advice without another call.
    edited = api.post(
        root + "/workflow/runs",
        json={"expected_revision": 1, "action": "edit", "expected_run": run["run_id"]},
    )
    assert edited.status_code == 200, edited.text
    inherited = api.get(
        f"/api/sheet-runs/{edited.json()['run_id']}/model-calls?provider=qwen"
    ).json()
    assert inherited["calls"] and all(c["inherited"] for c in inherited["calls"])
    assert api.get("/api/cr002-followup/evidence").json()["counts"] == counts
    # A record with no matching captured call is explicitly empty, never reconstructed.
    old = queued(api, "legacy")
    with factory() as connection:
        connection.execute(
            "UPDATE agent_mapper.sheet_mapping_runs SET status='draft' WHERE run_id=?",
            old["run_id"],
        )
        connection.commit()
    empty = api.get(f"/api/sheet-runs/{old['run_id']}/model-calls?provider=qwen").json()
    assert empty["calls"] == [] and len(empty["columns"]) == 1
    assert "predates capture" in empty["columns"][0]["note"]
    assert "Older runs" in empty["notice"]

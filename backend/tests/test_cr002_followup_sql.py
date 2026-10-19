import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_CR002_SQL") != "1", reason="Requires isolated SQL suite"
)
SCHEMA = "MEDICAID_PROVIDER_DEMOGRAPHICS_V1"


@pytest.fixture
def api(monkeypatch):
    assert load_settings()["database"] == "agent_parser_cr001_test"
    monkeypatch.setenv("LOCAL_ONLY", "true")
    monkeypatch.delenv("FOLLOWUP_FAKE_JEV", raising=False)
    from tests.cr002_followup_browser import create_browser_app

    with TestClient(create_browser_app()) as client:
        yield client


def upload(api, name, content):
    response = api.post(
        "/api/files", files={"file": (name, content)}, data={"output_schema_id": SCHEMA}
    )
    assert response.status_code == 201, response.text
    file = response.json()
    return (
        file,
        f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}",
    )


def save_headers(api, root):
    c = api.get(root + "/workflow").json()
    response = api.post(
        root + "/extract", json={"header_row": 0, "expected_revision": c["revision"]}
    )
    assert response.status_code == 200, response.text
    c = api.get(root + "/workflow").json()
    response = api.post(
        root + "/workflow/confirm",
        json={
            "expected_revision": c["revision"],
            "state_version": c["state_version"],
            "header_row": 0,
        },
    )
    assert response.status_code == 200, response.text


def test_confirmed_header_reuse_requires_identical_file_and_never_copies_mapping(api, monkeypatch):
    token = uuid4().hex
    name = f"headers_{token}.csv"
    content = f"NPI,First Name,Duplicate,Duplicate\n0123456789,Asha,{token},Synthetic\n".encode()
    first, root = upload(api, name, content)
    _, unconfirmed = upload(api, name, content)
    assert api.get(unconfirmed + "/workflow").json()["header_status"] == "pending"
    save_headers(api, root)
    duplicate, other = upload(api, name, content)
    state = api.get(other + "/workflow").json()
    assert state["header_status"] == "headers_saved" and state["mapping_enabled"]
    assert state["header_reuse"]["source_file_id"] == first["source_file_id"]
    original = api.get(root + "/headers").json()
    copied = api.get(other + "/headers").json()
    assert [h["raw_header"] for h in original] == [h["raw_header"] for h in copied]
    assert original[0]["source_header_id"] != copied[0]["source_header_id"]
    assert state["mapping"] is None
    assert api.get(other + "/mapping").json()["decisions"] == []
    monkeypatch.setattr(
        "app.api.ingestion.detect_header_row",
        lambda *_: (_ for _ in ()).throw(AssertionError("No repeated detection")),
    )
    preview = api.get(other + "/preview")
    assert preview.status_code == 200 and preview.json()["suggestion_source"] == "confirmed_header"
    _, changed = upload(api, name, content + b"\n")
    assert api.get(changed + "/workflow").json()["header_status"] == "pending"
    _, renamed = upload(api, "renamed_" + name, content)
    assert api.get(renamed + "/workflow").json()["header_status"] == "pending"


def test_real_sql_batch_checkpoints_counts_and_reopen_without_inference(api):
    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    content = (
        ",".join([f"{token} NPI"] + [f"{token} Vendor {i}" for i in range(6)])
        + "\n"
        + ",".join(["0123456789"] + ["Synthetic"] * 6)
        + "\n"
    ).encode()
    _, root = upload(api, f"batches_{token}.csv", content)
    save_headers(api, root)
    response = api.post(root + "/workflow/runs", json={"expected_revision": 1})
    assert response.status_code == 200, response.text
    run = api.get("/api/sheet-runs/" + response.json()["run_id"]).json()
    assert run["status"] == "draft" and run["metrics"]["processed"] == 7
    counts = api.get("/api/cr002-followup/evidence").json()["counts"]
    assert list(map(len, counts["qwen_batches"])) == [3, 3, 1]
    assert counts["jev_batches"] == [] and run["metrics"]["attempts"]["qwen_attempted"] == 3
    api.post(root + "/workflow/runs", json={"expected_revision": 1})
    assert api.get("/api/cr002-followup/evidence").json()["counts"] == counts
    cards = api.get("/api/sheet-cards").json()["cards"]
    card = next(c for c in cards if c["source_sheet_id"] == run["source_sheet_id"])
    assert card["mapping"]["metrics"]["processed"] == 7


def test_sql_jev_batches_send_only_unresolved_subset_to_qwen(monkeypatch):
    monkeypatch.setenv("FOLLOWUP_FAKE_JEV", "1")
    monkeypatch.setenv("LOCAL_ONLY", "false")
    from tests.cr002_followup_browser import create_browser_app

    with TestClient(create_browser_app()) as client:
        assert client.post("/api/semantic/rebuild").status_code == 200
        token = uuid4().hex
        content = (
            ",".join(
                [f"{token} NPI", f"{token} First Name"] + [f"{token} Vendor {i}" for i in range(5)]
            )
            + "\n"
            + ",".join(["0123456789", "Asha"] + ["Synthetic"] * 5)
            + "\n"
        ).encode()
        _, root = upload(client, f"jev_batches_{token}.csv", content)
        save_headers(client, root)
        response = client.post(root + "/workflow/runs", json={"expected_revision": 1})
        assert response.status_code == 200, response.text
        run = client.get("/api/sheet-runs/" + response.json()["run_id"]).json()
        counts = client.get("/api/cr002-followup/evidence").json()["counts"]
        assert sum(map(len, counts["jev_batches"])) == 7
        assert all(1 <= len(batch) <= 4 for batch in counts["jev_batches"])
        assert any(len(batch) > 1 for batch in counts["jev_batches"])
        assert list(map(len, counts["qwen_batches"])) == [3, 2]
        assert run["metrics"]["attempts"]["jev_attempted"] == len(counts["jev_batches"])
        assert run["metrics"]["attempts"]["qwen_attempted"] == 2
        assert run["metrics"]["final_sources"] == {"jev": 2, "slm": 5}


def test_interrupted_batch_is_not_reinvoked_and_other_rows_finish(api):
    from app.db.connection import open_connection
    from app.services.bulk_mapping import ensure_run, persist_rows

    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    content = (
        ",".join(f"{token} Vendor {i}" for i in range(4))
        + "\nSynthetic,Synthetic,Synthetic,Synthetic\n"
    ).encode()
    file, root = upload(api, f"interrupted_{token}.csv", content)
    save_headers(api, root)
    with open_connection(load_settings()) as connection:
        run = ensure_run(
            connection, file["source_file_id"], file["sheets"][0]["source_sheet_id"], 1
        )
        records = run["rows"]
        for row in records[:3]:
            row["processing_status"] = "running"
        persist_rows(connection, run["run_id"], records, "running")
        connection.commit()
    api.post(root + "/workflow/runs", json={"expected_revision": 1})
    result = api.get("/api/sheet-runs/" + run["run_id"]).json()
    assert result["status"] == "draft"
    assert all("unknown outcome" in r["error"] for r in result["rows"][:3])
    calls = api.get("/api/cr002-followup/evidence").json()["counts"]
    assert list(map(len, calls["qwen_batches"])) == [1]
    api.post(root + "/workflow/runs", json={"expected_revision": 1})
    assert api.get("/api/cr002-followup/evidence").json()["counts"] == calls


def test_conflicting_confirmations_require_review_and_rejected_source_is_not_reused(api):
    name = f"conflicting_{uuid4().hex}.csv"
    content = b"NPI,First Name\nProvider ID,Given Name\n0123456789,Asha\n"
    _, first = upload(api, name, content)
    save_headers(api, first)
    _, second = upload(api, name, content)
    state = api.get(second + "/workflow").json()
    assert state["header_reuse"]
    assert (
        api.post(second + "/extract", json={"header_row": 1, "expected_revision": 1}).status_code
        == 200
    )
    state = api.get(second + "/workflow").json()
    assert (
        api.post(
            second + "/workflow/confirm",
            json={"expected_revision": 2, "state_version": state["state_version"], "header_row": 1},
        ).status_code
        == 200
    )
    _, ambiguous = upload(api, name, content)
    assert api.get(ambiguous + "/workflow").json()["header_status"] == "pending"
    state = api.get(first + "/workflow").json()
    assert (
        api.post(
            first + "/workflow/reject",
            json={
                "expected_revision": state["revision"],
                "state_version": state["state_version"],
                "reason": "Wrong header interpretation",
            },
        ).status_code
        == 200
    )
    _, fresh = upload(api, name, content)
    state = api.get(fresh + "/workflow").json()
    assert state["header_status"] == "headers_saved" and state["header_row"] == 1


def test_selective_retry_preserves_other_choices_versions_and_previous_attempts(api):
    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    _, root = upload(
        api,
        f"retry_{token}.csv",
        f"{token} NPI,{token} Vendor Note\n0123456789,Synthetic\n".encode(),
    )
    save_headers(api, root)
    response = api.post(root + "/workflow/runs", json={"expected_revision": 1})
    run = api.get("/api/sheet-runs/" + response.json()["run_id"]).json()
    assert run["rows"][0]["standardized_col_id"]
    assert run["rows"][1]["decision_kind"] == "no_mapping"
    path = "/api/sheet-runs/" + run["run_id"] + "/retry"
    target = run["rows"][1]["source_header_id"]
    body = {"edit_version": run["edit_version"], "header_ids": [target]}
    assert api.post(path, json={**body, "edit_version": run["edit_version"] - 1}).status_code == 409
    assert api.post(path, json={**body, "header_ids": [str(uuid4())]}).status_code == 422
    assert api.post(path, json={**body, "header_ids": [target, target]}).status_code == 422
    assert (
        api.post(
            path, json={**body, "header_ids": [run["rows"][0]["source_header_id"]]}
        ).status_code
        == 409
    )
    before = api.get("/api/cr002-followup/evidence").json()["counts"]
    response = api.post(path, json=body)
    assert response.status_code == 200, response.text
    new = api.get("/api/sheet-runs/" + response.json()["run_id"]).json()
    assert new["mapping_revision"] == run["mapping_revision"] + 1
    assert new["rows"][0] == run["rows"][0]
    assert len(new["rows"][1]["retry_history"]) == 1
    assert new["metrics"]["attempts"]["qwen_attempted"] == 2
    after = api.get("/api/cr002-followup/evidence").json()["counts"]
    assert after["qwen_batches"][len(before["qwen_batches"]) :] == [[target]]
    assert api.get("/api/sheet-runs/" + run["run_id"]).json() == run
    assert api.post(path, json=body).status_code == 409
    assert api.get("/api/cr002-followup/evidence").json()["counts"] == after

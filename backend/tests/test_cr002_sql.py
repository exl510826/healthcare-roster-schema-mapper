"""CR-002 real SQL/API tests. Never use the working database or hosted providers."""

import io
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from app.config import load_settings
from app.db.connection import open_connection

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_CR002_SQL") != "1", reason="Requires the isolated CR-002 SQL suite"
)
SCHEMA = "MEDICAID_PROVIDER_DEMOGRAPHICS_V1"


@pytest.fixture
def api(monkeypatch):
    assert load_settings()["database"] == "agent_parser_cr001_test"
    monkeypatch.setenv("LOCAL_ONLY", "true")
    from tests.cr001_browser import create_browser_app

    with TestClient(create_browser_app()) as client:
        yield client


def upload(api, multi=False, content_override=None):
    name = f"MEDICAID_TX_{uuid4().hex[:12]}_CR002_20261018T140000"
    if multi:
        book = Workbook()
        book.active.title = "Provider_Demographics"
        for name_ in ["Enrollment", "Service_Locations", "Unusual Ω"]:
            book.create_sheet(name_)
        for sheet in book:
            sheet.append(["NPI", "First Name", "Vendor Note"])
            sheet.append(["0123456789", "Asha", "Synthetic"])
        content = io.BytesIO()
        book.save(content)
        content = content.getvalue()
    else:
        content = b"NPI,First Name,Vendor Note\n0123456789,Asha,Synthetic\n"
    content = content_override or content
    response = api.post(
        "/api/files",
        files={"file": (name + (".xlsx" if multi else ".csv"), content)},
        data={"output_schema_id": SCHEMA},
    )
    assert response.status_code == 201, response.text
    file = response.json()
    return (
        file,
        f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}",
    )


def card(api, root):
    response = api.get(root + "/workflow")
    assert response.status_code == 200, response.text
    return response.json()


def extract(api, root, revision=0):
    response = api.post(
        root + "/extract",
        json={"header_row": 0, "expected_revision": revision, "confirm_reextraction": True},
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm(api, root):
    c = card(api, root)
    response = api.post(
        root + "/workflow/confirm",
        json={
            "expected_revision": c["revision"],
            "state_version": c["state_version"],
            "header_row": c["header_row"],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def start(api, root, revision=1, **extra):
    response = api.post(root + "/workflow/runs", json={"expected_revision": revision, **extra})
    assert response.status_code == 200, response.text
    result = api.get("/api/sheet-runs/" + response.json()["run_id"])
    assert result.status_code == 200, result.text
    return result.json()


def manual(api, run, first="medicaid.v1.provider_npi"):
    edits = [
        {
            "source_header_id": r["source_header_id"],
            "standardized_col_id": first if i == 0 else None,
            "no_mapping": i != 0,
            "conflict_resolution": "Reviewed synthetic memory conflict",
        }
        for i, r in enumerate(run["rows"])
    ]
    response = api.put(
        "/api/sheet-runs/" + run["run_id"],
        json={"edit_version": run["edit_version"], "edits": edits},
    )
    assert response.status_code == 200, response.text
    return response.json()


def approve(api, run):
    return api.post(
        "/api/sheet-runs/" + run["run_id"] + "/approve",
        json={
            "edit_version": run["edit_version"],
            "reviewer": "synthetic_reviewer",
            "attested": True,
        },
    )


def test_discovery_independent_rejection_and_unknown_type(api):
    file, root = upload(api, True)
    cards = api.get("/api/sheet-cards?output_schema_id=" + SCHEMA).json()["cards"]
    own = [c for c in cards if c["source_file_id"] == file["source_file_id"]]
    assert len(own) == 4 and len({c["source_sheet_id"] for c in own}) == 4
    assert "_DEMOGRAPHICS_" in own[0]["display_filename"]
    assert own[3]["sheet_type_required"]
    c = card(api, root)
    response = api.post(
        root + "/workflow/reject",
        json={"expected_revision": 0, "state_version": c["state_version"], "reason": "Wrong sheet"},
    )
    assert response.status_code == 200, response.text
    assert card(api, root)["header_status"] == "rejected"
    sibling = root.replace(
        file["sheets"][0]["source_sheet_id"], file["sheets"][1]["source_sheet_id"]
    )
    assert card(api, sibling)["header_status"] == "pending"
    assert api.post(root + "/workflow/runs", json={"expected_revision": 1}).status_code == 409
    rejected = card(api, root)
    assert (
        api.post(
            root + "/workflow/reopen",
            json={
                "expected_revision": 0,
                "state_version": rejected["state_version"],
                "reason": "Reviewed suitability",
            },
        ).status_code
        == 200
    )
    assert card(api, root)["header_status"] == "pending"


def test_draft_confirmation_gate_exports_and_sheet_independence(api):
    file, root = upload(api, True)
    extract(api, root)
    assert not card(api, root)["mapping_enabled"]
    assert api.post(root + "/workflow/runs", json={"expected_revision": 1}).status_code == 409
    assert api.get(root + "/workflow/headers-export?revision=1").status_code == 409
    c = confirm(api, root)
    assert c["mapping_enabled"]
    sibling = root.replace(
        file["sheets"][0]["source_sheet_id"], file["sheets"][1]["source_sheet_id"]
    )
    extract(api, sibling)
    confirm(api, sibling)
    assert card(api, root)["mapping_enabled"]  # No global selected-sheet gate.
    result = api.get(root + "/workflow/headers-export?revision=1&format=xlsx")
    assert result.status_code == 200
    assert load_workbook(io.BytesIO(result.content)).active.cell(2, 4).value == "NPI"


def test_idempotent_job_atomic_approval_and_immutable_revisions(api):
    _, root = upload(api)
    extract(api, root)
    confirm(api, root)
    run = start(api, root)
    assert run["status"] in {"draft", "failed"}
    assert run["metrics"]["processed"] == 3
    again = start(api, root)
    assert again["run_id"] == run["run_id"] and again["edit_version"] == run["edit_version"]
    assert api.get(f"/api/sheet-runs/{run['run_id']}/export").status_code == 409
    draft = manual(api, run)
    stale = api.put(
        f"/api/sheet-runs/{run['run_id']}",
        json={
            "edit_version": run["edit_version"],
            "edits": [
                {
                    "source_header_id": run["rows"][0]["source_header_id"],
                    "standardized_col_id": None,
                    "no_mapping": True,
                }
            ],
        },
    )
    assert stale.status_code == 409
    result = approve(api, draft)
    assert result.status_code == 200, result.text
    approved = result.json()
    snapshot = api.get(f"/api/sheet-runs/{run['run_id']}/export").json()
    assert len(snapshot["decisions"]) == 3
    assert [d["status"] for d in snapshot["decisions"]] == ["approved", "no_mapping", "no_mapping"]
    assert approve(api, draft).status_code == 200  # Approval replay, no duplicate event.
    edit = start(api, root, action="edit", expected_run=approved["run_id"])
    assert edit["mapping_revision"] == 2 and edit["status"] == "draft"
    edited = manual(api, edit, first=None)
    edited_rows = [
        {
            "source_header_id": r["source_header_id"],
            "standardized_col_id": None,
            "no_mapping": True,
            "conflict_resolution": "Reviewed synthetic memory conflict",
        }
        for r in edited["rows"]
    ]
    response = api.put(
        f"/api/sheet-runs/{edit['run_id']}",
        json={"edit_version": edited["edit_version"], "edits": edited_rows},
    )
    assert response.status_code == 200
    result2 = approve(api, response.json())
    assert result2.status_code == 200, result2.text
    assert api.get(f"/api/sheet-runs/{run['run_id']}/export").json() == snapshot
    with open_connection(load_settings()) as c:
        assert (
            c.execute(
                "SELECT COUNT(*) FROM agent_mapper.audit_events "
                "WHERE event_type='mapping_sheet_approved' AND operation_id=?",
                run["run_id"],
            ).fetchone()[0]
            == 1
        )
        with pytest.raises(Exception):
            c.execute(
                "UPDATE agent_mapper.sheet_mapping_runs SET status='draft' WHERE run_id=?",
                run["run_id"],
            )
        c.rollback()


def test_header_revision_invalidation_keeps_approved_export(api):
    _, root = upload(api)
    extract(api, root)
    confirm(api, root)
    run = manual(api, start(api, root))
    response = approve(api, run)
    assert response.status_code == 200, response.text
    original = api.get(f"/api/sheet-runs/{run['run_id']}/export").json()
    extract(api, root, 1)
    assert not card(api, root)["mapping_enabled"]
    assert api.post(root + "/workflow/runs", json={"expected_revision": 1}).status_code == 409
    confirm(api, root)
    assert start(api, root, revision=2)["run_id"] != run["run_id"]
    assert api.get(f"/api/sheet-runs/{run['run_id']}/export").json() == original


def test_cross_sheet_edits_and_unresolved_approval_are_rejected(api):
    _, root = upload(api)
    extract(api, root)
    confirm(api, root)
    run = start(api, root)
    response = api.put(
        f"/api/sheet-runs/{run['run_id']}",
        json={
            "edit_version": run["edit_version"],
            "edits": [
                {"source_header_id": str(uuid4()), "standardized_col_id": None, "no_mapping": True}
            ],
        },
    )
    assert response.status_code == 422
    # Explicitly keep a missing decision; approval must roll back every row.
    draft = manual(api, run, first=None)
    assert approve(api, draft).status_code == 409
    with open_connection(load_settings()) as c:
        assert (
            c.execute(
                "SELECT COUNT(*) FROM agent_mapper.mapping_decisions d JOIN "
                "agent_mapper.source_headers h ON h.source_header_id=d.source_header_id "
                "WHERE h.source_sheet_id=?",
                run["source_sheet_id"],
            ).fetchone()[0]
            == 0
        )


def test_real_bulk_pipeline_checkpoints_and_memory_hits_bypass_models(api):
    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    content = f"CR002 {token} NPI,CR002 {token} Vendor Note\n0123456789,Synthetic\n".encode()
    _, root = upload(api, content_override=content)
    extract(api, root)
    confirm(api, root)
    before = api.get("/api/cr001/evidence").json()["models"]
    run = start(api, root)
    assert run["status"] == "draft"
    assert run["metrics"]["processed"] == 2
    after = api.get("/api/cr001/evidence").json()["models"]
    assert after["qwen"] > before["qwen"] and after["jev"] == 0
    assert any(r["tier_used"] == "slm" for r in run["rows"])
    assert all(len(r["candidates"]) <= 10 for r in run["rows"])
    again = start(api, root)
    assert again["run_id"] == run["run_id"]
    assert api.get("/api/cr001/evidence").json()["models"] == after
    draft = manual(api, run)
    response = approve(api, draft)
    assert response.status_code == 200, response.text
    _, second = upload(api, content_override=content)
    extract(api, second)
    confirm(api, second)
    before_hit = api.get("/api/cr001/evidence").json()["models"]
    hit = start(api, second)
    assert all(r["tier_used"].startswith("tier_") for r in hit["rows"])
    assert api.get("/api/cr001/evidence").json()["models"] == before_hit


def test_hard_block_rolls_back_entire_approval_and_duplicate_warning_needs_reason(api):
    _, root = upload(api)
    extract(api, root)
    confirm(api, root)
    run = start(api, root)
    edits = [
        {
            "source_header_id": r["source_header_id"],
            "standardized_col_id": "medicaid.v1.provider_npi",
            "no_mapping": False,
            "conflict_resolution": "Reviewed synthetic conflict",
        }
        for r in run["rows"]
    ]
    response = api.put(
        f"/api/sheet-runs/{run['run_id']}",
        json={"edit_version": run["edit_version"], "edits": edits},
    )
    assert response.status_code == 200
    draft = response.json()
    assert approve(api, draft).status_code == 409
    with open_connection(load_settings()) as c:
        assert (
            c.execute(
                "SELECT COUNT(*) FROM agent_mapper.mapping_decisions d JOIN "
                "agent_mapper.source_headers h ON h.source_header_id=d.source_header_id "
                "WHERE h.source_sheet_id=?",
                run["source_sheet_id"],
            ).fetchone()[0]
            == 0
        )


def test_model_failure_is_reviewable_and_does_not_poison_other_rows(api, monkeypatch):
    from tests import cr001_browser

    def unavailable(*args):
        raise TimeoutError("Synthetic model unavailable")

    monkeypatch.setattr(cr001_browser, "fixture_qwen", unavailable)
    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    content = f"{token} NPI,{token} Other Header\n0123456789,Synthetic\n".encode()
    _, root = upload(api, content_override=content)
    extract(api, root)
    confirm(api, root)
    run = start(api, root)
    assert run["status"] == "draft" and run["metrics"]["processed"] == 2
    assert run["metrics"]["unresolved"] == 2
    assert all(r.get("error") for r in run["rows"])
    assert approve(api, run).status_code == 409
    draft = manual(api, run)
    result = approve(api, draft)
    assert result.status_code == 200, result.text


def test_concurrent_sheet_approval_commits_once(api):
    from concurrent.futures import ThreadPoolExecutor

    from fastapi import HTTPException

    from app.services.bulk_mapping import approve_run

    _, root = upload(api)
    extract(api, root)
    confirm(api, root)
    run = manual(api, start(api, root))

    def attempt():
        with open_connection(load_settings()) as c:
            try:
                approve_run(c, run["run_id"], run["edit_version"], "synthetic_concurrent_reviewer")
                return 200
            except HTTPException as e:
                return e.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt(), range(2)))
    assert 200 in results and set(results) <= {200, 409}
    with open_connection(load_settings()) as c:
        assert (
            c.execute(
                "SELECT COUNT(*) FROM agent_mapper.audit_events WHERE operation_id=? "
                "AND event_type='mapping_sheet_approved'",
                run["run_id"],
            ).fetchone()[0]
            == 1
        )


def test_interrupted_running_row_is_not_reinferred_on_resume(api):
    from app.services.bulk_mapping import ensure_run, persist_rows

    assert api.post("/api/semantic/rebuild").status_code == 200
    token = uuid4().hex
    content = f"{token} NPI,{token} Other Header\n0123456789,Synthetic\n".encode()
    file, root = upload(api, content_override=content)
    extract(api, root)
    confirm(api, root)
    with open_connection(load_settings()) as c:
        run = ensure_run(c, file["source_file_id"], file["sheets"][0]["source_sheet_id"], 1)
        records = run["rows"]
        records[0]["processing_status"] = "running"
        persist_rows(c, run["run_id"], records, "running")
        c.commit()
    before = api.get("/api/cr001/evidence").json()["models"]["qwen"]
    resumed = start(api, root)
    after = api.get("/api/cr001/evidence").json()["models"]["qwen"]
    assert resumed["status"] == "draft" and resumed["metrics"]["processed"] == 2
    assert "unknown outcome" in resumed["rows"][0]["error"]
    assert after - before == 1
    start(api, root)
    assert api.get("/api/cr001/evidence").json()["models"]["qwen"] == after

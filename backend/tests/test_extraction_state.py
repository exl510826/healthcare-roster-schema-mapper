from copy import deepcopy
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.extraction_state import project_extraction, require_current_extraction

FILE, SHEET = str(uuid4()), str(uuid4())


def facts():
    file = {"source_file_id": FILE, "status": "parsed", "archived": False}
    sheets = [
        {
            "source_sheet_id": SHEET,
            "sheet_name": "Roster",
            "is_selected": True,
            "current_extraction_revision": 2,
            "selected_header_row": 3,
            "header_count": 4,
            "named_header_count": 3,
            "min_header_revision": 2,
            "max_header_revision": 2,
        }
    ]
    return file, sheets


def test_valid_projection_ignores_mapping_rejection():
    file, sheets = facts()
    file["mapping_status"] = "rejected"
    state = project_extraction(file, sheets)
    assert state["mapping_enabled"] and state["header_count"] == 4
    assert state["revision"] == 2


@pytest.mark.parametrize(
    "change",
    [
        {"is_selected": False},
        {"current_extraction_revision": 0},
        {"selected_header_row": None},
        {"header_count": 0},
        {"named_header_count": 0},
        {"min_header_revision": 1},
        {"max_header_revision": 3},
    ],
)
def test_inconsistent_or_missing_extraction_is_pending(change):
    file, sheets = facts()
    sheets[0].update(change)
    assert project_extraction(file, sheets)["state"] == "pending"


@pytest.mark.parametrize("status", ["uploaded", "error"])
def test_legacy_file_status_never_fabricates_success(status):
    file, sheets = facts()
    file["status"] = status
    assert not project_extraction(file, sheets)["mapping_enabled"]


def test_duplicate_selected_sheets_and_archives_not_mappable():
    file, sheets = facts()
    assert not project_extraction(file, sheets + deepcopy(sheets))["mapping_enabled"]
    file["archived"] = True
    assert not project_extraction(file, sheets)["mapping_enabled"]


@pytest.fixture
def stored(monkeypatch):
    file, sheets = facts()
    file.update(sheets=sheets, extraction=project_extraction(file, sheets))
    monkeypatch.setattr("app.db.source_files.get_source_file", lambda *_: file)
    return file


def test_guard_exact_context_and_stale_links(stored):
    assert require_current_extraction(None, FILE, SHEET, 2, 3) is stored
    for revision, row in [(1, 3), (2, 4)]:
        with pytest.raises(HTTPException) as error:
            require_current_extraction(None, FILE, SHEET, revision, row)
        assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        require_current_extraction(None, FILE, str(uuid4()))
    assert error.value.status_code == 404


def test_mapping_rechecks_revision_after_route_guard(monkeypatch):
    from app.db.mapping_decisions import get_mapping_workspace

    monkeypatch.setattr(
        "app.db.mapping_decisions.require_sheet",
        lambda *_: {"extraction": {"revision": 3}},
    )
    with pytest.raises(HTTPException) as error:
        get_mapping_workspace(None, FILE, SHEET, expected_revision=2)
    assert error.value.status_code == 409


@pytest.mark.parametrize(
    "suffix,method,body",
    [
        ("mapping", "GET", None),
        ("mapping/export", "GET", None),
        ("memory/resolve", "POST", None),
        ("semantic/retrieve", "POST", None),
        ("reason", "POST", {"source_header_id": str(uuid4())}),
    ],
)
def test_public_routes_block_before_inference(stored, suffix, method, body):
    stored["extraction"]["mapping_enabled"] = False
    model = MagicMock(side_effect=AssertionError("No inference allowed"))
    app = create_app(
        connection_factory=MagicMock(), semantic_embed=model, jev_invoke=model, qwen_invoke=model
    )
    with TestClient(app) as client:
        response = client.request(method, f"/api/files/{FILE}/sheets/{SHEET}/{suffix}", json=body)
    assert response.status_code == 409
    model.assert_not_called()

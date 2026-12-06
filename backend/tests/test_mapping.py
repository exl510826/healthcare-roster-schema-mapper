import csv
import io
import json
from datetime import datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.main import create_app
from app.services.mapping_export import export_mapping_rows, render_mapping_export
from app.validation.mapping import SaveDecisions, apply_status_transition, validate_mapping_decision

HEADER = str(uuid4())
NOW = datetime(2026, 10, 16, 12, 0)


def request(status="draft", **changes):
    return {
        "source_header_id": HEADER,
        "standardized_col_id": "canonical.1",
        "lob_target_id": "lob.1",
        "status": status,
        **changes,
    }


@pytest.mark.parametrize("status", ["draft", "approved", "rejected"])
def test_complete_mapping_valid(status):
    result = validate_mapping_decision(request(status), {HEADER}, {"canonical.1"}, {"lob.1"})
    assert result["status"] == status


@pytest.mark.parametrize(
    "changes,match",
    [
        ({"standardized_col_id": None}, "Choose both"),
        ({"lob_target_id": None}, "Choose both"),
        ({"standardized_col_id": "missing"}, "standard column"),
        ({"lob_target_id": "inactive"}, "LOB target"),
        ({"source_header_id": str(uuid4())}, "does not belong"),
    ],
)
def test_invalid_mapping_rejected(changes, match):
    with pytest.raises(ValueError, match=match):
        validate_mapping_decision(request(**changes), {HEADER}, {"canonical.1"}, {"lob.1"})


def test_no_mapping_requires_null_ids():
    value = request("no_mapping", standardized_col_id=None, lob_target_id=None)
    assert validate_mapping_decision(value, {HEADER}, set(), set()) == value
    for field in ("standardized_col_id", "lob_target_id"):
        with pytest.raises(ValueError, match="Clear the standard column and LOB target"):
            validate_mapping_decision({**value, field: "unexpected"}, {HEADER}, set(), set())


@pytest.mark.parametrize(
    "status,reason",
    [
        ("draft", "Manually selected by user."),
        ("approved", "Manually selected by user."),
        ("rejected", "Mapping rejected by user."),
        ("no_mapping", "User selected NO_VALID_MAPPING."),
    ],
)
def test_system_provenance_and_review_timestamp(status, reason):
    result = apply_status_transition(request(status), None, NOW)
    assert result["tier_used"] == "manual" and result["confidence"] is None
    assert result["reasoning_summary"] == reason
    assert result["reviewed_at"] == (
        NOW if status in {"approved", "rejected", "no_mapping"} else None
    )


@pytest.mark.parametrize("old_status", ["approved", "rejected"])
def test_reviewed_mapping_edits_become_draft(old_status):
    old = {**request(old_status), "reviewed_at": NOW}
    new = request("approved", standardized_col_id="canonical.2")
    result = apply_status_transition(new, old, NOW)
    assert result["status"] == "draft" and result["reviewed_at"] is None
    assert new["status"] == "approved"  # Pure transition never mutates the request.


def test_unchanged_approval_retains_review_timestamp():
    old = {**request("approved"), "reviewed_at": NOW}
    assert (
        apply_status_transition(request("approved"), old, datetime(2026, 10, 17))["reviewed_at"]
        == NOW
    )
    assert apply_status_transition(request("rejected"), old, NOW)["status"] == "rejected"


@pytest.mark.parametrize(
    "field,value",
    [
        ("tier_used", "ai"),
        ("confidence", 0.99),
        ("reasoning_summary", "fabricated"),
        ("reviewed_at", "2026-01-01"),
        ("mapping_decision_id", str(uuid4())),
    ],
)
def test_system_owned_request_fields_forbidden(field, value):
    with pytest.raises(ValidationError):
        TypeAdapter(SaveDecisions).validate_python({"decisions": [{**request(), field: value}]})


def test_api_rejects_forged_fields_and_empty_batch_before_db():
    factory = MagicMock()
    route = f"/api/files/{uuid4()}/sheets/{uuid4()}/mapping"
    with TestClient(create_app(connection_factory=factory)) as client:
        assert (
            client.put(route, json={"decisions": [{**request(), "confidence": 1}]}).status_code
            == 422
        )
        assert client.put(route, json={"decisions": []}).status_code == 422
        assert client.put(route, json={"decisions": [request("unmapped")]}).status_code == 422
    factory.assert_not_called()


def test_exports_saved_rows_with_no_mapping_contract_and_csv_escaping():
    headers = [
        {
            "source_header_id": HEADER,
            "column_index": 0,
            "raw_header": "=1+1",
            "normalized_header": "1 1",
        },
        {
            "source_header_id": "unsaved",
            "column_index": 1,
            "raw_header": "No saved mapping",
            "normalized_header": "no saved mapping",
        },
    ]
    decision = {
        **request("no_mapping", standardized_col_id=None, lob_target_id=None),
        "standardized_col_name": None,
        "lob_target_name": None,
        "tier_used": "manual",
        "reasoning_summary": "User selected NO_VALID_MAPPING.",
        "confidence": None,
    }
    rows = export_mapping_rows({"headers": headers, "decisions": [decision]})
    assert len(rows) == 1 and rows[0]["standardized_col_name"] == "NO_VALID_MAPPING"
    assert rows[0]["standardized_col_id"] is None and rows[0]["lob_target_id"] is None
    assert json.loads(render_mapping_export(rows, "json"))[0]["raw_col"] == "=1+1"
    csv_rows = list(csv.DictReader(io.StringIO(render_mapping_export(rows, "csv"))))
    assert csv_rows[0]["raw_col"] == "'=1+1" and csv_rows[0]["confidence"] == ""
    with pytest.raises(ValueError):
        render_mapping_export(rows, "xml")

import csv
import io
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.services.catalogue import (
    CANONICAL_FIELDS,
    parse_import,
    render_csv,
    serialize_snapshot,
    validate_record,
)


def canonical(**changes):
    return {
        "canonical_id": "test.member",
        "canonical_name": "TEST_MEMBER",
        "domain": "Member",
        "data_type": "string",
        "default_lob_target_id": None,
        **changes,
    }


@pytest.mark.parametrize(
    "changes,field",
    [
        ({"canonical_id": ""}, "canonical_id"),
        ({"canonical_name": ""}, "canonical_name"),
        ({"domain": ""}, "domain"),
        ({"data_type": "foobar"}, "data_type"),
        ({"canonical_id": "NO_VALID_MAPPING"}, "canonical_id"),
        ({"active": "false"}, "active"),
        ({"negative_keywords": "[]"}, "negative_keywords"),
        ({"example_values": [1]}, "example_values"),
        ({"aliases": None}, "aliases"),
        ({"aliases": ["mbr_dob", "MBR DOB"]}, "aliases"),
        ({"alias_records": [{"alias_text": "DOB", "alias_type": "bad"}]}, "aliases"),
        ({"alias_records": [{"alias_text": "---", "alias_type": "alias"}]}, "aliases"),
        ({"catalogue_version_id": "forged"}, "catalogue_version_id"),
        ({"created_at": "forged"}, "created_at"),
        ({"snapshot_hash": "forged"}, "snapshot_hash"),
    ],
)
def test_field_validation(changes, field):
    with pytest.raises(HTTPException) as caught:
        validate_record(canonical(**changes))
    assert caught.value.status_code == 422
    assert field in [error["field"] for error in caught.value.detail]


def test_normalization_and_alias_states():
    result = validate_record(
        canonical(
            alias_records=[
                {"alias_text": "mbr_DOB", "alias_type": "abbreviation", "active": False},
                {"alias_text": "Birth-date", "alias_type": "alias", "active": True},
            ]
        )
    )
    assert result["alias_records"][0]["normalized_alias"] == "mbr dob"
    assert not result["alias_records"][0]["active"]
    assert result["valid_lob_target_ids"] == []


def test_snapshot_is_order_independent_and_changes_with_configuration():
    a = {
        "canonical_columns": [
            {"canonical_id": "B", "active": False},
            {"active": True, "canonical_id": "A"},
        ],
        "aliases": [],
    }
    b = {"aliases": [], "canonical_columns": list(reversed(a["canonical_columns"]))}
    assert serialize_snapshot(a) == serialize_snapshot(b)
    assert len(serialize_snapshot(a)[1]) == 64
    assert serialize_snapshot(a) != serialize_snapshot({**a, "aliases": [{"alias_text": "DOB"}]})


@pytest.mark.parametrize("format", ["csv", "json"])
def test_import_and_export_round_trip(format):
    record = validate_record(canonical(aliases=["Member ID"], abbreviations=["MID"], active=False))
    payload = {key: record[key] for key in CANONICAL_FIELDS}
    content = (
        render_csv([payload], CANONICAL_FIELDS)
        if format == "csv"
        else json.dumps({"canonical_columns": [payload]})
    )
    parsed, targets = parse_import(content.encode(), format)
    assert parsed == [record]
    assert targets == []
    if format == "csv":
        assert next(csv.DictReader(io.StringIO(content)))["aliases"] == "Member ID"


@pytest.mark.parametrize(
    "content,format",
    [
        (b"{", "json"),
        (b"{}", "json"),
        (b"[]", "json"),
        (b"\xff", "csv"),
        (b"canonical_id,canonical_id\na,b", "csv"),
        (b"canonical_id,canonical_name\na,b,c", "csv"),
        (json.dumps([canonical(), canonical()]).encode(), "json"),
        (json.dumps({"canonical_columns": [canonical()], "lob_targets": {}}).encode(), "json"),
        (
            json.dumps([canonical(), canonical(canonical_id="other", data_type="bad")]).encode(),
            "json",
        ),
    ],
)
def test_invalid_import_has_actionable_errors(content, format):
    with pytest.raises(HTTPException) as caught:
        parse_import(content, format)
    assert all({"row", "field", "message"} <= error.keys() for error in caught.value.detail)


def test_lob_validation_and_system_fields():
    record = validate_record(
        {"lob_target_id": "test.lob", "lob_target_name": "Test", "lob": "Test"}, "lob"
    )
    assert record["entity"] == "" and record["active"]
    with pytest.raises(HTTPException):
        validate_record({**record, "version_number": 99}, "lob")


def test_downloadable_catalogue_sample_links_valid_records():
    sample = Path(__file__).resolve().parents[2] / "ui/public/catalogue-sample.json"
    canonicals, targets = parse_import(sample.read_bytes(), "json")
    assert canonicals[0]["default_lob_target_id"] == targets[0]["lob_target_id"]
    assert canonicals[0]["valid_lob_target_ids"] == [targets[0]["lob_target_id"]]

    duplicate = {**targets[0], "lob_target_id": targets[0]["lob_target_id"].upper()}
    payload = {"canonical_columns": [canonical()], "lob_targets": [targets[0], duplicate]}
    with pytest.raises(HTTPException) as caught:
        parse_import(json.dumps(payload).encode(), "json")
    assert caught.value.detail[0]["field"] == "lob_target_id"

import json

import pyodbc

from app.db.diagnostics import database_failure, log_database_error
from app.reasoning.batch import (
    jev_batch_payload,
    jev_groups,
    normalize_jev_batch,
    qwen_batch_prompt,
)
from app.reasoning.sample_context import sample_context
from app.reasoning.service import input_identity
from tests.test_batch_reasoning import config, items


def test_samples_are_distinct_bounded_masked_and_shared_by_both_providers():
    header = {"sample_values": [None, "", "a@example.com", "123-45-6789", "0123456789", "ignored"]}
    assert sample_context(header)["sample_values"] == ["[EMAIL]", "[SSN]", "01******89"]
    assert sample_context({"sample_values": ["x" * 100] * 5})["sample_values"] == ["x" * 64]
    item = {**items()[0], "header": {**items()[0]["header"], **header}}
    jev = jev_batch_payload([item], {}, config())
    qwen = json.loads(qwen_batch_prompt([item], {})[1][1])
    assert (
        jev["state"]["headers"]["h0"]["sample_values"]
        == qwen["headers"][0]["source"]["sample_values"]
    )
    assert "a@example.com" not in json.dumps([jev, qwen])


def test_jev_batches_fit_endpoint_state_limit_with_long_definitions():
    rows = items()
    for item in rows:
        item["candidates"] = [
            {**c, "description": "d" * 240, "business_definition": "b" * 320}
            for c in item["candidates"]
        ]
    groups = list(jev_groups(rows, {}, config()))
    assert sum(map(len, groups)) == len(rows)
    for group in groups:
        payload = jev_batch_payload(group, {}, config())
        assert len(group) <= 4
        assert len(json.dumps(payload["state"], ensure_ascii=True)) <= 8000


def test_sample_change_invalidates_inference_identity():
    header = {"sample_values": ["TX"]}
    row = {"semantic_index_version_id": "index", "candidates": []}
    assert input_identity(header, {}, row) != input_identity({"sample_values": ["NY"]}, {}, row)


def test_batch_http_status_is_preserved_without_provider_error_text():
    values = normalize_jev_batch(
        {"status": "unavailable", "http_status": 402, "error": "SECRET"}, items()[:1]
    )
    assert list(values.values()) == [{"status": "unavailable", "http_status": 402}]


def test_sql_diagnostics_keep_numeric_codes_without_driver_text(caplog):
    error = pyodbc.Error("42000", "SECRET_CONNECTION_STRING busy (51007) (SQLExecDirectW)")
    log_database_error(error)
    assert "51007" in caplog.text and "SECRET" not in caplog.text
    status, detail = database_failure(error)
    assert status == 409 and "saved draft" in detail and "SECRET" not in detail
    assert database_failure(pyodbc.Error("42000", "SECRET (51022)"))[0] == 409
    assert database_failure(pyodbc.Error("08001", "SECRET"))[0] == 503

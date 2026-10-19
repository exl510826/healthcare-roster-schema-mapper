import json

import httpx
import pytest
from fastapi import HTTPException

from app.certification.workflow import guard_reset, known_demo_filename
from app.db.catalogue import validate_frozen_mapping
from app.output_schema.catalogue import SCHEMA_ID, load_manifest, transformation_rules
from app.output_schema.transformations import transform_value
from app.reasoning.config import load_reasoning_settings, public_settings
from app.reasoning.decision import decide_header
from app.reasoning.jev import build_jev_payload, invoke_jev
from app.reasoning.qwen_ollama import decide_qwen


def candidate():
    return {
        "canonical_id": "medicaid.v1.provider_npi",
        "canonical_name": "PROVIDER_NPI",
        "description": "National provider identifier",
        "business_definition": "Provider NPI",
        "data_type": "string",
        "rank": 1,
        "domain": "Provider Identifier",
        "aliases": [],
        "abbreviations": [],
        "negative_keywords": [],
        "similarity_score": 0.8,
    }


def test_manifest_exact_frozen_contract():
    records = load_manifest()
    assert len(records) == 33
    assert len({item["lob_target"] for item in records}) == 33
    assert all(item["domain"] != item["lob_target"] for item in records)
    assert SCHEMA_ID == "MEDICAID_PROVIDER_DEMOGRAPHICS_V1"


def test_only_hash_verified_official_uploads_are_demo_tagged():
    from app.certification.workflow import fixture_manifest
    from app.output_schema.catalogue import verified_demo_fixture

    item = fixture_manifest()["fixtures"][0]
    assert verified_demo_fixture(item["filename"], item["sha256"])
    assert not verified_demo_fixture(item["filename"], "0" * 64)
    assert not verified_demo_fixture("unknown.csv", item["sha256"])


def test_dimensionless_xlsx_reads_all_columns_with_limits():
    from app.certification.workflow import FIXTURES
    from app.parsing.excel import read_excel_rows

    path = FIXTURES / "MEDICAID_TX_R1001_Aetna_20261001T090000.xlsx"
    values, truncated = read_excel_rows(path, "Providers", 10, 512)
    assert len(values) == 10 and len(values[0]) == 28 and truncated
    assert values[1][0] == "0000001000" and values[0][-1] == "Application Date"
    with pytest.raises(ValueError, match="column parsing limit"):
        read_excel_rows(path, "Providers", 10, 10)


@pytest.mark.parametrize(
    "environment,database",
    [
        ("production", "agent_parser"),
        ("", "agent_parser"),
        ("demo", "other"),
        ("development", "master"),
    ],
)
def test_reset_refuses_unsafe_environment(environment, database):
    with pytest.raises(ValueError):
        guard_reset(environment, database)


def test_reset_identifies_only_explicit_demo_namespaces():
    assert known_demo_filename("phase9_test.csv")
    assert not known_demo_filename("my_real_roster.csv")
    assert not known_demo_filename("MEDICAID_TX_R123_Aetna_20261001T090000.xlsx")


@pytest.mark.parametrize(
    "target,value,expected,valid",
    [
        ("NPI", " 0000001000 ", "0000001000", True),
        ("NPI", "123", "123", False),
        ("NPI", "123456789A", "123456789A", False),
        ("ZipCode", "00501", "00501", True),
        ("TaxID", "001234567", "001234567", True),
        ("MedicaidProviderID", "00001", "00001", True),
        ("TaxonomyCode", "207q00000x", "207Q00000X", True),
        ("AcceptingNewPatients", "Y", True, True),
        ("AcceptingNewPatients", "N", False, True),
        ("AcceptingNewPatients", "maybe", None, False),
        ("MedicaidEffectiveDate", "2025-01-01", "2025-01-01", True),
        ("MedicaidEffectiveDate", "01/02/2025", "01/02/2025", False),
        ("MedicaidEndDate", "", None, True),
        ("FirstName", " McKenna ", "McKenna", True),
    ],
)
def test_canonical_transformations(target, value, expected, valid):
    record = next(item for item in load_manifest() if item["lob_target"] == target)
    result = transform_value(value, transformation_rules(record))
    assert result["value"] == expected and result["valid"] == valid


def test_v1_target_cannot_be_renamed_to_a_domain():
    with pytest.raises(HTTPException):
        validate_frozen_mapping(
            {
                "lob_target_id": "medicaid.v1.NPI",
                "lob_target_name": "Demographics",
                "lob": "MEDICAID",
            },
            "lob",
        )


def test_local_only_blocks_even_injected_hosted_caller():
    settings = load_reasoning_settings({"LOCAL_ONLY": "true", "JEV_ENABLED": "true"})
    assert not settings["jev_enabled"] and settings["local_only"]
    assert "jev_key" not in public_settings(settings)
    calls = []

    def hosted(*args):
        calls.append(args)
        raise AssertionError("Hosted boundary must not run")

    result = decide_header(
        {"raw_header": "NPI"},
        {},
        [candidate()],
        settings,
        hosted,
        lambda *_: {
            "decision": "needs_review",
            "canonical_id": None,
            "confidence": 0.2,
            "reasoning_summary": "Review required.",
        },
    )
    assert calls == [] and result["jev"]["status"] == "disabled"


def test_hosted_payload_contains_only_bounded_samples_and_no_provider_name():
    settings = load_reasoning_settings({})
    payload = build_jev_payload(
        {"normalized_header": "npi", "sample_values": ["PRIVATE_ROW"], "neighbor_headers": {}},
        {"provider_name": "PRIVATE_VENDOR"},
        [candidate()],
        settings,
    )
    serialized = json.dumps(payload)
    assert payload["state"]["sample_values"] == ["PRIVATE_ROW"]
    assert "PRIVATE_VENDOR" not in serialized
    assert "lob_target" not in payload["state"]


@pytest.mark.parametrize("status", [401, 429, 503])
def test_jev_http_failures_are_safe(monkeypatch, status):
    real_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: real_client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(status, json={"secret": "PRIVATE_PROVIDER_ERROR"})
            ),
            **kwargs,
        ),
    )
    settings = {
        **load_reasoning_settings({}),
        "jev_enabled": True,
        "local_only": False,
        "jev_key": "synthetic-key",
    }
    assert invoke_jev({}, [candidate()], settings) == {
        "status": "unavailable",
        "http_status": status,
    }


@pytest.mark.parametrize(
    "message", ["Ollama unavailable", "model not found", "out of memory", "timeout"]
)
def test_qwen_failures_require_manual_review(message):
    def failed(*_):
        raise RuntimeError(message)

    result = decide_qwen([], [candidate()], load_reasoning_settings({}), failed)
    assert result["decision"] == "needs_review" and result["canonical_id"] is None
    assert message not in result["reasoning_summary"]

import csv
import io
import json
from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.memory import create_memory_router
from app.db.tier3 import validate_staging
from app.memory.config import load_overlap_threshold
from app.memory.filename_context import context_key, parse_source_filename
from app.memory.fingerprints import build_structure_fingerprint, calculate_multiset_overlap
from app.memory.resolver import resolve_memory_mapping

CONTEXT = parse_source_filename("MEDICAID_TX_R123_Aetna_20261016T183000.xlsx")
CATALOGUE = {
    "canonical_columns": [
        {"canonical_id": "a", "active": True},
        {"canonical_id": "b", "active": True},
    ],
    "lob_targets": [{"lob_target_id": "lob", "active": True}],
    "applicability": [],
}


def headers(names):
    return [
        {"source_header_id": f"current-{index}", "normalized_header": name, "column_index": index}
        for index, name in enumerate(names)
    ]


def observation(names, position=0, **changes):
    fp = build_structure_fingerprint(headers(names))
    return {
        "memory_entry_id": "memory-1",
        "source_header_id": "historic",
        "structure_fingerprint_id": "fingerprint",
        "exact_structure_hash": fp["exact_structure_hash"],
        "multiset": fp["multiset"],
        "column_index": position,
        "normalized_header": names[position],
        "decision_kind": "mapping",
        "canonical_id": "a",
        "lob_target_id": "lob",
        "active": True,
        **CONTEXT,
        **changes,
    }


def registry(**changes):
    return {
        "tier3_mapping_id": "registry",
        "normalized_header": "dob",
        "decision_kind": "mapping",
        "canonical_id": "a",
        "lob_target_id": "lob",
        "active": True,
        "lob": None,
        "state": None,
        "provider_name": None,
        **changes,
    }


def resolve(names, memory=None, entries=None, context=CONTEXT, catalogue=CATALOGUE, threshold=0.85):
    source = headers(names)
    return resolve_memory_mapping(
        source,
        build_structure_fingerprint(source),
        context,
        memory or [],
        entries or [],
        catalogue,
        threshold,
    )["suggestions"]


@pytest.mark.parametrize("extension", ["xlsx", "csv"])
def test_filename_valid(extension):
    value = parse_source_filename(f"MEDICAID_TX_R123_Aetna_20261016T183000.{extension}")
    assert value["filename_parse_status"] == "parsed"
    assert value["source_datetime"].isoformat() == "2026-10-16T18:30:00"
    assert context_key(value) == ("medicaid", "tx", "r123", "aetna")


@pytest.mark.parametrize(
    "filename",
    [
        "a.csv",
        "MEDICAID_TX_R123_Aetna_extra_20261016T183000.xlsx",
        "MEDICAID_TX_R123_Aetna_20260230T183000.csv",
        "MEDICAID_TX__Aetna_20261016T183000.csv",
        "MEDICAID_TXX_R_Aetna_20261016T183000.csv",
        "MEDICAID_TX_R_Aetna_20261016T183000.exe",
    ],
)
def test_filename_invalid_is_not_guessed(filename):
    result = parse_source_filename(filename)
    assert result["filename_parse_status"] == "invalid_format"
    assert all(
        result[key] is None
        for key in ("lob", "state", "roster_id", "provider_name", "source_datetime")
    )
    assert context_key(result) is None


@pytest.mark.parametrize(
    "other", [["b", "a", "a", ""], ["a", "b", ""], ["a", "", "a", "b"], ["a", "b", "a", "", "c"]]
)
def test_fingerprint_order_counts_blanks_and_size(other):
    original = build_structure_fingerprint(headers(["a", "b", "a", ""]))
    assert (
        original["exact_structure_hash"]
        != build_structure_fingerprint(headers(other))["exact_structure_hash"]
    )
    assert original == build_structure_fingerprint(list(reversed(headers(["a", "b", "a", ""]))))
    assert original["header_multiset_json"] == '{"a":2,"b":1}'
    assert json.loads(original["ordered_headers_json"])[3] == [3, ""]


def test_multiset_jaccard_counts_duplicates_and_excludes_empty_union():
    assert calculate_multiset_overlap({"a": 2, "b": 1}, {"a": 1, "c": 1}) == 0.25
    assert calculate_multiset_overlap({}, {}) == 0


def test_exact_duplicate_positions_positive_and_negative():
    names = ["dob", "dob", ""]
    memory = [
        observation(names),
        observation(
            names,
            1,
            memory_entry_id="negative",
            decision_kind="no_mapping",
            canonical_id=None,
            lob_target_id=None,
        ),
    ]
    result = resolve(names, memory)
    assert result[0]["tier"] == result[1]["tier"] == "tier_0"
    assert result[0]["standardized_col_id"] == "a"
    assert result[1]["decision_kind"] == "no_mapping"
    assert result[0]["provenance"]["memory_entry_ids"] == ["memory-1"]


def test_exact_conflicts_stop_without_majority_voting():
    entries = [observation(["dob"], memory_entry_id=f"m{i}") for i in range(3)] + [
        observation(["dob"], memory_entry_id="other", canonical_id="b")
    ]
    row = resolve(["dob"], entries, [registry()])[0]
    assert row["resolution"] == "conflict" and row["tier"] == "tier_0"
    assert len(row["trace"]) == 1 and row["evidence"]["support_count"] == 4


def test_tier1_requires_complete_context_and_exact_header():
    memory = [observation(["dob", "old"])]
    row = resolve(["dob", "new"], memory)[0]
    assert row["tier"] == "tier_1" and row["resolution"] == "matched"
    assert resolve(["date of birth", "new"], memory)[0]["resolution"] == "no_match"
    for field in ("lob", "state", "roster_id", "provider_name"):
        assert (
            resolve(["dob", "new"], memory, context={**CONTEXT, field: "different"})[0][
                "resolution"
            ]
            == "no_match"
        )
    assert resolve(["dob", "new"], memory, context={})[0]["trace"][1]["resolution"] == "skipped"


def test_tier1_conflict_prevents_global_registry_fallback():
    memory = [
        observation(["dob", "old"]),
        observation(["dob", "another"], memory_entry_id="other", canonical_id="b"),
    ]
    row = resolve(["dob", "new"], memory, [registry()])[0]
    assert row["resolution"] == "conflict" and row["tier"] == "tier_1"
    assert len(row["trace"]) == 2


def test_similar_structure_threshold_and_disagreement():
    old = ["dob", *[f"field{i}" for i in range(9)]]
    memory = [observation(old)]
    names = [*old, "extra"]
    row = resolve(names, memory, context={})[0]
    assert row["tier"] == "tier_2" and row["resolution"] == "matched"
    assert row["evidence"]["structure_overlap_score"] == 10 / 11
    assert "confidence" not in row and "confidence" not in row["provenance"]
    assert resolve(names, memory, context={}, threshold=0.95)[0]["resolution"] == "no_match"
    assert (
        resolve(
            names,
            [*memory, observation(old, canonical_id="b", memory_entry_id="other")],
            [registry()],
            context={},
        )[0]["resolution"]
        == "conflict"
    )


@pytest.mark.parametrize(
    "scope",
    [
        {},
        {"lob": "MEDICAID"},
        {"lob": "MEDICAID", "state": "TX"},
        {"lob": "MEDICAID", "state": "TX", "provider_name": "Aetna"},
    ],
)
def test_registry_scopes_and_negative(scope):
    row = resolve(["dob"], entries=[registry(**scope)])[0]
    assert row["resolution"] == "matched" and row["tier"] == "tier_3"
    row = resolve(
        ["dob"],
        entries=[
            registry(**scope, decision_kind="no_mapping", canonical_id=None, lob_target_id=None)
        ],
    )[0]
    assert row["decision_kind"] == "no_mapping" and row["standardized_col_id"] is None


def test_specificity_precedence_same_specificity_conflict():
    entries = [
        registry(),
        registry(tier3_mapping_id="scoped", lob="MEDICAID", state="TX", canonical_id="b"),
    ]
    assert resolve(["dob"], entries=entries)[0]["standardized_col_id"] == "b"
    entries.append(registry(tier3_mapping_id="conflict", lob="MEDICAID", state="TX"))
    assert resolve(["dob"], entries=entries)[0]["resolution"] == "conflict"
    assert (
        resolve(["dob"], entries=[registry(state="CA", lob="MEDICAID")])[0]["resolution"]
        == "no_match"
    )


def test_inactive_memory_registry_safety_and_duplicate_conservatism():
    assert (
        resolve(["dob"], [observation(["dob"], active=False)], [registry(active=False)])[0][
            "resolution"
        ]
        == "no_match"
    )
    for catalogue in [
        {**CATALOGUE, "canonical_columns": [{"canonical_id": "a", "active": False}]},
        {**CATALOGUE, "lob_targets": [{"lob_target_id": "lob", "active": False}]},
        {
            **CATALOGUE,
            "applicability": [{"canonical_id": "a", "lob_target_id": "other", "active": True}],
        },
    ]:
        assert (
            resolve(["dob"], [observation(["dob"])], [registry()], catalogue=catalogue)[0][
                "resolution"
            ]
            == "no_match"
        )
    assert all(
        row["resolution"] == "skipped"
        for row in resolve(["dob", "dob"], [observation(["dob"])], [registry()])
    )


def test_repeated_resolution_is_identical():
    assert resolve(["dob"], [observation(["dob"])]) == resolve(["dob"], [observation(["dob"])])


@pytest.mark.parametrize("value", ["NaN", "inf", "-1", "1.1", "bad"])
def test_threshold_invalid(value):
    with pytest.raises(ValueError):
        load_overlap_threshold({"TIER2_MIN_STRUCTURE_OVERLAP": value})


def test_threshold_config_and_staging_scope_validation():
    assert load_overlap_threshold({}) == 0.85
    assert load_overlap_threshold({"TIER2_MIN_STRUCTURE_OVERLAP": ".9"}) == 0.9
    with pytest.raises(ValueError, match="Scopes"):
        validate_staging(
            {
                "normalized_header": "dob",
                "reasoning_summary": "Manual",
                "decision_kind": "no_mapping",
                "state": "TX",
            }
        )


@pytest.mark.parametrize(
    "entries", [[], [("pending", "Café"), ("approved", "=1+1"), ("rejected", None)]]
)
def test_staging_download_returns_all_review_statuses_as_csv(entries):
    connection = MagicMock()
    cursor = connection.execute.return_value
    cursor.description = [("review_status",), ("reasoning_summary",)]
    cursor.__iter__.return_value = iter(entries)
    app = FastAPI()
    app.include_router(create_memory_router(lambda: nullcontext(connection)))

    response = TestClient(app).get("/api/tier3/staging/export")

    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="tier3-staging.csv"'
    assert response.headers["content-type"].startswith("text/csv")
    parsed = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    expected = [["pending", "Café"], ["approved", "'=1+1"], ["rejected", ""]] if entries else []
    assert parsed == [["review_status", "reasoning_summary"], *expected]
    (sql,) = connection.execute.call_args.args
    assert "archived=0" in sql and "OFFSET" not in sql and "WHERE s.review_status" not in sql

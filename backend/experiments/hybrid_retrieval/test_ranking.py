import math

import pytest

from experiments.hybrid_retrieval.ranking import (
    bm25_index,
    bm25_rank,
    metrics,
    reciprocal_rank_fusion,
    tokens,
)


def column(cid, text):
    return {"canonical_id": cid, "canonical_name": text, "aliases": [], "abbreviations": []}


def test_token_boundaries_and_no_substring_match():
    assert tokens("Provider_NPI Language42 ZipCode") == [
        "provider",
        "npi",
        "language42",
        "zip",
        "code",
    ]
    index = bm25_index([column("a", "NPI"), column("b", "NPI2")])
    assert [r["canonical_id"] for r in bm25_rank("NPI", index)] == ["a"]


def test_bm25_hand_calculated_single_term_and_length_normalisation():
    index = bm25_index([column("a", "npi"), column("b", "medicaid id")])
    result = bm25_rank("npi", index)
    expected = math.log(1 + 1.5 / 1.5) * 2.2 / (1 + 1.2 * (0.25 + 0.75 / 1.5))
    assert result[0]["bm25_score"] == pytest.approx(expected)
    assert bm25_rank("npi npi", index) == result  # unique query terms by design


def test_empty_or_zero_evidence_is_not_fabricated():
    assert bm25_rank("npi", bm25_index([])) == []
    assert bm25_rank("zzz", bm25_index([column("a", "NPI")])) == []
    assert reciprocal_rank_fusion([[], []]) == []


def test_rrf_formula_window_and_zero_score_for_absent_item():
    results = reciprocal_rank_fusion([["a", "b", "c"], ["b", "d"]], window=2)
    assert results[0]["canonical_id"] == "b"
    assert results[0]["rrf_score"] == pytest.approx(1 / 62 + 1 / 61)
    assert "c" not in [r["canonical_id"] for r in results]
    assert next(r for r in results if r["canonical_id"] == "a")["rrf_score"] == pytest.approx(
        1 / 61
    )


def test_fusion_ties_and_input_validation():
    assert [r["canonical_id"] for r in reciprocal_rank_fusion([["b"], ["a"]])] == ["a", "b"]
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([["a", "a"]])
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([["a"]], window=0)
    with pytest.raises(ValueError):
        bm25_index([], b=2)


def test_recall_denominators_exclude_ambiguous_and_no_valid_mapping():
    result = metrics(
        [
            {"expected": ["a"], "ranking": ["b", "a"]},
            {"expected": ["c"], "ranking": ["c"]},
            {"expected": [], "ranking": ["b"]},
        ]
    )
    assert result["positive_cases"] == 2
    assert result["recall_at_1"] == 0.5
    assert result["recall_at_5"] == 1
    assert result["mrr"] == 0.75

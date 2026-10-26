"""Math, isolation and provenance regressions for the production shortlist."""

import math

import pytest

from app.semantic.config import INSTRUCTION_VERSION
from app.semantic.hybrid import bm25_index, bm25_rank, hybrid_top_k, reciprocal_rank_fusion, tokens
from app.semantic.meanings import load_meanings
from app.semantic.query_context import build_query_context
from app.semantic.similarity import normalize_vector


def column(cid, text):
    return {"canonical_id": cid, "canonical_name": text, "aliases": [], "abbreviations": []}


def test_bm25_exact_tokens_and_hand_calculated_length_normalisation():
    assert tokens("Provider_NPI ZipCode NPI2") == ["provider", "npi", "zip", "code", "npi2"]
    index = bm25_index([column("a", "npi"), column("b", "medicaid id")])
    result = bm25_rank("npi", index)
    assert result == bm25_rank("npi npi", index)
    expected = math.log(2) * 2.2 / (1 + 1.2 * (0.25 + 0.75 / 1.5))
    assert result[0]["bm25_score"] == pytest.approx(expected)
    assert bm25_rank("npi2", index) == []


def test_rrf_uses_rank_not_score_and_enforces_ten_per_branch():
    a = [f"a{i:02}" for i in range(15)]
    b = ["a01"] + [f"b{i:02}" for i in range(14)]
    result = reciprocal_rank_fusion([a, b])
    assert result[0] == {"canonical_id": "a01", "rrf_score": 1 / 62 + 1 / 61}
    assert len(result) == 19
    assert not {"a10", "b09"} & {r["canonical_id"] for r in result}
    assert reciprocal_rank_fusion([[], []]) == []
    assert reciprocal_rank_fusion([["b"], ["a"]])[0]["canonical_id"] == "a"
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([["a", "a"]])


def test_bm25_can_rescue_dense_rank_eleven_without_faking_cosine():
    columns = [column(str(i), "unrelated") for i in range(12)]
    columns[10] = column("10", "National Provider Identifier")
    vectors = [
        {"canonical_id": str(i), "vector": normalize_vector([1.0 - i / 20, i / 20], 2)}
        for i in range(12)
    ]
    result = hybrid_top_k(
        [1, 0], {"raw_header": "National Provider Identifier"}, columns, vectors, 20
    )
    rescued = next(r for r in result if r["canonical_id"] == "10")
    assert rescued["cosine_rank"] == 11 and rescued["bm25_rank"] == 1
    assert rescued["rrf_score"] == pytest.approx(1 / 61)
    assert rescued["similarity_score"] == pytest.approx(2**-0.5)
    assert not rescued["cosine_contributed"] and rescued["bm25_contributed"]
    assert len(hybrid_top_k([1, 0], {"raw_header": "NPI"}, columns, vectors, 5)) == 5
    assert result == hybrid_top_k(
        [1, 0], {"raw_header": "National Provider Identifier"}, columns[::-1], vectors[::-1], 20
    )


def test_scope_and_empty_lexical_evidence():
    columns = [column("a", "NPI")]
    vectors = [
        {"canonical_id": "a", "vector": [1, 0]},
        {"canonical_id": "foreign", "vector": [1, 0]},
    ]
    result = hybrid_top_k([1, 0], {"raw_header": "zzzz"}, columns, vectors, 5)
    assert [r["canonical_id"] for r in result] == ["a"]
    assert result[0]["bm25_rank"] is None
    assert result[0]["rrf_score"] == pytest.approx(1 / 61)
    with pytest.raises(ValueError):
        hybrid_top_k([1, 0], {}, columns, [], 5)


def test_meanings_distinguish_provider_ids_and_query_ignores_surrounding_noise():
    assert len(INSTRUCTION_VERSION) <= 20  # SQL index identity column limit.
    meanings = load_meanings()
    assert len(meanings) == 34
    assert "nationwide" in meanings["PROVIDER_NPI"]["definition"]
    assert "State Medicaid" in meanings["PROVIDER_MEDICAID_ID"]["definition"]
    assert "National Provider Identifier" in meanings["PROVIDER_NPI"]["aliases"]
    source = {
        "raw_header": "National Provider Identifier",
        "sample_values": ["PRIVATE"],
        "neighbor_headers": {"left": "Medicaid ID"},
        "inferred_data_type": "number",
    }
    assert build_query_context(source, {"lob": "MEDICAID"}) == build_query_context(
        {"raw_header": source["raw_header"]}, {"lob": "OTHER"}
    )

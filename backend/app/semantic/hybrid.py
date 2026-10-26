"""Deterministic, schema-scoped BM25 + cosine retrieval with equal-weight RRF."""

import math
import re
import unicodedata
from collections import Counter

from app.semantic.config import RETRIEVAL_VERSION, RETRIEVAL_WINDOW, RRF_CONSTANT
from app.semantic.similarity import cosine_top_k


def tokens(text):
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(text or ""))
    text = unicodedata.normalize("NFKC", text).casefold().replace("_", " ")
    return re.findall(r"[^\W_]+", text, flags=re.UNICODE)


def lexical_document(column):
    """Same business metadata as the production embedding document, without field labels."""
    return (
        "\n".join(
            str(column.get(field) or "")
            for field in (
                "canonical_name",
                "domain",
                "description",
                "business_definition",
                "data_type",
            )
        )
        + "\n"
        + "\n".join(column.get("aliases", []) + column.get("abbreviations", []))
    )


def bm25_index(columns, k1=1.2, b=0.75):
    if not (k1 > 0 and 0 <= b <= 1):
        raise ValueError("Invalid BM25 parameters.")
    records = sorted(columns, key=lambda item: item["canonical_id"])
    counts = [Counter(tokens(lexical_document(item))) for item in records]
    lengths = [sum(count.values()) for count in counts]
    frequency = Counter(term for count in counts for term in count)
    return {
        "ids": [item["canonical_id"] for item in records],
        "counts": counts,
        "lengths": lengths,
        "average_length": sum(lengths) / len(lengths) if lengths else 0,
        "df": frequency,
        "k1": k1,
        "b": b,
    }


def bm25_rank(query, index):
    terms = sorted(set(tokens(query)))
    total, average = len(index["ids"]), index["average_length"]
    if not total or not average or not terms:
        return []
    scored = []
    for identifier, counts, length in zip(
        index["ids"], index["counts"], index["lengths"], strict=True
    ):
        score = 0.0
        for term in terms:
            tf = counts.get(term, 0)
            if not tf:
                continue
            idf = math.log(1 + (total - index["df"][term] + 0.5) / (index["df"][term] + 0.5))
            denominator = tf + index["k1"] * (1 - index["b"] + index["b"] * length / average)
            score += idf * tf * (index["k1"] + 1) / denominator
        if score > 0:
            scored.append({"canonical_id": identifier, "bm25_score": score})
    return sorted(scored, key=lambda item: (-item["bm25_score"], item["canonical_id"]))


def reciprocal_rank_fusion(rankings, rank_constant=RRF_CONSTANT, window=RETRIEVAL_WINDOW):
    """Equal-weight RRF, rank starts at 1; absent items add no score."""
    if rank_constant < 1 or window < 1:
        raise ValueError("RRF constant and window must be positive.")
    scores = Counter()
    for ranking in rankings:
        seen = set()
        for rank, identifier in enumerate(ranking[:window], 1):
            if identifier in seen:
                raise ValueError("A ranking must not contain duplicate canonical IDs.")
            seen.add(identifier)
            scores[identifier] += 1 / (rank_constant + rank)
    return [
        {"canonical_id": identifier, "rrf_score": score}
        for identifier, score in sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    ]


def hybrid_top_k(query_vector, header, columns, vectors, top_k, lexical_index=None):
    """Fuse up to 10 per branch; retain independent raw scores and branch ranks."""
    if top_k < 1:
        raise ValueError("Top-K must be positive.")
    # Both branches must see exactly the same eligible catalogue, including in evaluations.
    identifiers = {column["canonical_id"] for column in columns}
    eligible = [entry for entry in vectors if entry["canonical_id"] in identifiers]
    if {entry["canonical_id"] for entry in eligible} != identifiers:
        raise ValueError("Catalogue and embedding IDs must agree.")
    dense = cosine_top_k(query_vector, eligible, len(eligible))
    lexical = bm25_rank(
        header.get("raw_header") or header.get("normalized_header") or "",
        lexical_index if lexical_index is not None else bm25_index(columns),
    )
    dense_by_id = {row["canonical_id"]: (rank, row) for rank, row in enumerate(dense, 1)}
    lexical_by_id = {row["canonical_id"]: (rank, row) for rank, row in enumerate(lexical, 1)}
    fused = reciprocal_rank_fusion(
        [[row["canonical_id"] for row in branch] for branch in (dense, lexical)]
    )
    result = []
    for rank, row in enumerate(fused[:top_k], 1):
        identifier = row["canonical_id"]
        cosine_rank, cosine = dense_by_id[identifier]
        bm25_position, bm25 = lexical_by_id.get(identifier, (None, {"bm25_score": 0.0}))
        result.append(
            {
                **row,
                "rank": rank,
                "similarity_score": cosine["similarity_score"],
                "cosine_rank": cosine_rank,
                "bm25_rank": bm25_position,
                "bm25_score": bm25["bm25_score"],
                "cosine_contributed": cosine_rank <= RETRIEVAL_WINDOW,
                "bm25_contributed": bm25_position is not None and bm25_position <= RETRIEVAL_WINDOW,
                "retrieval_method": RETRIEVAL_VERSION,
                "retrieval_window": RETRIEVAL_WINDOW,
                "rrf_constant": RRF_CONSTANT,
            }
        )
    return result


def retrieval_evidence(candidate):
    """Small provenance record; old candidates remain valid without hybrid fields."""
    return {
        key: candidate[key]
        for key in (
            "retrieval_method",
            "retrieval_window",
            "rrf_constant",
            "rrf_score",
            "cosine_rank",
            "bm25_rank",
            "bm25_score",
            "similarity_score",
            "cosine_contributed",
            "bm25_contributed",
        )
        if key in candidate
    }

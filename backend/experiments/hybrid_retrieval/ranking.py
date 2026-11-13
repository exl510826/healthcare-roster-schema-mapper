"""Offline retrieval experiment. No runtime routes, database writes or decision models."""

import math
import re
import unicodedata
from collections import Counter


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


def reciprocal_rank_fusion(rankings, rank_constant=60, window=15):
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


def metrics(rows):
    positives = [row for row in rows if row["expected"]]
    result = {"positive_cases": len(positives), "other_cases": len(rows) - len(positives)}
    for k in (1, 3, 5, 10, 15):
        result[f"recall_at_{k}"] = (
            sum(bool(set(row["expected"]) & set(row["ranking"][:k])) for row in positives)
            / len(positives)
            if positives
            else None
        )
    result["mrr"] = (
        sum(
            next((1 / (i + 1) for i, cid in enumerate(row["ranking"]) if cid in row["expected"]), 0)
            for row in positives
        )
        / len(positives)
        if positives
        else None
    )
    return result

import numpy as np


def normalize_vector(value, dimension):
    vector = np.asarray(value, dtype=np.dtype("<f4"))
    if vector.shape != (dimension,) or not np.all(np.isfinite(vector)):
        raise ValueError("Embedding response has invalid dimension or nonfinite values.")
    norm = np.linalg.norm(vector.astype(np.float64))
    if norm <= 0:
        raise ValueError("Embedding response has zero length.")
    return (vector / norm).astype("<f4")


def serialize_vector(value, dimension):
    return normalize_vector(value, dimension).tobytes()


def deserialize_vector(value, dimension):
    if len(value) != dimension * 4:
        raise ValueError("Stored embedding has invalid byte length.")
    return normalize_vector(np.frombuffer(value, dtype="<f4"), dimension)


def cosine_top_k(query, entries, top_k):
    if not entries:
        return []
    # SQL does not promise retrieval order. A stable matrix row order also keeps
    # BLAS reduction paths stable (including the final partial block of rows).
    entries = sorted(entries, key=lambda item: item["canonical_id"])
    matrix = np.stack([item["vector"] for item in entries]).astype(np.float64)
    # Float64 accumulation over stored float32 vectors; canonical ID breaks exact ties.
    scores = matrix @ np.asarray(query, dtype=np.float64)
    ranked = sorted(
        zip(entries, scores, strict=True),
        key=lambda pair: (-float(pair[1]), pair[0]["canonical_id"]),
    )[:top_k]
    return [
        {
            "canonical_id": entry["canonical_id"],
            "rank": rank,
            "similarity_score": float(np.clip(score, -1, 1)),
        }
        for rank, (entry, score) in enumerate(ranked, 1)
    ]

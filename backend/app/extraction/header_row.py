from app.inference.data_types import primitive_type
from app.normalization.headers import cell_text


def detect_header_row(rows: list[list], scan_rows: int) -> dict:
    width = max((len(row) for row in rows), default=0)
    candidates = []
    for index, row in enumerate(rows[:scan_rows]):
        nonempty = [value for value in row if cell_text(value).strip()]
        if not nonempty:
            continue
        text_ratio = sum(primitive_type(value) == "string" for value in nonempty) / len(nonempty)
        uniqueness = len({cell_text(value).strip().lower() for value in nonempty}) / len(nonempty)
        density = len(nonempty) / max(width, 1)
        # Header-like short text with real variation in the next row gets a small boost.
        short_text = sum(
            isinstance(value, str)
            and len(value.strip()) <= 60
            and not value.startswith("=")
            and not any(char.isdigit() for char in value)
            for value in nonempty
        ) / len(nonempty)
        following = rows[index + 1] if index + 1 < len(rows) else []
        differences = sum(
            primitive_type(a) != primitive_type(b) for a, b in zip(row, following, strict=False)
        ) / max(width, 1)
        score = round(
            0.30 * density
            + 0.20 * text_ratio
            + 0.15 * uniqueness
            + 0.20 * short_text
            + 0.15 * differences
            - 0.10 * (1 - uniqueness),
            4,
        )
        candidates.append({"row_index": index, "score": score})
    candidates.sort(key=lambda candidate: (-candidate["score"], candidate["row_index"]))
    if not candidates:
        return {
            "suggested_header_row": None,
            "candidate_scores": [],
            "detection_status": "no_candidate",
        }
    best = candidates[0]
    margin = best["score"] - candidates[1]["score"] if len(candidates) > 1 else best["score"]
    status = "confident" if best["score"] >= 0.80 and margin >= 0.08 else "ambiguous"
    return {
        "suggested_header_row": best["row_index"],
        "candidate_scores": candidates,
        "detection_status": status,
    }

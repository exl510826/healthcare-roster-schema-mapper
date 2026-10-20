"""Bounded, deterministic header ranking. Scores are evidence, not probabilities."""

import re

from app.extraction.header_labels import HEALTHCARE_LABELS, LABEL_VERSION
from app.inference.data_types import primitive_type
from app.normalization.headers import cell_text, normalize_header

SCORING_VERSION = "header-evidence-v3"
WEIGHTS = {
    "filled_cells": 0.20,
    "text_cells": 0.10,
    "unique_labels": 0.05,
    "label_style": 0.10,
    "known_labels": 0.30,
    "following_records": 0.15,
    "value_transition": 0.10,
    "data_values": -0.20,
    "sentences_or_formulas": -0.20,
}


def label_match(value, labels):
    text = cell_text(value).strip()
    if text.startswith("="):
        return False, False
    normalized = normalize_header(text)
    if normalized in labels:
        return True, False
    if len(text) > 60 or len(text.split()) > 8:
        return False, False
    # This comparison key never replaces the actual extracted header.
    spaced = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", normalized)
    unnumbered = re.sub(r"(?:^\d+\s+|\s+\d+$)", "", spaced).strip()
    unqualified = re.sub(
        r"^(?:primary|secondary|tertiary|first|second|third|addl|additional)\s+",
        "",
        unnumbered,
    )
    return unqualified in labels, unqualified in labels and spaced != unnumbered


def instruction_text(value):
    normalized = normalize_header(value)
    directive = re.search(r"\b(?:must|should|please|is required|are required)\b",
                          " ".join(normalized.split()[:10]))
    return bool(directive or re.match(
        r"^(?:instructions?|notes?|readme|please|provide|include|enter|ensure|"
        r"do not|must|important|warning|this file|this sheet|this roster)\b",
        normalized,
    ))


def descriptive_label(value, labels):
    """Recognize a field noun phrase at the start, never a keyword anywhere in prose."""
    text = cell_text(value).strip()
    if text.startswith("=") or instruction_text(text):
        return False
    if len(text) <= 60 and len(text.split()) <= 8:
        return False
    if len(text) > 1000:
        return False
    normalized = normalize_header(text)
    # e.g. Legal First Name of..., Two-Letter State or..., Provider's Date of Birth...
    qualified = re.sub(
        r"^(?:(?:legal|primary|secondary|additional|individual|rendering|enrolled|preferred|"
        r"two letter|five digit|healthcare|provider s|provider)\s+){1,6}",
        "",
        normalized,
    )
    if normalized.startswith("indicator showing whether ") or normalized.startswith(
        "indicator whether "
    ):
        return True
    return any(
        prefix in labels
        for key in (normalized, qualified)
        for count in range(1, min(len(key.split()), 8) + 1)
        if (prefix := " ".join(key.split()[:count]))
    )


def value_kind(value):
    text = cell_text(value).strip()
    kind = primitive_type(value)
    if kind != "string":
        return kind
    # Identifiers stay text in extraction, but still look like data in row scoring.
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        return "number"
    if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", text):
        return "email"
    if re.fullmatch(r"[+()\d][\d\s().-]{5,}(?:\s*(?:x|ext\.?)[ ]*\d+)?", text, re.I):
        return "phone_or_id"
    return "string"


def row_signals(row, labels):
    nonempty = [value for value in row if cell_text(value).strip()]
    matches = [label_match(value, labels) for value in nonempty]
    descriptions = [descriptive_label(value, labels) for value in nonempty]
    return {
        "filled": len(nonempty),
        "text": sum(primitive_type(value) == "string" for value in nonempty),
        "unique": len({cell_text(value).strip().lower() for value in nonempty}),
        "style": sum(
            isinstance(value, str)
            and not value.strip().startswith("=")
            and not instruction_text(value)
            and value_kind(value) == "string"
            and (description or (len(value.strip()) <= 60 and len(value.split()) <= 8))
            for value, description in zip(nonempty, descriptions, strict=True)
        ),
        "known": sum(
            match or description
            for (match, _), description in zip(matches, descriptions, strict=True)
        ),
        "descriptive": sum(descriptions),
        "numbered": sum(numbered for _, numbered in matches),
        "data": sum(value_kind(value) not in {"string", "unknown"} for value in nonempty),
        "narrative": sum(
            ((len(cell_text(value).strip()) > 60 or len(cell_text(value).split()) > 8)
             and not description and not match)
            or instruction_text(value)
            or cell_text(value).strip().startswith("=")
            for value, description, (match, _) in zip(nonempty, descriptions, matches, strict=True)
        ),
    }


def detect_header_row(rows: list[list], scan_rows: int, known_labels=()) -> dict:
    labels = HEALTHCARE_LABELS | frozenset(
        normalize_header(label) for label in known_labels if cell_text(label).strip()
    )
    width = max((len(row) for row in rows), default=0)
    bounded = rows[: max(scan_rows, 0) + 5]
    signals = [row_signals(row, labels) for row in bounded]
    candidates = []
    for index, row in enumerate(bounded[: max(scan_rows, 0)]):
        signal = signals[index]
        filled = signal["filled"]
        if not filled:
            continue
        following = [
            (other, stats)
            for other, stats in zip(
                bounded[index + 1 : index + 6], signals[index + 1 : index + 6], strict=True
            )
            if stats["filled"]
        ][:3]
        records = [
            other
            for other, stats in following
            if abs(stats["filled"] - filled) / max(width, 1) <= 0.25
            and sum(
                bool(cell_text(a).strip()) and bool(cell_text(b).strip())
                for a, b in zip(row, other, strict=False)
            ) / filled >= 0.60
            and stats["known"] / stats["filled"] <= 0.35
            and stats["narrative"] / stats["filled"] <= 0.25
        ]
        transitions = sum(
            primitive_type(value) == "string"
            and value_kind(value) == "string"
            and sum(
                column < len(other)
                and value_kind(other[column]) not in {"string", "unknown"}
                for other in records
            )
            >= max(1, len(records) // 2 + 1)
            for column, value in enumerate(row)
            if cell_text(value).strip()
        )
        components = {
            "filled_cells": filled / max(width, 1),
            "text_cells": signal["text"] / filled,
            "unique_labels": signal["unique"] / filled,
            "label_style": signal["style"] / filled,
            "known_labels": signal["known"] / filled,
            "following_records": len(records) / len(following) if following else 0,
            "value_transition": transitions / filled,
            "data_values": signal["data"] / filled,
            "sentences_or_formulas": signal["narrative"] / filled,
        }
        contributions = {key: round(WEIGHTS[key] * value, 4) for key, value in components.items()}
        score = round(max(0, min(1, sum(WEIGHTS[k] * v for k, v in components.items()))), 4)
        reasons = [
            f"{filled} of {width} column positions are filled.",
            f"{signal['known']} of {filled} filled cells match known column labels.",
            f"{len(records)} following rows look like records.",
        ]
        if signal["numbered"]:
            reasons.append(f"{signal['numbered']} numbered column labels recognized.")
        if signal["descriptive"]:
            reasons.append(f"{signal['descriptive']} long field descriptions recognized as labels.")
        if transitions:
            reasons.append(
                f"{transitions} columns have numbers, dates or other values below labels."
            )
        if signal["data"]:
            reasons.append(f"{signal['data']} cells look like data values rather than labels.")
        if signal["narrative"]:
            reasons.append(
                f"{signal['narrative']} cells look like instructions, "
                "unrecognized long text or formulas."
            )
        candidates.append(
            {"row_index": index, "score": score, "reasons": reasons, "components": contributions}
        )
    candidates.sort(key=lambda candidate: (-candidate["score"], candidate["row_index"]))
    metadata = {"scoring_version": SCORING_VERSION, "label_version": LABEL_VERSION}
    if not candidates:
        return {
            **metadata,
            "suggested_header_row": None,
            "candidate_scores": [],
            "detection_status": "no_candidate",
        }
    best = candidates[0]
    margin = best["score"] - candidates[1]["score"] if len(candidates) > 1 else best["score"]
    status = "confident" if best["score"] >= 0.80 and margin >= 0.08 else "ambiguous"
    return {
        **metadata,
        "suggested_header_row": best["row_index"],
        "candidate_scores": candidates,
        "detection_status": status,
    }

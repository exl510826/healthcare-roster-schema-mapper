import json
import math


def output_schema(candidates):
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["decision", "canonical_id", "confidence", "reasoning_summary"],
        "properties": {
            "decision": {"type": "string", "enum": ["map", "no_valid_mapping", "needs_review"]},
            "canonical_id": {"enum": [None, *[item["canonical_id"] for item in candidates]]},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "reasoning_summary": {"type": "string", "minLength": 1, "maxLength": 500},
        },
    }


def validate_qwen_output(value, candidates):
    result = json.loads(value) if isinstance(value, str) else value
    if not isinstance(result, dict) or set(result) != set(output_schema(candidates)["required"]):
        raise ValueError("Invalid structured response fields.")
    decision = result["decision"]
    if decision not in {"map", "no_valid_mapping", "needs_review"}:
        raise ValueError("Invalid decision.")
    if (
        decision == "map"
        and result["canonical_id"] not in {item["canonical_id"] for item in candidates}
    ) or (decision != "map" and result["canonical_id"] is not None):
        raise ValueError("Candidate is outside the bounded decision space.")
    confidence, summary = result["confidence"], result["reasoning_summary"]
    if (
        type(confidence) not in (int, float)
        or not math.isfinite(confidence)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("Invalid raw model confidence.")
    if (
        not isinstance(summary, str)
        or not summary.strip()
        or len(summary) > 500
        or any(ord(char) < 32 for char in summary)
        or any(
            marker in summary.casefold() for marker in ("<think", "</think", "reasoning_content")
        )
    ):
        raise ValueError("Only a concise reasoning summary is accepted.")
    return {**result, "reasoning_summary": summary.strip()}

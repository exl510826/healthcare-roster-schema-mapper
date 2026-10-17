"""Explicit browser-test factory. Never loaded by the production app starter.

Real SQL, migrations, embedding model, APIs and UI; bounded decision fixtures except
the two explicitly named live probes. No runtime header switches exist in app code.
"""

import json

from app.main import create_app
from app.reasoning.jev import invoke_jev
from app.reasoning.qwen_ollama import invoke_local_qwen


def create_browser_app():
    import os

    os.environ["LOCAL_ONLY"] = "false"  # Explicit test factory; bounded provider fixtures.

    def jev(payload, candidates, settings):
        name = payload["state"]["normalized_header"]
        if "live jev" in name:
            return invoke_jev(payload, candidates, settings)
        if any(marker in name for marker in ("live fallback", "both failed", "fallback")):
            return {"status": "unavailable"}
        selected = next(
            item for item in candidates if item["canonical_id"].startswith("synthetic.")
        )
        ambiguous = "ambiguous" in name
        negative = "negative" in name
        return {
            "status": "ok",
            "decision": "no_valid_mapping" if negative else "map",
            "canonical_id": None if negative else selected["canonical_id"],
            "probability": 0.5 if ambiguous else 0.95,
            "runner_up_probability": 0.45 if ambiguous else 0.03,
            "raw_choice": "NO_VALID_MAPPING" if negative else selected["canonical_id"],
            "model": "synthetic-browser-jev",
        }

    def qwen(messages, candidates, settings):
        data = json.loads(messages[1][1])
        name = data["source"]["normalized_header"]
        if "live fallback" in name:
            return invoke_local_qwen(messages, candidates, settings)
        if "both failed" in name:
            raise TimeoutError("Synthetic local model outage")
        if "needs review" in name:
            return {
                "decision": "needs_review",
                "canonical_id": None,
                "confidence": 0.2,
                "reasoning_summary": "Synthetic ambiguous evidence requires review.",
            }
        selected = next(
            item for item in candidates if item["canonical_id"].startswith("synthetic.")
        )
        return {
            "decision": "map",
            "canonical_id": selected["canonical_id"],
            "confidence": 0.91,
            "reasoning_summary": "Synthetic Qwen evidence aligns with this candidate.",
        }

    return create_app(jev_invoke=jev, qwen_invoke=qwen)

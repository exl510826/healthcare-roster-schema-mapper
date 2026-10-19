import base64
import hashlib
import hmac
import json
import time

from fastapi import HTTPException


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


def sign_evidence(evidence, secret):
    payload = base64.urlsafe_b64encode(
        json.dumps(
            {**evidence, "expires_at": int(time.time()) + 3600},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode()
    ).decode()
    signature = hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + signature


def verify_evidence(token, secret, allow_expired=False):
    try:
        payload, signature = token.split(".")
        expected = hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid signature")
        value = json.loads(base64.urlsafe_b64decode(payload))
        if not allow_expired and value["expires_at"] < time.time():
            raise ValueError("Expired")
        return value
    except (ValueError, KeyError, TypeError):
        raise HTTPException(
            409,
            "AI evidence expired or changed. Request a new recommendation "
            "or choose a manual mapping.",
        ) from None


def build_ai_provenance(result, settings, index_id):
    jev, qwen = result["jev"], result.get("qwen")
    source = (
        "jev"
        if not result["escalation_reason"]
        else ("qwen_after_jev" if jev.get("status") == "ok" else "qwen_fallback")
    )
    return {
        "source": source,
        "jev_status": jev["status"],
        "jev_model": jev.get("model", settings["jev_model"]),
        "jev_choice": jev.get("raw_choice"),
        "jev_probability": jev.get("probability"),
        "jev_confidence": jev.get("confidence"),
        "jev_probabilities": jev.get("probabilities"),
        "jev_http_status": jev.get("http_status"),
        "sample_context_version": "v1-masked-3x64",
        "jev_input_tokens": jev.get("input_tokens"),
        "jev_runner_up_probability": jev.get("runner_up_probability"),
        "escalated_to_qwen": bool(result["escalation_reason"]),
        "escalation_reason": result["escalation_reason"],
        "slm_model": settings["model"] if qwen else None,
        "slm_model_revision": qwen.get("model_revision") if qwen else None,
        "runtime": "ollama" if qwen else None,
        "prompt_version": settings["prompt_version"] if qwen else None,
        "model_confidence_raw": qwen.get("confidence") if qwen else None,
        "model_decision": result["decision"],
        "decision_kind": "no_mapping" if result["decision"] == "no_valid_mapping" else "mapping",
        "semantic_index_version_id": index_id,
        "candidate_rank": result.get("candidate_rank"),
        "original_recommendation": {
            key: result.get(key)
            for key in ("recommendation_source", "decision", "canonical_id", "reasoning_summary")
        },
        "routing_threshold": settings["threshold"],
        "routing_margin": settings["margin"],
    }

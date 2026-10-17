import time

from app.reasoning.jev import build_jev_payload, invoke_jev
from app.reasoning.qwen_ollama import decide_qwen
from app.reasoning.qwen_prompt import build_qwen_prompt
from app.reasoning.routing import escalation_reason


def decide_header(header, context, candidates, settings, jev_invoke=None, qwen_invoke=None):
    if not candidates:
        return {
            "recommendation_source": "needs_review",
            "decision": "needs_review",
            "canonical_id": None,
            "reasoning_summary": "No semantic candidates available.",
            "jev": {"status": "not_invoked"},
            "escalation_reason": None,
        }
    started = time.perf_counter()
    try:
        if settings.get("local_only") or not settings.get("jev_enabled", True):
            jev = {"status": "disabled"}
        else:
            payload = build_jev_payload(header, context, candidates, settings)
            jev = (jev_invoke or invoke_jev)(payload, candidates, settings)
    except Exception:
        jev = {"status": "invalid"}
    jev_ms = (time.perf_counter() - started) * 1000
    reason = escalation_reason(jev, settings)
    qwen, qwen_ms = None, None
    if reason:
        qwen_start = time.perf_counter()
        qwen = decide_qwen(
            build_qwen_prompt(header, context, candidates, jev), candidates, settings, qwen_invoke
        )
        qwen_ms = (time.perf_counter() - qwen_start) * 1000
        decision = qwen["decision"]
        canonical = qwen["canonical_id"]
        source = "qwen" if qwen["status"] == "ok" and decision != "needs_review" else "needs_review"
        summary = qwen["reasoning_summary"]
    else:
        decision, canonical, source = jev["decision"], jev["canonical_id"], "jev"
        name = next(
            (item["canonical_name"] for item in candidates if item["canonical_id"] == canonical),
            "NO_VALID_MAPPING",
        )
        summary = (
            f"JEV selected {name} from the supplied Top-K candidates."
            if decision == "map"
            else ("JEV returned NO_VALID_MAPPING for the supplied candidate set.")
        )
    rank = next((item["rank"] for item in candidates if item["canonical_id"] == canonical), None)
    return {
        "recommendation_source": source,
        "decision": decision,
        "canonical_id": canonical,
        "reasoning_summary": summary,
        "candidate_rank": rank,
        "jev": jev,
        "qwen": qwen,
        "escalation_reason": reason,
        "jev_latency_ms": jev_ms,
        "qwen_latency_ms": qwen_ms,
    }

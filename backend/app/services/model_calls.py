"""Record actual requests before invocation; keep visible answer fields, never private thinking."""

import json
import math
import re

from fastapi import HTTPException

from app.db.catalogue import rows
from app.services.sheet_workflow import encode

STATUSES = {"returned", "timeout", "unavailable", "invalid", "disabled"}
PRIVATE = re.compile(r"<\s*/?\s*think\b|reasoning_content|chain.of.thought", re.I)


def visible_text(value, limit=1000):
    return value[:limit] if isinstance(value, str) and not PRIVATE.search(value) else None


def safe_number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def visible_response(provider, value, request):
    if provider == "jev":
        if not isinstance(value, dict):
            return {"capture_note": "No structured JEV response received."}
        result = {}
        if value.get("status") in STATUSES:
            result["status"] = value["status"]
        if type(value.get("http_status")) is int:
            result["http_status"] = value["http_status"]
        if visible_text(value.get("model")):
            result["model"] = visible_text(value["model"])
        answers = value.get("answers")
        if isinstance(answers, dict):
            result["answers"] = {}
            for key, question in request.get("questions", {}).items():
                answer = answers.get(key)
                if not isinstance(answer, dict):
                    continue
                # Only bounded model answer fields. Unknown response/error fields are omitted.
                result["answers"][key] = {
                    k: visible_text(answer[k]) for k in ("type", "choice") if k in answer
                }
                if "confidence" in answer:
                    result["answers"][key]["confidence"] = safe_number(answer["confidence"])
                probabilities = answer.get("probabilities")
                if isinstance(probabilities, dict):
                    result["answers"][key]["probabilities"] = {
                        k: safe_number(v)
                        for k, v in probabilities.items()
                        if k in question.get("criteria", {})
                    }
        if isinstance(value.get("usage"), dict):
            result["usage"] = {
                k: safe_number(value["usage"].get(k)) for k in ("input_tokens", "output_tokens")
            }
        return result or {"capture_note": "No supported answer fields received."}
    if value is None:
        return {"capture_note": "No complete response received."}
    count = len(value) if isinstance(value, str) else None
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        parsed = None
    if not isinstance(parsed, dict):
        return {
            "capture_note": "Unstructured output omitted to avoid private reasoning.",
            "received_character_count": count,
        }
    result = {}
    for key in request.get("format", {}).get("properties", {}):
        answer = parsed.get(key)
        if not isinstance(answer, dict):
            continue
        result[key] = {
            k: safe_number(answer[k]) if k == "confidence" else visible_text(answer[k])
            for k in ("decision", "canonical_id", "confidence", "reasoning_summary")
            if k in answer
        }
    return result or {"capture_note": "No supported structured answer fields received."}


def record_model_call(factory, run_id, phase, value):
    with factory() as connection:
        if phase == "start":
            allowed = connection.execute(
                "SELECT 1 FROM agent_mapper.sheet_mapping_runs WHERE run_id=? "
                "AND status IN ('queued','running') AND approved_at IS NULL",
                run_id,
            ).fetchone()
            if not allowed:
                raise HTTPException(409, "Mapping run is no longer processing.")
            connection.execute(
                "INSERT agent_mapper.model_call_captures "
                "(request_id,run_id,provider,attempt,status,header_ids_json,"
                "request_json,timeout_seconds) "
                "VALUES(?,?,?,?,'started',?,?,?)",
                value["request_id"],
                run_id,
                value["provider"],
                value["attempt"],
                encode(value["header_ids"]),
                encode(value["request"]),
                value["timeout_seconds"],
            )
        else:
            found = connection.execute(
                "SELECT request_json FROM agent_mapper.model_call_captures "
                "WHERE request_id=? AND run_id=? AND completed_at IS NULL",
                value["request_id"],
                run_id,
            ).fetchone()
            if not found:
                raise HTTPException(409, "Model capture already completed or missing.")
            response = visible_response(value["provider"], value["response"], json.loads(found[0]))
            connection.execute(
                "UPDATE agent_mapper.model_call_captures SET response_json=?,status=?,latency_ms=?,"
                "completed_at=SYSUTCDATETIME() WHERE request_id=? AND run_id=? "
                "AND completed_at IS NULL",
                encode(response),
                value["status"] if value["status"] in STATUSES else "invalid",
                value["latency_ms"],
                value["request_id"],
                run_id,
            )
        connection.commit()


def referenced_requests(records):
    identifiers = set()

    def visit(value):
        if isinstance(value, dict):
            for request in value.get("batch_requests", []):
                if isinstance(request, dict) and re.fullmatch(
                    r"[0-9a-f]{64}", str(request.get("request_id", ""))
                ):
                    identifiers.add(request["request_id"])
            for key in ("original_advice", "provenance", "provenance_json"):
                visit(value.get(key))
            for prior in value.get("retry_history", []):
                visit(prior)

    for row in records:
        visit(row)
    return identifiers


def get_model_calls(connection, run_id, provider):
    from app.services.bulk_mapping import get_run

    run = get_run(connection, run_id)
    if run["status"] in {"queued", "running"}:
        raise HTTPException(409, "Wait until every column finishes before opening model calls.")
    references = referenced_requests(run["rows"])
    # SQL parameter limit is 2100. Revisions can retain many earlier retries.
    found = []
    batches = [list(references)[i : i + 1000] for i in range(0, len(references), 1000)] or [[]]
    for batch in batches:
        found.extend(
            rows(
                connection,
                "SELECT c.*,r.mapping_revision FROM agent_mapper.model_call_captures c "
                "JOIN agent_mapper.sheet_mapping_runs r ON r.run_id=c.run_id "
                "WHERE c.provider=? AND r.source_sheet_id=? AND r.extraction_revision=? AND "
                "(c.run_id=?"
                + (" OR c.request_id IN (" + ",".join("?" for _ in batch) + ")" if batch else "")
                + ")",
                provider,
                run["source_sheet_id"],
                run["extraction_revision"],
                run_id,
                *batch,
            )
        )
    calls = []
    for call in sorted(
        {c["request_id"]: c for c in found}.values(),
        key=lambda c: (c["started_at"], c["request_id"]),
    ):
        call["run_id"] = str(call["run_id"]).lower()
        call["inherited"] = call["run_id"] != run_id
        for key in ("request", "response", "header_ids"):
            call[key] = json.loads(call.pop(key + "_json") or "null")
        if call["completed_at"] is None:
            call["status"] = "unknown"
            call["response"] = {
                "capture_note": "Call was interrupted; the response is unknown. No automatic retry."
            }
        calls.append(call)
    headers = rows(
        connection,
        "SELECT source_header_id,column_letter,raw_header FROM agent_mapper.source_headers "
        "WHERE source_sheet_id=? AND extraction_revision=? ORDER BY column_index",
        run["source_sheet_id"],
        run["extraction_revision"],
    )
    by_id = {str(h["source_header_id"]).lower(): h for h in headers}
    columns = []
    for row in run["rows"]:
        identifier = row["source_header_id"]
        header = by_id.get(identifier, {})
        count = sum(identifier in c["header_ids"] for c in calls)
        columns.append(
            {
                "source_header_id": identifier,
                "column_letter": header.get("column_letter"),
                "raw_header": header.get("raw_header"),
                "tier": row["tier_used"],
                "call_count": count,
                "note": "Captured call(s) below."
                if count
                else "Resolved using approved memory; no model call needed."
                if row["tier_used"].startswith("tier_")
                else "No captured call for this provider. It may have been skipped, "
                "or this run predates capture.",
            }
        )
    return {
        "run_id": run_id,
        "provider": provider,
        "extraction_revision": run["extraction_revision"],
        "mapping_revision": run["mapping_revision"],
        "columns": columns,
        "calls": calls,
        "notice": "Actual saved prompts and visible response fields. "
        "Keys and private thinking are excluded. Older runs cannot be reconstructed. "
        "Samples are limited and masked, but exports can still contain sensitive text.",
    }


def model_calls_document(data, format):
    title = (
        f"{data['provider'].upper()} prompts and responses — "
        f"H{data['extraction_revision']}/M{data['mapping_revision']}"
    )
    parts = [title, data["notice"], "Columns"]

    def block(value):
        text = json.dumps(value, ensure_ascii=False, indent=2, default=str)
        if format == "md":
            fence = "`" * max(3, 1 + max((len(m[0]) for m in re.finditer(r"`+", text)), default=0))
            return fence + "json\n" + text + "\n" + fence
        return text

    parts.append(block(data["columns"]))
    if not data["calls"]:
        parts.append("No captured calls. Historical prompts are not recreated.")
    for call in data["calls"]:
        parts.extend(
            [
                f"Call {call['request_id']} — {call['status']} — "
                f"attempt {call['attempt']} — M{call['mapping_revision']}",
                "Call details",
                block({k: v for k, v in call.items() if k not in {"request", "response"}}),
                "Request / prompt",
                block(call["request"]),
                "Visible response",
                block(call["response"]),
            ]
        )
    return "\n\n".join(parts) + "\n"

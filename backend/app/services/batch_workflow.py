"""Durable checkpoints around bounded provider requests; no business transaction spans inference."""

from fastapi import HTTPException

from app.db.catalogue import current_version, lock_catalogue
from app.db.lob_defaults import defaults_for_catalogue
from app.db.memory import lock_memory
from app.reasoning.batch import iter_batch_decisions
from app.reasoning.config import load_reasoning_settings
from app.reasoning.provenance import build_ai_provenance
from app.reasoning.service import input_identity
from app.reasoning.staging import stage_discovery
from app.semantic.config import load_semantic_settings
from app.semantic.hybrid import retrieval_evidence
from app.semantic.retrieval import prepare_retrieval, retrieve_prepared
from app.services.model_calls import record_model_call
from app.services.sheet_workflow import require_confirmed


def batch_retrieval(prepared, records, settings, embed):
    """Keep persisted shortlists for unfinished rows across fair-queue turns."""
    index = prepared["index"]
    stamp = [index["semantic_index_version_id"], settings["top_k"]] if index else None
    eligible = set(prepared["eligible"])
    cached = {
        row["source_header_id"]: {
            "source_header_id": row["source_header_id"],
            "retrieval_status": "semantic_retrieved",
            "semantic_index_version_id": stamp[0],
            "candidates": row["candidates"],
            "message": None,
        }
        for row in records
        if stamp
        and row.get("candidate_stamp") == stamp
        and row.get("candidates")
        and row["source_header_id"] in eligible
    }
    fresh = retrieve_prepared({**prepared, "eligible": eligible - cached.keys()}, settings, embed)
    return {**{row["source_header_id"]: row for row in fresh["rows"]}, **cached}, stamp


def model_row(row, result, header, context, retrieval, defaults, settings):
    provenance = build_ai_provenance(result, settings, retrieval["semantic_index_version_id"])
    provenance["retrieval_evidence"] = [
        {"canonical_id": c["canonical_id"], "rank": c["rank"], **retrieval_evidence(c)}
        for c in retrieval["candidates"]
    ]
    provenance.update(
        batch_requests=result["batch_requests"],
        prompt_version=result.get("batch_prompt_version"),
        qwen_attempt_count=(result.get("qwen") or {}).get("attempt_count", 0),
        qwen_status=(result.get("qwen") or {}).get("status"),
        semantic_candidate_ids=[c["canonical_id"] for c in retrieval["candidates"]],
        input_hash=input_identity(header, context, retrieval),
        jev_latency_ms=result.get("jev_latency_ms"),
        qwen_latency_ms=result.get("qwen_latency_ms"),
    )
    resolved = result["decision"] in {"map", "no_valid_mapping"}
    canonical = result["canonical_id"]
    return {
        **row,
        "processing_status": "done",
        "candidates": retrieval["candidates"],
        "recommendation": result,
        "provenance_json": provenance,
        "reasoning_summary": result["reasoning_summary"],
        "standardized_col_id": canonical if resolved else None,
        "lob_target_id": defaults.get(canonical, {}).get("default_lob_target_id")
        if resolved
        else None,
        "decision_kind": ("mapping" if canonical else "no_mapping") if resolved else None,
        "status": "draft" if resolved else "needs_review",
        "tier_used": ("jev" if result["recommendation_source"] == "jev" else "slm")
        if resolved
        else "manual",
        "error": None
        if resolved
        else (result.get("qwen") or {}).get("reasoning_summary")
        or "Model unavailable or uncertain. Review this header manually.",
        "duration_ms": sum(r["latency_ms"] for r in result["batch_requests"]),
    }


def process_batched_run(factory, run_id, embed=None, jev=None, qwen=None, one_batch=False):
    from app.services.bulk_mapping import finish_run, get_run, persist_rows

    semantic, settings = load_semantic_settings(), load_reasoning_settings()
    with factory() as connection:
        run = get_run(connection, run_id)
        if run["status"] not in {"queued", "running"}:
            return
        file_id, sheet_id = run["config"]["file_id"], run["source_sheet_id"]
        require_confirmed(connection, file_id, sheet_id, run["extraction_revision"])
        if current_version(connection)["catalogue_version_id"] != run["catalogue_version_id"]:
            raise HTTPException(409, "Catalogue changed before batch processing.")
        prepared = prepare_retrieval(connection, file_id, sheet_id, semantic)
        defaults = defaults_for_catalogue(connection)
        connection.commit()
    unfinished = {r["source_header_id"] for r in run["rows"] if r["processing_status"] != "done"}
    prepared["eligible"] = [i for i in prepared["eligible"] if i in unfinished]
    retrievals, candidate_stamp = batch_retrieval(prepared, run["rows"], semantic, embed)
    memory = {r["source_header_id"]: r for r in prepared["memory"]["suggestions"]}
    headers = {h["source_header_id"]: h for h in prepared["headers"]}
    records = run["rows"]
    by_id = {r["source_header_id"]: index for index, r in enumerate(records)}
    pending = []
    for row in records:
        if row["processing_status"] == "done":
            continue
        identifier = row["source_header_id"]
        retrieval = retrievals[identifier]
        row["candidates"] = retrieval["candidates"]
        row["candidate_stamp"] = (
            candidate_stamp if retrieval["retrieval_status"] == "semantic_retrieved" else None
        )
        suggestion = memory[identifier]
        if row["processing_status"] == "running":
            row.update(
                processing_status="done",
                status="needs_review",
                error="Interrupted batch has an unknown outcome; no automatic retry.",
            )
        elif suggestion["resolution"] == "matched":
            row.update(
                processing_status="done",
                status="draft",
                tier_used=suggestion["tier"],
                standardized_col_id=suggestion.get("standardized_col_id"),
                lob_target_id=suggestion.get("lob_target_id"),
                decision_kind=suggestion.get("decision_kind", "mapping"),
                reasoning_summary=suggestion["reasoning_summary"],
                provenance_json=suggestion.get("provenance") or {},
                duration_ms=0,
            )
        elif suggestion["resolution"] == "conflict":
            row.update(
                processing_status="done",
                memory_conflict=True,
                error="Approved-memory conflict. Resolve manually with a reason.",
            )
        elif not retrieval["candidates"]:
            row.update(
                processing_status="done",
                error=retrieval.get("message") or "No semantic candidates. Review manually.",
            )
        elif row.get("jev_checkpoint") and row["jev_checkpoint"].get(
            "input_hash"
        ) != input_identity(headers[identifier], prepared["memory"]["context"], retrieval):
            row.update(
                processing_status="done", error="Retrieval changed after JEV. Review manually."
            )
        else:
            pending.append(
                {
                    "source_header_id": identifier,
                    "header": headers[identifier],
                    "candidates": retrieval["candidates"],
                    "jev_checkpoint": row.get("jev_checkpoint"),
                }
            )
    with factory() as connection:
        persist_rows(connection, run_id, records, "running")
        connection.commit()
    for event in iter_batch_decisions(
        pending,
        prepared["memory"]["context"],
        settings,
        run_id,
        jev,
        qwen,
        capture=lambda phase, value: record_model_call(factory, run_id, phase, value),
    ):
        with factory() as connection:
            require_confirmed(connection, file_id, sheet_id, run["extraction_revision"])
            if event["event"] == "start":
                for item in event["items"]:
                    records[by_id[item["source_header_id"]]].update(
                        processing_status="running", batch_stage=event["stage"]
                    )
            else:
                for item in event.get("checkpoints", []):
                    identifier = item["source_header_id"]
                    checkpoint = {
                        **item["jev_checkpoint"],
                        "input_hash": input_identity(
                            headers[identifier],
                            prepared["memory"]["context"],
                            retrievals[identifier],
                        ),
                    }
                    records[by_id[identifier]].update(
                        processing_status="pending", batch_stage="qwen", jev_checkpoint=checkpoint
                    )
                if event.get("results"):
                    lock_catalogue(connection, "Shared")
                    lock_memory(connection)
                    current = prepare_retrieval(connection, file_id, sheet_id, semantic)
                    for item in event["results"]:
                        identifier = item["source_header_id"]
                        row = model_row(
                            records[by_id[identifier]],
                            item["result"],
                            headers[identifier],
                            prepared["memory"]["context"],
                            retrievals[identifier],
                            defaults,
                            settings,
                        )
                        from app.services.vector_fields import resolve_vector_rows

                        row = resolve_vector_rows(connection, [row], list(headers.values()))[0]
                        if (
                            identifier not in current["eligible"]
                            or not current["index"]
                            or current["index"]["semantic_index_version_id"]
                            != retrievals[identifier]["semantic_index_version_id"]
                        ):
                            row.update(
                                status="needs_review", error="Evidence changed. Review manually."
                            )
                        elif item["result"]["decision"] in {"map", "no_valid_mapping"}:
                            row["tier3_staging_id"] = stage_discovery(
                                connection,
                                headers[identifier],
                                prepared["memory"]["context"],
                                item["result"],
                                row["provenance_json"],
                                row["lob_target_id"],
                                row["provenance_json"]["input_hash"],
                            )
                        records[by_id[identifier]] = row
            yielding = (
                one_batch
                and event["event"] != "start"
                and any(row["processing_status"] != "done" for row in records)
            )
            persist_rows(connection, run_id, records, "queued" if yielding else "running")
            connection.commit()
        if yielding:
            return
    finish_run(factory, run_id, sheet_id, records, "bounded_batch")

"""Checkpointed sheet jobs and atomic sheet approvals."""

import copy
import json
import logging
import math
import time
import traceback
from collections import Counter
from uuid import uuid4

import pyodbc
from fastapi import HTTPException

from app.db.audit import append_event
from app.db.catalogue import current_version, lock_catalogue, rows
from app.db.diagnostics import log_database_error
from app.db.lob_defaults import defaults_for_catalogue
from app.db.mapping_decisions import get_mapping_workspace, save_mapping_decisions
from app.db.memory import lock_memory
from app.policy.service import evaluate_record, prepare_policy
from app.reasoning.config import load_reasoning_settings, public_settings
from app.reasoning.decision import decide_header
from app.reasoning.provenance import build_ai_provenance, digest
from app.reasoning.service import input_identity
from app.semantic.config import load_semantic_settings
from app.semantic.hybrid import retrieval_evidence
from app.semantic.retrieval import prepare_retrieval, retrieve_prepared
from app.services.sheet_workflow import (
    MAPPING_COMPLETION_JOIN,
    encode,
    require_confirmed,
    sheet_lock,
)

TIER0_APPROVER = "Agent-Mapper (Tier 0)"
logger = logging.getLogger(__name__)


def get_run(connection, run_id, lock=False, *, include_activity=False):
    columns = "r.*,completion.processed_at" if include_activity else "r.*"
    found = rows(
        connection,
        f"SELECT {columns} FROM agent_mapper.sheet_mapping_runs r "
        + ("WITH(UPDLOCK,HOLDLOCK) " if lock else "")
        + (MAPPING_COMPLETION_JOIN + " " if include_activity else "")
        + "WHERE r.run_id=?",
        run_id,
    )
    if not found:
        raise HTTPException(404, "Mapping run not found.")
    run = found[0]
    run["run_id"] = str(run["run_id"]).lower()
    run["source_sheet_id"] = str(run["source_sheet_id"]).lower()
    run["catalogue_version_id"] = str(run["catalogue_version_id"]).lower()
    run["rows"] = json.loads(run.pop("rows_json"))
    run["config"] = json.loads(run.pop("config_json"))
    run["approved_snapshot"] = json.loads(run.pop("approved_snapshot_json") or "null")
    return run


def run_metrics(run):
    distribution = Counter()
    attempts = Counter()
    physical_requests = {}
    processed = resolved = failed = 0
    for row in run["rows"]:
        processed += row.get("processing_status") == "done"
        valid = row.get("status") in {"draft", "approved", "no_mapping"} and (
            row.get("standardized_col_id") or row.get("decision_kind") == "no_mapping"
        )
        resolved += bool(valid)
        failed += bool(row.get("error"))
        distribution[row["tier_used"] if valid else "needs_review"] += 1
        provenance = row.get("provenance_json") or {}
        original = provenance.get("original_advice", provenance)
        if original.get("batch_requests"):
            for request in original["batch_requests"]:
                physical_requests[request["request_id"]] = request
        else:
            if original.get("jev_status") not in {None, "disabled", "not_invoked"}:
                attempts["jev_attempted"] += 1
            if original.get("escalated_to_qwen"):
                attempts["qwen_attempted"] += original.get("qwen_attempt_count", 1)
        for prior in row.get("retry_history", []):
            evidence = prior.get("provenance") or {}
            evidence = evidence.get("original_advice", evidence)
            for request in evidence.get("batch_requests", []):
                physical_requests[request["request_id"]] = request
        if row.get("manual_override"):
            attempts["manual_overrides"] += 1
    for request in physical_requests.values():
        attempts[request["provider"] + "_attempted"] += 1
    return {
        "total": len(run["rows"]),
        "processed": processed,
        "resolved": resolved,
        "unresolved": len(run["rows"]) - resolved,
        "failed": failed,
        "final_sources": dict(distribution),
        "attempts": dict(attempts),
        "no_mapping": sum(r.get("decision_kind") == "no_mapping" for r in run["rows"]),
        "row_duration_ms": {
            name: sorted(durations)[max(0, math.ceil(len(durations) * fraction) - 1)]
            for durations in [
                [r["duration_ms"] for r in run["rows"] if r.get("duration_ms") is not None]
            ]
            if durations
            for name, fraction in [("p50", 0.5), ("p95", 0.95)]
        },
    }


def public_run(run):
    return {
        **run,
        "approval_mode": (
            (run.get("approved_snapshot") or {}).get("approval_mode", "manual")
            if run["status"] == "approved"
            else None
        ),
        "metrics": (run.get("approved_snapshot") or {}).get("metrics") or run_metrics(run),
    }


def persist_rows(connection, run_id, records, status):
    from app.db.source_headers import get_source_headers
    from app.services.vector_fields import resolve_vector_rows

    sheet = connection.execute(
        "SELECT source_sheet_id FROM agent_mapper.sheet_mapping_runs WHERE run_id=?", run_id
    ).fetchone()
    records[:] = resolve_vector_rows(
        connection, records, get_source_headers(connection, str(sheet[0]))
    )
    connection.execute(
        "UPDATE agent_mapper.sheet_mapping_runs SET rows_json=?,status=?,"
        "edit_version=edit_version+1,updated_at=SYSUTCDATETIME() WHERE run_id=? "
        "AND approved_at IS NULL",
        encode(records),
        status,
        run_id,
    )


def retry_eligible(row):
    return bool(
        row.get("error")
        or not row.get("decision_kind")
        or row.get("decision_kind") == "no_mapping"
        or row.get("status") == "needs_review"
    )


def reset_for_retry(row):
    history = row.get("retry_history", []) + [
        {
            "provenance": row.get("provenance_json") or {},
            "recommendation": row.get("recommendation"),
            "error": row.get("error"),
        }
    ]
    return {
        "source_header_id": row["source_header_id"],
        "standardized_col_id": None,
        "lob_target_id": None,
        "decision_kind": None,
        "status": "needs_review",
        "tier_used": "manual",
        "reasoning_summary": "Waiting for requested AI retry.",
        "provenance_json": {},
        "candidates": [],
        "processing_status": "pending",
        "retry_history": history,
    }


def retry_run(connection, run_id, version, header_ids):
    run = get_run(connection, run_id)
    return ensure_run(
        connection,
        run["config"]["file_id"],
        run["source_sheet_id"],
        run["extraction_revision"],
        "retry",
        run_id,
        header_ids,
        version,
    )


def ensure_run(
    connection,
    file_id,
    sheet_id,
    revision,
    action="ensure",
    expected_run=None,
    retry_headers=None,
    expected_edit_version=None,
    *,
    require_manual_approval=False,
):
    try:
        sheet_lock(connection, sheet_id)
        require_confirmed(connection, file_id, sheet_id, revision)
        found = rows(
            connection,
            "SELECT TOP(1) run_id FROM agent_mapper.sheet_mapping_runs "
            "WHERE source_sheet_id=? AND extraction_revision=? "
            "ORDER BY mapping_revision DESC",
            sheet_id,
            revision,
        )
        previous = get_run(connection, str(found[0]["run_id"]).lower()) if found else None
        if action == "ensure" and previous:
            connection.rollback()
            return public_run(previous)
        if action != "ensure":
            if not previous or previous["run_id"] != expected_run:
                raise HTTPException(409, "Current mapping revision changed. Refresh first.")
            if previous["status"] in {"queued", "running"}:
                raise HTTPException(
                    409, "Wait for the current mapping job before creating a revision."
                )
            if action == "edit" and previous["status"] != "approved":
                connection.rollback()
                return public_run(previous)
        if action == "retry":
            if previous["status"] == "approved":
                raise HTTPException(
                    409, "Approved revisions are immutable. Use Edit Mapping first."
                )
            if previous["edit_version"] != expected_edit_version:
                raise HTTPException(409, "Mapping draft changed elsewhere. Refresh first.")
            if (
                previous["catalogue_version_id"]
                != current_version(connection)["catalogue_version_id"]
            ):
                raise HTTPException(
                    409, "Catalogue changed. Re-run Mapping to refresh all evidence."
                )
            selected = set(retry_headers or [])
            by_id = {r["source_header_id"]: r for r in previous["rows"]}
            if not selected or len(selected) != len(retry_headers) or not selected <= by_id.keys():
                raise HTTPException(422, "Choose distinct unresolved headers from this run.")
            if any(not retry_eligible(by_id[identifier]) for identifier in selected):
                raise HTTPException(
                    409, "Retry is only available for unresolved or no-mapping columns."
                )
        connection.execute(
            "DECLARE @r int; EXEC @r=sys.sp_getapplock @Resource='cr002_job_queue',"
            "@LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;"
            "IF @r<0 THROW 51023,'Mapping queue is busy. Retry.',1;"
        )
        if (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.sheet_mapping_runs "
                "WHERE status IN ('queued','running')"
            ).fetchone()[0]
            >= 20
        ):
            raise HTTPException(429, "Mapping queue is full. Resume pending sheets first.")
        workspace = get_mapping_workspace(connection, file_id, sheet_id, revision)
        next_revision = connection.execute(
            "SELECT COALESCE(MAX(mapping_revision),0)+1 FROM agent_mapper.sheet_mapping_runs "
            "WHERE source_sheet_id=?",
            sheet_id,
        ).fetchone()[0]
        records = (
            copy.deepcopy(previous["rows"])
            if action in {"edit", "retry"}
            else [
                {
                    "source_header_id": h["source_header_id"],
                    "standardized_col_id": None,
                    "lob_target_id": None,
                    "status": "needs_review",
                    "decision_kind": None,
                    "tier_used": "manual",
                    "reasoning_summary": "Waiting for classification.",
                    "provenance_json": {},
                    "candidates": [],
                    "processing_status": "pending",
                }
                for h in workspace["headers"]
            ]
        )
        for row in records:
            if row["status"] == "approved":
                row["status"] = "draft"
        if action == "retry":
            records = [
                reset_for_retry(row) if row["source_header_id"] in selected else row
                for row in records
            ]
        identifier = str(uuid4())
        status = "draft" if action == "edit" else "queued"
        version = current_version(connection)["catalogue_version_id"]
        config = {
            **public_settings(load_reasoning_settings()),
            "concurrency": 1,
            "inference_unit": "bounded_batch"
            if load_reasoning_settings()["batch_enabled"]
            else "one_header",
            "file_id": file_id,
            "output_schema_id": workspace.get("output_schema_id"),
            "derived_from": previous["run_id"] if previous else None,
            "retry_header_ids": sorted(retry_headers or []),
            "require_manual_approval": require_manual_approval
            or bool(previous and previous["config"].get("require_manual_approval")),
        }
        connection.execute(
            "INSERT agent_mapper.sheet_mapping_runs(run_id,source_sheet_id,extraction_revision,"
            "mapping_revision,catalogue_version_id,status,rows_json,config_json) "
            "VALUES(?,?,?,?,?,?,?,?)",
            identifier,
            sheet_id,
            revision,
            next_revision,
            version,
            status,
            encode(records),
            encode(config),
        )
        append_event(
            connection,
            identifier,
            "source_sheet",
            sheet_id,
            "mapping_draft_saved" if action == "edit" else "mapping_run_started",
            metadata={
                "run_id": identifier,
                "mapping_revision": next_revision,
                "extraction_revision": revision,
                "action": action,
            },
        )
        if action in {"rerun", "retry"}:
            append_event(
                connection,
                identifier,
                "source_sheet",
                sheet_id,
                "mapping_retry_requested" if action == "retry" else "mapping_rerun_requested",
                metadata={
                    "previous_run": previous["run_id"],
                    "header_ids": sorted(retry_headers or []),
                },
            )
        result = public_run(get_run(connection, identifier))
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def run_pending(factory, run_id, embed=None, jev=None, qwen=None, jev_batch=None, qwen_batch=None):
    # One inference session, fair turns between queued files. No transaction spans inference.
    with factory() as coordinator:
        acquired = coordinator.execute(
            "DECLARE @r int; EXEC @r=sys.sp_getapplock @Resource='cr002_bulk_inference',"
            "@LockMode='Exclusive',@LockOwner='Session',@LockTimeout=0; SELECT @r"
        ).fetchone()[0]
        coordinator.commit()
        if acquired < 0:
            return
        held = True
        try:
            current_id = run_id
            while current_id:
                try:
                    _process_run(factory, current_id, embed, jev, qwen, jev_batch, qwen_batch)
                except Exception as error:
                    # Unknown outcomes are never retried automatically, including paid calls.
                    message = "Run interrupted. Open the run and retry unresolved columns."
                    if isinstance(error, pyodbc.Error):
                        log_database_error(error)
                        message = "Database interrupted mapping. Retry unresolved columns."
                    elif isinstance(error, HTTPException) and error.status_code == 409:
                        message = str(error.detail)
                    frame = traceback.extract_tb(error.__traceback__)[-1]
                    logger.warning(
                        "Mapping run %s interrupted (%s at %s:%d).",
                        current_id, type(error).__name__, frame.name, frame.lineno,
                    )
                    fail_pending_run(factory, current_id, message)
                # Pair this transaction lock with ensure_run. Release the session lock
                # BEFORE releasing an empty queue, preventing an enqueue/lost-wakeup race.
                coordinator.execute(
                    "DECLARE @r int; EXEC @r=sys.sp_getapplock @Resource='cr002_job_queue',"
                    "@LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;"
                    "IF @r<0 THROW 51023,'Mapping queue is busy. Retry.',1;"
                )
                found = coordinator.execute(
                    "SELECT TOP(1) run_id FROM agent_mapper.sheet_mapping_runs "
                    "WHERE status='queued' ORDER BY updated_at,created_at,run_id"
                ).fetchone()
                current_id = str(found[0]).lower() if found else None
                if not current_id:
                    release_inference(coordinator)
                    held = False
                coordinator.commit()
        finally:
            if held:
                coordinator.rollback()
                release_inference(coordinator)
                coordinator.commit()


def release_inference(connection):
    connection.execute(
        "EXEC sys.sp_releaseapplock @Resource='cr002_bulk_inference',@LockOwner='Session'"
    )


def fail_pending_run(factory, run_id, message):
    with factory() as connection:
        run = get_run(connection, run_id)
        if run["status"] in {"queued", "running"}:
            records = [
                {
                    **r,
                    "processing_status": "done",
                    "status": "needs_review",
                    "error": message,
                }
                if r["processing_status"] != "done"
                else r
                for r in run["rows"]
            ]
            persist_rows(connection, run_id, records, "failed")
            connection.commit()


def _process_run(factory, run_id, embed, jev, qwen, jev_batch=None, qwen_batch=None):
    # Legacy per-header injectable callables remain supported for existing integrations/tests.
    # Normal application jobs use the batch providers; no default per-header network loop.
    if not load_reasoning_settings()["batch_enabled"] or (qwen is not None and qwen_batch is None):
        return _process_run_single(factory, run_id, embed, jev, qwen)
    from app.services.batch_workflow import process_batched_run

    return process_batched_run(factory, run_id, embed, jev_batch, qwen_batch, one_batch=True)


def _process_run_single(factory, run_id, embed, jev, qwen):
    semantic = load_semantic_settings()
    settings = load_reasoning_settings()
    with factory() as connection:
        run = get_run(connection, run_id)
        if run["status"] not in {"queued", "running"}:
            return
        file_id, sheet_id = run["config"]["file_id"], run["source_sheet_id"]
        require_confirmed(connection, file_id, sheet_id, run["extraction_revision"])
        if current_version(connection)["catalogue_version_id"] != run["catalogue_version_id"]:
            raise HTTPException(409, "Catalogue changed before this job started.")
        prepared = prepare_retrieval(connection, file_id, sheet_id, semantic)
        defaults = defaults_for_catalogue(connection)
        connection.commit()
    # Batched embeddings, independent Top-K per header. Zero model calls for conflicts/hits.
    retrieved = retrieve_prepared(prepared, semantic, embed)
    candidates = {r["source_header_id"]: r for r in retrieved["rows"]}
    memory = {r["source_header_id"]: r for r in prepared["memory"]["suggestions"]}
    headers = {h["source_header_id"]: h for h in prepared["headers"]}
    records = run["rows"]
    for index, existing in enumerate(records):
        if existing["processing_status"] == "done":
            continue
        if existing["processing_status"] == "running":
            records[index] = {
                **existing,
                "processing_status": "done",
                "status": "needs_review",
                "error": "Interrupted inference has an unknown outcome; no automatic retry.",
            }
            continue
        with factory() as connection:
            require_confirmed(connection, file_id, sheet_id, run["extraction_revision"])
            records[index] = {**existing, "processing_status": "running"}
            persist_rows(connection, run_id, records, "running")
            connection.commit()
        identifier = existing["source_header_id"]
        suggestion = memory.get(identifier, {})
        retrieval = candidates.get(identifier, {})
        started = time.perf_counter()
        row = {
            **existing,
            "processing_status": "done",
            "candidates": retrieval.get("candidates", []),
        }
        if suggestion.get("resolution") == "matched":
            row.update(
                standardized_col_id=suggestion.get("standardized_col_id"),
                lob_target_id=suggestion.get("lob_target_id"),
                decision_kind=suggestion.get("decision_kind", "mapping"),
                tier_used=suggestion["tier"],
                status="draft",
                reasoning_summary=suggestion["reasoning_summary"],
                provenance_json=suggestion.get("provenance") or {},
            )
        elif suggestion.get("resolution") == "conflict":
            row.update(
                error="Approved memory conflict. Resolve it manually with a reason.",
                reasoning_summary=suggestion.get("reasoning_summary", "Memory conflict."),
                memory_conflict=True,
            )
        elif not retrieval.get("candidates"):
            row.update(
                error=retrieval.get("message") or "No valid semantic candidates. Review manually.",
                reasoning_summary="Inference skipped: semantic retrieval unavailable.",
            )
        else:
            result = decide_header(
                headers[identifier],
                prepared["memory"]["context"],
                retrieval["candidates"],
                settings,
                jev,
                qwen,
            )
            provenance = build_ai_provenance(
                result, settings, retrieval["semantic_index_version_id"]
            )
            provenance["retrieval_evidence"] = [
                {"canonical_id": c["canonical_id"], "rank": c["rank"], **retrieval_evidence(c)}
                for c in retrieval["candidates"]
            ]
            provenance.update(
                qwen_attempt_count=(result.get("qwen") or {}).get("attempt_count", 0),
                qwen_status=(result.get("qwen") or {}).get("status"),
                semantic_candidate_ids=[c["canonical_id"] for c in row["candidates"]],
                input_hash=input_identity(
                    headers[identifier], prepared["memory"]["context"], retrieval
                ),
                jev_latency_ms=result.get("jev_latency_ms"),
                qwen_latency_ms=result.get("qwen_latency_ms"),
            )
            row.update(
                provenance_json=provenance,
                recommendation=result,
                reasoning_summary=result["reasoning_summary"],
            )
            if result["decision"] in {"map", "no_valid_mapping"}:
                canonical = result["canonical_id"]
                row.update(
                    standardized_col_id=canonical,
                    lob_target_id=defaults.get(canonical, {}).get("default_lob_target_id"),
                    decision_kind="no_mapping" if canonical is None else "mapping",
                    status="draft",
                    tier_used="jev" if result["recommendation_source"] == "jev" else "slm",
                )
            else:
                row["error"] = "Model unavailable or uncertain. Choose a manual decision."
        row["duration_ms"] = (time.perf_counter() - started) * 1000
        records[index] = row
        with factory() as connection:
            from app.services.vector_fields import resolve_vector_rows

            row = resolve_vector_rows(connection, [row], list(headers.values()))[0]
            records[index] = row
            if row.get("recommendation") and row["recommendation"]["decision"] in {
                "map",
                "no_valid_mapping",
            }:
                from app.reasoning.staging import stage_discovery

                lock_catalogue(connection, "Shared")
                lock_memory(connection)
                require_confirmed(connection, file_id, sheet_id, run["extraction_revision"])
                current = prepare_retrieval(connection, file_id, sheet_id, semantic)
                if (
                    identifier not in current["eligible"]
                    or not current["index"]
                    or current["index"]["semantic_index_version_id"]
                    != retrieval["semantic_index_version_id"]
                ):
                    row.update(
                        status="needs_review",
                        error="Evidence changed during inference. Review manually.",
                    )
                else:
                    row["tier3_staging_id"] = stage_discovery(
                        connection,
                        headers[identifier],
                        prepared["memory"]["context"],
                        row["recommendation"],
                        row["provenance_json"],
                        row["lob_target_id"],
                        row["provenance_json"]["input_hash"],
                    )
            persist_rows(connection, run_id, records, "running")
            connection.commit()
    finish_run(factory, run_id, sheet_id, records, "one_header")


def validate_run(connection, run_id, version):
    run = get_run(connection, run_id, lock=True)
    if run["edit_version"] != version:
        raise HTTPException(409, "Mapping draft changed elsewhere. Refresh and review again.")
    require_confirmed(
        connection, run["config"]["file_id"], run["source_sheet_id"], run["extraction_revision"]
    )
    latest = connection.execute(
        "SELECT MAX(mapping_revision) FROM agent_mapper.sheet_mapping_runs WHERE source_sheet_id=?",
        run["source_sheet_id"],
    ).fetchone()[0]
    if latest != run["mapping_revision"]:
        raise HTTPException(409, "A newer mapping revision exists. Reopen the current draft.")
    if run["status"] in {"queued", "running"}:
        raise HTTPException(409, "Wait for classification to finish before editing.")
    return run


def save_draft(connection, run_id, version, edits):
    try:
        run = get_run(connection, run_id)
        sheet_lock(connection, run["source_sheet_id"])
        run = validate_run(connection, run_id, version)
        if run["status"] == "approved":
            raise HTTPException(409, "Approved revisions are immutable. Use Edit Mapping.")
        workspace = get_mapping_workspace(
            connection, run["config"]["file_id"], run["source_sheet_id"]
        )
        defaults = {c["canonical_id"]: c for c in workspace["canonical_columns"]}
        records = copy.deepcopy(run["rows"])
        by_id = {r["source_header_id"]: r for r in records}
        if len({str(e["source_header_id"]) for e in edits}) != len(edits):
            raise ValueError("Duplicate source header in draft edits.")
        for edit in edits:
            identifier = str(edit["source_header_id"])
            if identifier not in by_id:
                raise ValueError("Header belongs to a different sheet/revision.")
            row = by_id[identifier]
            canonical = edit["standardized_col_id"]
            kind = "no_mapping" if edit["no_mapping"] else "mapping" if canonical else None
            if canonical and canonical not in defaults:
                raise ValueError("Choose an active standard column from this output format.")
            if edit["no_mapping"] and canonical:
                raise ValueError("Clear the standard column when choosing NO_VALID_MAPPING.")
            info = defaults.get(canonical, {})
            target = edit.get(
                "lob_target_id",
                row["lob_target_id"]
                if canonical == row["standardized_col_id"]
                else info.get("default_lob_target_id"),
            )
            if canonical and info.get("field_type") == "vector":
                from app.services.vector_fields import ensure_vector_target

                header = next(
                    h for h in workspace["headers"] if h["source_header_id"] == identifier
                )
                if not target or target == info.get("default_lob_target_id"):
                    instance = ensure_vector_target(connection, canonical, header["raw_header"])
                    target = instance["lob_target_id"]
                else:
                    from app.db.catalogue import get_record

                    instance = get_record(connection, target, "lob")
                    if instance.get("vector_canonical_id") != canonical or not instance["active"]:
                        raise ValueError(
                            "Choose a concrete occurrence belonging to this vector field."
                        )
                row["lob_target_name"] = instance["lob_target_name"]
            elif canonical and target not in info.get("allowed_lob_target_ids", []):
                raise ValueError("Choose an active LOB target allowed for this standard column.")
            if not canonical:
                target = None
            changed = (canonical, target, kind) != (
                row["standardized_col_id"],
                row["lob_target_id"],
                row["decision_kind"],
            )
            if changed or (row.get("error") and kind):
                advice = (row.get("provenance_json") or {}).get(
                    "original_advice", row.get("provenance_json")
                )
                row.update(
                    standardized_col_id=canonical,
                    lob_target_id=target,
                    decision_kind=kind,
                    tier_used="manual",
                    status="draft" if kind else "needs_review",
                    manual_override=True,
                    reasoning_summary="Reviewer manually selected this decision.",
                    provenance_json={
                        "source": "manual",
                        "recommendation_evidence": "historical",
                        "original_advice": advice,
                    },
                    error=None,
                )
            row["rule_overrides"] = edit.get("rule_overrides", [])
            row["conflict_resolution"] = edit.get("conflict_resolution", "").strip()
        persist_rows(connection, run_id, records, "draft")
        append_event(
            connection,
            run_id,
            "source_sheet",
            run["source_sheet_id"],
            "mapping_draft_saved",
            metadata={
                "run_id": run_id,
                "edited_headers": [str(e["source_header_id"]) for e in edits],
            },
        )
        result = public_run(get_run(connection, run_id, include_activity=True))
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def resolve_run_memory(connection, run):
    from app.db.memory import resolve_sheet
    from app.memory.config import load_overlap_threshold

    return resolve_sheet(
        connection, run["config"]["file_id"], run["source_sheet_id"], load_overlap_threshold()
    )


def evaluate_run(connection, run):
    file_id, sheet_id = run["config"]["file_id"], run["source_sheet_id"]
    require_confirmed(connection, file_id, sheet_id, run["extraction_revision"])
    workspace = get_mapping_workspace(connection, file_id, sheet_id)
    version = current_version(connection)
    requests = [
        {**r, "status": "no_mapping" if r.get("decision_kind") == "no_mapping" else "approved"}
        for r in run["rows"]
    ]
    memory = resolve_run_memory(connection, run)
    prepared = prepare_policy(connection, workspace, requests, memory, sheet_id)
    result = []
    for record in requests:
        if record.get("conflict_resolution") and record["tier_used"] == "manual":
            prepared["memory"][record["source_header_id"]] = {"resolution": "reviewer_resolved"}
        governance = evaluate_record(connection, record, record, prepared, version)
        result.append({"source_header_id": record["source_header_id"], **governance})
    return result, workspace


def all_tier0_decisions(records):
    return bool(records) and all(
        row["processing_status"] == "done"
        and row["status"] == "draft"
        and row["tier_used"] == "tier_0"
        and (
            (
                row["decision_kind"] == "mapping"
                and row["standardized_col_id"]
                and row["lob_target_id"]
            )
            or (
                row["decision_kind"] == "no_mapping"
                and row["standardized_col_id"] is None
                and row["lob_target_id"] is None
            )
        )
        and not any(
            row.get(key)
            for key in (
                "error",
                "memory_conflict",
                "manual_override",
                "rule_overrides",
                "conflict_resolution",
            )
        )
        for row in records
    )


def finish_run(factory, run_id, sheet_id, records, mode):
    def complete(connection, attempt_auto):
        if attempt_auto:
            lock_catalogue(connection, "Shared")
            lock_memory(connection)
        sheet_lock(connection, sheet_id)
        run = get_run(connection, run_id, lock=True)
        if run["status"] not in {"queued", "running"}:
            return
        require_confirmed(
            connection, run["config"]["file_id"], sheet_id, run["extraction_revision"]
        )
        persist_rows(connection, run_id, records, "draft")
        append_event(
            connection,
            run_id,
            "source_sheet",
            sheet_id,
            "mapping_run_completed",
            metadata={"run_id": run_id, "mode": mode, **run_metrics({"rows": records})},
            actor_type="system",
            actor_id=None,
        )
        pipeline_sheet = attempt_auto and connection.execute(
            "SELECT 1 FROM agent_mapper.split_sheet_pipeline WHERE source_sheet_id=?",
            sheet_id,
        ).fetchone()
        if attempt_auto and not pipeline_sheet and not run["config"].get(
            "require_manual_approval"
        ) and all_tier0_decisions(records):
            publish_approval(
                connection, get_run(connection, run_id), TIER0_APPROVER, automatic=True
            )
        connection.commit()

    attempt_auto = all_tier0_decisions(records)
    try:
        with factory() as connection:
            complete(connection, attempt_auto)
    except (HTTPException, ValueError) as error:
        if not attempt_auto or (
            isinstance(error, HTTPException) and error.status_code not in {409, 422}
        ):
            raise
        # Approval validation may roll back the transaction. Keep the completed proposals
        # as a draft for manual review, without publishing any partial approval.
        logger.warning("Tier 0 automatic approval deferred for run %s", run_id)
        with factory() as connection:
            complete(connection, False)


def approve_run(connection, run_id, version, reviewer):
    try:
        run = get_run(connection, run_id)
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        sheet_lock(connection, run["source_sheet_id"])
        # An exact replay of the already-approved version returns the immutable result.
        if run["status"] == "approved" and run["edit_version"] in {version, version + 1}:
            connection.rollback()
            return public_run(run)
        run = validate_run(connection, run_id, version)
        if run["status"] == "approved":
            raise HTTPException(409, "Approved revisions are immutable. Use Edit Mapping.")
        result = publish_approval(connection, run, reviewer)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def publish_approval(connection, run, reviewer, automatic=False):
    """Validate and publish using the caller's catalogue, memory and sheet locks."""
    run_id = run["run_id"]
    approval_mode = "automatic_tier_0" if automatic else "manual"
    actor = {"actor_type": "system" if automatic else "user", "actor_id": reviewer}
    if automatic and not all_tier0_decisions(run["rows"]):
        return None
    if run_metrics(run)["unresolved"] or any(r.get("error") for r in run["rows"]):
        raise HTTPException(
            409, "Every confirmed header needs a reviewed decision before approval."
        )
    if run["catalogue_version_id"] != current_version(connection)["catalogue_version_id"]:
        if automatic:
            return None
        raise HTTPException(409, "Catalogue changed. Explicitly rerun mapping before approval.")
    if automatic:
        # Recheck exact approved memory under the same locks used to publish. The
        # manual review policy (including sample types) does not run on this path.
        workspace = get_mapping_workspace(
            connection, run["config"]["file_id"], run["source_sheet_id"], run["extraction_revision"]
        )
        evaluations = []
        memory = resolve_run_memory(connection, run)
        current = {r["source_header_id"]: r for r in memory["suggestions"]}
        for proposal in run["rows"]:
            evidence = current.get(proposal["source_header_id"], {})
            if (
                evidence.get("resolution") != "matched"
                or evidence.get("tier") != "tier_0"
                or any(
                    evidence.get(key) != proposal[key]
                    for key in (
                        "decision_kind",
                        "standardized_col_id",
                        "lob_target_id",
                    )
                )
            ):
                return None
        # Keep the exact historical evidence that was still valid at publication time.
        run = {
            **run,
            "rows": [
                {
                    **r,
                    "provenance_json": {
                        **(r.get("provenance_json") or {}),
                        **current[r["source_header_id"]]["provenance"],
                    },
                }
                for r in run["rows"]
            ],
        }
    else:
        evaluations, workspace = evaluate_run(connection, run)
        blocked = [e for e in evaluations if any(g["result"] == "block" for g in e["guardrails"])]
        soft = [
            e
            for e in evaluations
            if any(g["result"] == "review" and g["overrideable"] for g in e["guardrails"])
        ]
        if blocked or soft:
            raise HTTPException(
                409,
                "Resolve blockers and supply reasons for overrideable warnings before approval.",
            )
    old = {r["source_header_id"]: r for r in workspace["decisions"]}
    requests = [
        {
            "source_header_id": r["source_header_id"],
            "standardized_col_id": r["standardized_col_id"],
            "lob_target_id": r["lob_target_id"],
            "status": "no_mapping" if r["decision_kind"] == "no_mapping" else "approved",
            "revision_number": old.get(r["source_header_id"], {}).get("revision_number", 0),
            "rule_overrides": r.get("rule_overrides", []),
            "lob_target_override": True,
        }
        for r in run["rows"]
    ]
    if len(requests) != len(workspace["headers"]) or {
        h["source_header_id"] for h in workspace["headers"]
    } != {r["source_header_id"] for r in requests}:
        raise HTTPException(409, "Approval requires all current headers, exactly once.")
    proposals = {r["source_header_id"]: r for r in run["rows"]}
    saved = save_mapping_decisions(
        connection,
        run["config"]["file_id"],
        run["source_sheet_id"],
        requests,
        expected_revision=run["extraction_revision"],
        commit=False,
        sheet_attestation=True,
        proposal_records=proposals,
        automatic_tier0=automatic,
        approver_id=reviewer,
    )
    snapshot_decisions = saved["decisions"]
    if automatic:
        # On rerun, the earlier human decision stays intact in the database. The new
        # snapshot describes this run's exact-match provenance and approval method.
        snapshot_decisions = [
            {
                **decision,
                "tier_used": "tier_0",
                "reasoning_summary": proposals[decision["source_header_id"]]["reasoning_summary"],
                "provenance_json": {
                    **proposals[decision["source_header_id"]]["provenance_json"],
                    "approval_mode": approval_mode,
                    **{
                        key: value
                        for key, value in (decision.get("provenance_json") or {}).items()
                        if key == "output_schema"
                    },
                },
            }
            for decision in snapshot_decisions
        ]
    snapshot = {
        "headers": workspace["headers"],
        "decisions": snapshot_decisions,
        "metrics": run_metrics(run),
        "reviewer": reviewer,
        "approval_mode": approval_mode,
        "extraction_revision": run["extraction_revision"],
        "mapping_revision": run["mapping_revision"],
        "governance": evaluations,
    }
    previous = connection.execute(
        "SELECT TOP(1) run_id FROM agent_mapper.sheet_mapping_runs "
        "WHERE source_sheet_id=? AND approved_at IS NOT NULL "
        "ORDER BY mapping_revision DESC",
        run["source_sheet_id"],
    ).fetchone()
    if previous:
        append_event(
            connection,
            run_id,
            "source_sheet",
            run["source_sheet_id"],
            "mapping_approval_superseded",
            metadata={"previous_run": str(previous[0]), "new_run": run_id},
            **actor,
        )
    connection.execute(
        "UPDATE agent_mapper.sheet_mapping_runs SET status='approved',"
        "approved_snapshot_json=?,approved_by=?,approved_at=SYSUTCDATETIME(),"
        "edit_version=edit_version+1,updated_at=SYSUTCDATETIME() WHERE run_id=?",
        encode(snapshot),
        reviewer,
        run_id,
    )
    append_event(
        connection,
        run_id,
        "source_sheet",
        run["source_sheet_id"],
        "mapping_sheet_approved",
        metadata={
            "run_id": run_id,
            "snapshot_hash": digest(json.loads(encode(snapshot))),
            "header_count": len(requests),
            "approval_mode": approval_mode,
        },
        **actor,
    )
    return public_run(get_run(connection, run_id, include_activity=True))

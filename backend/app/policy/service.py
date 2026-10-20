from collections import Counter

from fastapi import HTTPException

from app.db.catalogue import list_canonicals, list_lobs
from app.db.lob_defaults import defaults_for_catalogue
from app.policy.calibration import calibrate_confidence, source_identity
from app.policy.rules import apply_overrides, decide_policy_outcome, evaluate_guardrails
from app.policy.store import active_policy, lock_policy


def prepare_policy(connection, workspace, requests, memory, sheet_id):
    lock_policy(connection)
    policy = active_policy(connection)
    proposed = {item["source_header_id"]: item for item in workspace["decisions"]}
    proposed.update({str(item["source_header_id"]).lower(): item for item in requests})
    counts = Counter(
        item["standardized_col_id"]
        for item in proposed.values()
        if item.get("standardized_col_id") and item["status"] != "rejected"
    )
    return {
        "policy": policy,
        "counts": counts,
        "target_counts": Counter(
            item.get("lob_target_id")
            for item in proposed.values()
            if item.get("lob_target_id") and item["status"] != "rejected"
        ),
        "canonicals": {item["canonical_id"]: item for item in list_canonicals(connection)},
        "defaults": defaults_for_catalogue(connection),
        "headers": {item["source_header_id"]: item for item in workspace["headers"]},
        "memory": {item["source_header_id"]: item for item in memory["suggestions"]},
        "context": memory["context"],
        "targets": {item["lob_target_id"]: item for item in list_lobs(connection)},
        "extraction_revision": connection.execute(
            "SELECT current_extraction_revision FROM agent_mapper.source_sheets "
            "WHERE source_sheet_id=?",
            sheet_id,
        ).fetchone()[0],
    }


def evaluate_record(connection, record, request, prepared, version, old=None, semantic_valid=True):
    header = prepared["headers"].get(record["source_header_id"], {})
    policy = prepared["policy"]
    provenance = record.get("provenance_json") or {}
    index_id = provenance.get("semantic_index_version_id")
    if index_id and provenance.get("recommendation_evidence") != "historical":
        index = connection.execute(
            "SELECT status,catalogue_version_id FROM agent_mapper.semantic_index_versions "
            "WHERE semantic_index_version_id=?",
            index_id,
        ).fetchone()
        semantic_valid = bool(
            index
            and index[0] == "ready"
            and str(index[1]).lower() == version["catalogue_version_id"]
        )
    if (
        request.get("policy_version_id")
        and str(request["policy_version_id"]) != policy["policy_version_id"]
    ):
        raise HTTPException(
            409, "Mapping policy changed. Evaluate the current policy before saving."
        )
    canonical = prepared["canonicals"].get(record["standardized_col_id"], {})
    vector = canonical.get("field_type") == "vector"
    target = prepared["targets"].get(record["lob_target_id"], {})
    checks = evaluate_guardrails(
        record,
        {
            "source_current": header.get("active", False)
            and header.get("extraction_revision") == prepared["extraction_revision"],
            "source_type": header.get("inferred_data_type", "unknown"),
            "raw_header": header.get("raw_header", ""),
            "canonical": prepared["canonicals"].get(record["standardized_col_id"]),
            "catalogue_current": bool(version["catalogue_version_id"]),
            "semantic_valid": semantic_valid,
            "memory_conflict": prepared["memory"]
            .get(record["source_header_id"], {})
            .get("resolution")
            == "conflict",
            "lob_default": prepared["defaults"].get(record["standardized_col_id"], {}),
            "duplicate": not vector and prepared["counts"][record["standardized_col_id"]] > 1,
            "vector_target_valid": not vector
            or bool(
                target.get("vector_canonical_id") == record["standardized_col_id"]
                and target.get("vector_occurrence")
                and target.get("active")
            ),
            "vector_target_duplicate": vector
            and prepared["target_counts"][record["lob_target_id"]] > 1,
            "context": prepared["context"],
            "output_schema_valid": not prepared["context"].get("output_schema_id")
            or (
                not record["standardized_col_id"]
                or prepared["targets"].get(record["lob_target_id"], {}).get("output_schema_id")
                == prepared["context"]["output_schema_id"]
            ),
        },
        policy["config"],
    )
    checks = apply_overrides(checks, request.get("rule_overrides", []), policy["config"])
    checks = [
        {
            **item,
            "overrideable": item["result"] == "review"
            and item["rule_id"] in policy["config"]["overrideable_rules"],
        }
        for item in checks
    ]
    confidence = calibrate_confidence(record, policy["config"]["calibration"])
    outcome = decide_policy_outcome(
        checks, confidence, policy["config"]["eligible_confidence_threshold"]
    )
    source, raw = source_identity(record)
    return {
        "policy_version_id": policy["policy_version_id"],
        "policy_outcome": outcome,
        "calibrated_confidence": confidence,
        "raw_confidence": raw,
        "decision_source_version": source,
        "confidence_reason": "Validated source/version calibration."
        if confidence is not None
        else "No trustworthy source/model calibration; individual review required.",
        "guardrails": checks,
        "catalogue_version_id": version["catalogue_version_id"],
        "source_extraction_revision": header.get("extraction_revision"),
        "mapping_revision_number": (old["revision_number"] if old else 0) + 1,
    }


def validate_approval(record, governance, bulk):
    if record["status"] not in {"approved", "no_mapping"}:
        return
    if governance["policy_outcome"] == "blocked":
        reasons = "; ".join(
            item["reason_summary"] for item in governance["guardrails"] if item["result"] == "block"
        )
        raise HTTPException(409, "Approval blocked: " + reasons)
    if bulk and governance["policy_outcome"] != "eligible":
        raise HTTPException(
            409, "Bulk approval requires eligible rows. Review needs-review rows individually."
        )

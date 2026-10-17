import json
import time
from collections import Counter

import numpy as np

from app.policy.calibration import calibrate_confidence, fit_calibration, source_identity
from app.policy.rules import decide_policy_outcome
from app.reasoning.provenance import digest


def reviewed_cases(connection):
    """Frozen pre-review proposals paired with current human labels, without AI calls.

    Direct final-only manual decisions have no independent proposal and are excluded.
    No header text or sample values leave this function.
    """
    rows = connection.execute("""SELECT d.mapping_decision_id,d.source_header_id,
        d.standardized_col_id,d.status,d.tier_used,h.source_sheet_id,d.provenance_json,
        d.revision_number FROM agent_mapper.mapping_decisions d
        JOIN agent_mapper.source_headers h ON h.source_header_id=d.source_header_id
        WHERE d.status IN ('approved','no_mapping') ORDER BY d.mapping_decision_id""").fetchall()
    cases = []
    excluded = 0
    for row in rows:
        provenance = json.loads(row[6]) if row[6] else {}
        recommendation = provenance.get("original_recommendation")
        proposal = None
        if recommendation and recommendation.get("decision") in {"map", "no_valid_mapping"}:
            proposal = {
                "standardized_col_id": recommendation["canonical_id"],
                "tier_used": "jev" if recommendation["recommendation_source"] == "jev" else "slm",
                "provenance_json": {**provenance, "recommendation_evidence": "current"},
            }
        else:
            # Existing append-only snapshots prove which proposal preceded human review.
            events = connection.execute(
                "SELECT after_state_json FROM agent_mapper.audit_events "
                "WHERE entity_type='mapping_decision' AND entity_id=? "
                "ORDER BY created_at,audit_event_id",
                str(row[0]),
            ).fetchall()
            for event in events:
                snapshot = json.loads(event[0]) if event[0] else {}
                if snapshot.get("status") == "draft":
                    proposal = snapshot
                    break
        if proposal is None:
            excluded += 1
            continue
        guards = (proposal.get("provenance_json") or {}).get("governance", {}).get("guardrails", [])
        if recommendation:
            # Never use a corrected final mapping's rules as evidence for the AI proposal.
            guards = []
            events = connection.execute(
                "SELECT after_state_json FROM agent_mapper.audit_events "
                "WHERE entity_type='mapping_decision' AND entity_id=? "
                "ORDER BY created_at,audit_event_id",
                str(row[0]),
            ).fetchall()
            for event in events:
                snapshot = json.loads(event[0]) if event[0] else {}
                if (
                    snapshot.get("status") == "draft"
                    and snapshot.get("standardized_col_id") == proposal["standardized_col_id"]
                    and snapshot.get("tier_used") == proposal["tier_used"]
                ):
                    guards = (
                        (snapshot.get("provenance_json") or {})
                        .get("governance", {})
                        .get("guardrails", [])
                    )
                    break
        severity = (
            "block"
            if any(item["result"] == "block" for item in guards)
            else "review"
            if any(item["result"] == "review" for item in guards)
            else "pass"
            if guards
            else "review"
        )
        categories = {
            "datatype_compatibility": "datatype conflict",
            "negative_keywords": "negative-keyword conflict",
            "lob_target_allowed": "LOB-target invalid",
            "lob_default": "LOB-target invalid",
            "duplicate_canonical": "duplicate canonical",
            "memory_conflict": "memory conflict",
            "semantic_provenance": "stale provenance",
            "source_freshness": "stale provenance",
        }
        correct = proposal["standardized_col_id"] == row[2]
        errors = [
            categories[item["rule_id"]]
            for item in guards
            if item["result"] != "pass" and item["rule_id"] in categories
        ]
        if not correct:
            source = proposal.get("tier_used", "manual")
            candidates = (proposal.get("provenance_json") or {}).get("semantic_candidate_ids")
            errors.append(
                "incorrect no-mapping"
                if proposal["standardized_col_id"] is None
                else "human correction"
                if source == "manual"
                else "memory proposal mismatch"
                if source.startswith("tier_")
                else "unclassified AI choice/retrieval error"
                if candidates is None
                else "retrieval miss"
                if row[2] not in candidates
                else "wrong Phase 8 candidate choice"
            )
        fingerprint = connection.execute(
            "SELECT exact_structure_hash FROM agent_mapper.structure_fingerprints "
            "WHERE source_sheet_id=? AND extraction_revision=(SELECT extraction_revision "
            "FROM agent_mapper.source_headers WHERE source_header_id=?)",
            str(row[5]),
            str(row[1]),
        ).fetchone()
        cases.append(
            {
                "id": str(row[0]).lower(),
                "revision": row[7],
                "group": fingerprint[0] if fingerprint else str(row[5]).lower(),
                "proposal": {
                    "standardized_col_id": proposal["standardized_col_id"],
                    "tier_used": proposal.get("tier_used", "manual"),
                    "provenance_json": {
                        key: (proposal.get("provenance_json") or {}).get(key)
                        for key in (
                            "jev_model",
                            "jev_probability",
                            "slm_model",
                            "slm_model_revision",
                            "prompt_version",
                            "model_confidence_raw",
                        )
                    },
                },
                "correct": correct,
                "guardrail_result": severity,
                "errors": errors,
                "has_guardrail_snapshot": bool(guards),
            }
        )
    return cases, excluded


def split_cases(cases):
    partitions = ([], [], [])
    for row in cases:
        partitions[int(digest(row["group"])[:8], 16) % 3].append(row)
    return partitions


def policy_metrics(cases, config):
    durations, outcomes, scores, errors = [], Counter(), [], Counter()
    eligible_correct = eligible_total = positive_total = false_positive = 0
    for row in cases:
        started = time.perf_counter()
        score = calibrate_confidence(row["proposal"], config["calibration"])
        severity = (
            row.get("guardrail_result", "review")
            if row.get("has_guardrail_snapshot", True)
            else "review"
        )
        outcome = decide_policy_outcome(
            [{"result": severity}], score, config["eligible_confidence_threshold"]
        )
        durations.append((time.perf_counter() - started) * 1000)
        outcomes[outcome] += 1
        if outcome == "eligible":
            eligible_total += 1
            eligible_correct += bool(row["correct"])
        if row["proposal"]["standardized_col_id"] is not None:
            positive_total += 1
            false_positive += not row["correct"]
        if score is not None:
            scores.append((score, float(row["correct"])))
        else:
            errors["confidence/calibration failure"] += 1
        errors.update(row.get("errors", []))
    count = len(cases)
    reliability = []
    for index in range(10):
        values = [(score, correct) for score, correct in scores if min(9, int(score * 10)) == index]
        if values:
            reliability.append(
                {
                    "bin": index,
                    "count": len(values),
                    "mean_confidence": sum(score for score, _ in values) / len(values),
                    "accuracy": sum(correct for _, correct in values) / len(values),
                }
            )
    categories = (
        "retrieval miss",
        "wrong Phase 8 candidate choice",
        "datatype conflict",
        "negative-keyword conflict",
        "LOB-target invalid",
        "duplicate canonical",
        "memory conflict",
        "stale provenance",
        "confidence/calibration failure",
        "incorrect no-mapping",
        "human correction",
        "memory proposal mismatch",
        "unclassified AI choice/retrieval error",
    )
    return {
        "count": count,
        "overall_mapping_accuracy": sum(row["correct"] for row in cases) / count if count else None,
        "false_mapping_rate": false_positive / positive_total if positive_total else None,
        **{
            key + "_rate" if key != "eligible" else "eligible_coverage": outcomes[key] / count
            if count
            else None
            for key in ("eligible", "needs_review", "blocked")
        },
        "approval_precision_eligible": eligible_correct / eligible_total
        if eligible_total
        else None,
        "brier_score": sum((score - correct) ** 2 for score, correct in scores) / len(scores)
        if scores
        else None,
        "expected_calibration_error": sum(
            item["count"] * abs(item["mean_confidence"] - item["accuracy"]) for item in reliability
        )
        / len(scores)
        if scores
        else None,
        "reliability": reliability,
        "error_categories": {key: errors[key] for key in categories},
        "mean_policy_latency_ms": float(np.mean(durations)) if durations else None,
        "p95_policy_latency_ms": float(np.percentile(durations, 95)) if durations else None,
    }


def evaluate_policy(cases, config):
    training, validation, held_out = split_cases(cases)
    fit = fit_calibration(training, validation, config["maximum_false_mapping_rate"])
    candidate = {
        **config,
        "calibration": fit["calibration"],
        "eligible_confidence_threshold": fit["threshold"],
        "calibration_status": fit["status"],
    }
    sources = sorted({source_identity(row["proposal"])[0] for row in held_out})
    return {
        "dataset_hash": digest(cases),
        "sample_count": len(cases),
        "training_count": len(training),
        "validation_count": len(validation),
        "held_out_count": len(held_out),
        "maximum_false_mapping_rate": config["maximum_false_mapping_rate"],
        "calibration_status": fit["status"],
        "selected_threshold": fit["threshold"],
        "threshold_justification": (
            "Lowest threshold meeting the 95% Wilson upper bound on validation error; "
            "minimum 100 training and validation cases per source/version; 20 per training bin."
        ),
        "threshold_tradeoffs": fit["tradeoffs"],
        "metrics": policy_metrics(held_out, candidate),
        "by_decision_source": {
            source: policy_metrics(
                [row for row in held_out if source_identity(row["proposal"])[0] == source],
                candidate,
            )
            for source in sources
        },
        "candidate_config": candidate,
        "limitations": [
            "Historical rule replay; no fresh extraction/retrieval inference.",
            "Final-only labels excluded; synthetic cases do not establish production quality.",
            "Missing historical rule evidence requires review; no new model/API calls.",
        ],
    }

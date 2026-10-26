"""Labelled evaluation; replay routing policies over the same paid JEV responses."""

import json
import time

import numpy as np

from app.db.catalogue import lock_catalogue, rows
from app.reasoning.decision import decide_header
from app.reasoning.routing import escalation_reason
from app.semantic.embeddings import embed_texts
from app.semantic.evaluation import evaluation_scopes
from app.semantic.hybrid import hybrid_top_k
from app.semantic.index import load_index
from app.semantic.query_context import build_query_context


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def correct(decision, canonical, truth):
    return (decision == "map" and canonical == truth) or (
        decision == "no_valid_mapping" and truth is None
    )


def outcome(record, settings):
    result = record["result"]
    escalated = bool(escalation_reason(result["jev"], settings))
    provider = result.get("qwen") or {"decision": "needs_review", "canonical_id": None}
    selected = provider if escalated else result["jev"]
    return {
        "decision": selected["decision"],
        "canonical_id": selected.get("canonical_id"),
        "escalated": escalated,
        "latency_ms": record["retrieval_ms"]
        + result["jev_latency_ms"]
        + ((result.get("qwen_latency_ms") or 0) if escalated else 0),
    }


def provider_metrics(values):
    mapped = [item for item in values if item["decision"] == "map"]
    negatives = [item for item in values if item["decision"] == "no_valid_mapping"]
    truth_negative = [item for item in values if item["truth"] is None]
    latencies = [item["latency_ms"] for item in values]
    return {
        "count": len(values),
        "accuracy": ratio(
            sum(correct(item["decision"], item["canonical_id"], item["truth"]) for item in values),
            len(values),
        ),
        "no_valid_mapping_precision": ratio(
            sum(item["truth"] is None for item in negatives), len(negatives)
        ),
        "no_valid_mapping_recall": ratio(
            sum(item["decision"] == "no_valid_mapping" for item in truth_negative),
            len(truth_negative),
        ),
        "needs_review_rate": ratio(
            sum(item["decision"] == "needs_review" for item in values), len(values)
        ),
        "false_mapping_rate": ratio(
            sum(item["canonical_id"] != item["truth"] for item in mapped), len(mapped)
        ),
        "mean_latency_ms": float(np.mean(latencies)) if latencies else None,
        "p95_latency_ms": float(np.percentile(latencies, 95)) if latencies else None,
    }


def decision_metrics(records, settings):
    overall, jev_values, qwen_values, conditional, clear = [], [], [], [], []
    for record in records:
        truth, result = record["truth"], record["result"]
        chosen = outcome(record, settings)
        overall.append({**chosen, "truth": truth})
        jev = result["jev"]
        if jev["status"] == "ok":
            value = {**jev, "truth": truth, "latency_ms": result["jev_latency_ms"]}
            jev_values.append(value)
            if not chosen["escalated"]:
                clear.append(value)
        if chosen["escalated"]:
            qwen = result.get("qwen") or {"decision": "needs_review", "canonical_id": None}
            value = {**qwen, "truth": truth, "latency_ms": result.get("qwen_latency_ms") or 0}
            qwen_values.append(value)
            if truth in record["candidate_ids"]:
                conditional.append(value)
    escalated = sum(item["escalated"] for item in overall)
    review = sum(item["decision"] == "needs_review" for item in overall)
    return {
        "label_count": len(records),
        "jev": {
            **provider_metrics(jev_values),
            "escalation_rate": ratio(escalated, len(records)),
            "high_certainty_false_choice_rate": ratio(
                sum(
                    not correct(item["decision"], item["canonical_id"], item["truth"])
                    for item in clear
                ),
                len(clear),
            ),
        },
        "qwen": {
            **provider_metrics(qwen_values),
            "conditional_accuracy_truth_in_top_k": provider_metrics(conditional)["accuracy"],
        },
        "overall": {
            **provider_metrics(overall),
            "jev_only_rate": ratio(len(records) - escalated, len(records)),
            "qwen_escalation_rate": ratio(escalated, len(records)),
            "manual_review_rate": ratio(review, len(records)),
            "abstention_or_review_rate": ratio(
                sum(item["decision"] != "map" for item in overall), len(records)
            ),
        },
    }


def evaluate_phase8(
    connection_factory, semantic_settings, settings, limit=5, embed=None, jev=None, qwen=None
):
    invoke = embed or embed_texts
    thresholds = sorted({0.7, 0.8, 0.9, settings["threshold"]})
    margins = sorted({0.05, 0.1, 0.2, settings["margin"]})
    strict = {**settings, "threshold": max(thresholds), "margin": max(margins)}
    with connection_factory() as connection:
        lock_catalogue(connection, "Shared")
        index, vectors, columns = load_index(connection, semantic_settings)
        if not index:
            raise ValueError("Build a current ready semantic index before evaluation.")
        ids = rows(
            connection,
            "SELECT TOP (?) mapping_decision_id FROM agent_mapper.mapping_decisions "
            "WHERE status IN ('approved','no_mapping') "
            "ORDER BY updated_at DESC,mapping_decision_id",
            limit,
        )
        labels = [
            item
            for key in ids
            for item in rows(
                connection,
                """SELECT d.standardized_col_id,
            h.raw_header,h.normalized_header,h.inferred_data_type,h.neighbor_headers_json,
            f.lob,f.state,f.roster_id,f.provider_name,f.output_schema_id
            FROM agent_mapper.mapping_decisions d
            JOIN agent_mapper.source_headers h ON h.source_header_id=d.source_header_id
            JOIN agent_mapper.source_sheets s ON s.source_sheet_id=h.source_sheet_id
            JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
            WHERE d.mapping_decision_id=? OPTION (LOOP JOIN)""",
                key["mapping_decision_id"],
            )
        ]
        scopes = evaluation_scopes(connection, columns, labels)
    records = []
    for label in labels:
        scoped = scopes[label.get("output_schema_id")]
        metadata = {item["canonical_id"]: item for item in scoped}
        if (
            label["standardized_col_id"] is not None
            and label["standardized_col_id"] not in metadata
        ):
            continue
        start = time.perf_counter()
        header = {**label, "neighbor_headers": json.loads(label["neighbor_headers_json"])}
        query = invoke([build_query_context(header, label)], semantic_settings)[0]
        ranked = hybrid_top_k(query, header, scoped, vectors, semantic_settings["top_k"])
        candidates = [{**metadata[item["canonical_id"]], **item} for item in ranked]
        retrieval_ms = (time.perf_counter() - start) * 1000
        # One paid JEV response. Strictest policy obtains local Qwen only where needed
        # to replay every looser policy without inventing counterfactual results.
        result = decide_header(header, label, candidates, strict, jev, qwen)
        records.append(
            {
                "truth": label["standardized_col_id"],
                "result": result,
                "candidate_ids": [item["canonical_id"] for item in candidates],
                "retrieval_ms": retrieval_ms,
            }
        )
    policy_results = [
        {
            "threshold": threshold,
            "margin": margin,
            **decision_metrics(records, {**settings, "threshold": threshold, "margin": margin}),
        }
        for threshold in thresholds
        for margin in margins
    ]
    return {
        "semantic_index_version_id": index["semantic_index_version_id"],
        "primary_safety_metric": "false_mapping_rate",
        "jev_enabled": settings["jev_enabled"],
        "jev_configured_model": settings["jev_model"],
        "jev_resolved_models": sorted(
            {
                record["result"]["jev"]["model"]
                for record in records
                if record["result"]["jev"].get("model")
            }
        ),
        "qwen_model": settings["model"],
        "prompt_version": settings["prompt_version"],
        "jev_input_tokens": sum(
            record["result"]["jev"].get("input_tokens") or 0 for record in records
        ),
        "false_mapping_denominator": "Positive map recommendations; null when none.",
        "manual_review_definition": "No conclusive AI recommendation; "
        "every recommendation still requires human review.",
        "threshold": settings["threshold"],
        "margin": settings["margin"],
        "requested_limit": limit,
        "label_scope": "Newest current approved/no_mapping decisions; "
        "inactive positive targets excluded.",
        "latency_method": "Measured retrieval/JEV/Qwen stage latencies replayed per policy; "
        "includes cold starts.",
        "jev_calls_maximum": len(records) if settings["jev_enabled"] and settings["jev_key"] else 0,
        **decision_metrics(records, settings),
        "routing_policy_comparison": policy_results,
    }

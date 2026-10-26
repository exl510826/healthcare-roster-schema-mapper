"""Hybrid retrieval evaluation bypasses memory; approved labels are targets only."""

import time

import numpy as np

from app.semantic import embeddings
from app.semantic.hybrid import hybrid_top_k
from app.semantic.index import load_index
from app.semantic.query_context import build_query_context


def retrieval_metrics(results, latencies):
    count = len(results)
    return {
        "label_count": count,
        **{
            f"recall_at_{k}": sum(expected in ranked[:k] for expected, ranked in results) / count
            if count
            else None
            for k in (1, 3, 5)
        },
        "mrr": sum(
            1 / (ranked.index(expected) + 1) if expected in ranked else 0
            for expected, ranked in results
        )
        / count
        if count
        else None,
        "mean_latency_ms": float(np.mean(latencies)) if latencies else None,
        "p95_latency_ms": float(np.percentile(latencies, 95)) if latencies else None,
    }


def evaluation_scopes(connection, columns, labels):
    """Keep each labelled file in its selected output schema, as in live retrieval."""
    from app.db.queries import fetch_active_lob_targets
    from app.output_schema.catalogue import scope_catalogue

    if not any("output_schema_id" in label for label in labels):
        return {None: columns}
    targets = fetch_active_lob_targets(connection)
    return {
        schema: scope_catalogue(connection, schema, columns, targets)[0]
        for schema in {label.get("output_schema_id") for label in labels}
    }


def evaluate_retrieval(connection_factory, settings, embed=None, limit=None):
    from app.db.catalogue import lock_catalogue, rows

    invoke = embed or embeddings.embed_texts
    with connection_factory() as connection:
        lock_catalogue(connection, "Shared")
        index, vectors, columns = load_index(connection, settings)
        if index is None:
            raise ValueError("Build a current ready semantic index before evaluation.")
        keys = rows(
            connection,
            ("SELECT TOP (?) mapping_decision_id" if limit else "SELECT mapping_decision_id")
            + " FROM agent_mapper.mapping_decisions WHERE status='approved' "
            "ORDER BY updated_at DESC,mapping_decision_id",
            *([limit] if limit else []),
        )
        labels = [
            record
            for key in keys
            for record in rows(
                connection,
                """SELECT d.standardized_col_id,h.raw_header,h.normalized_header,
            h.inferred_data_type,h.neighbor_headers_json,f.lob,f.state,f.provider_name,f.roster_id,
            f.output_schema_id
            FROM agent_mapper.mapping_decisions d
            JOIN agent_mapper.source_headers h ON h.source_header_id=d.source_header_id
            JOIN agent_mapper.source_sheets s ON s.source_sheet_id=h.source_sheet_id
            JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
            WHERE d.mapping_decision_id=? AND d.status='approved' OPTION (LOOP JOIN)""",
                key["mapping_decision_id"],
            )
        ]
        scopes = evaluation_scopes(connection, columns, labels)
    import json

    results, latencies = [], []
    for label in labels:
        scoped = scopes[label.get("output_schema_id")]
        active = {column["canonical_id"] for column in scoped}
        if label["standardized_col_id"] not in active:
            continue
        header = {**label, "neighbor_headers": json.loads(label["neighbor_headers_json"])}
        start = time.perf_counter()
        query = invoke([build_query_context(header, label)], settings)[0]
        ranked = [
            item["canonical_id"]
            for item in hybrid_top_k(query, header, scoped, vectors, max(1, len(vectors)))
        ]
        latencies.append((time.perf_counter() - start) * 1000)
        results.append((label["standardized_col_id"], ranked))
    return {
        "semantic_index_version_id": index["semantic_index_version_id"],
        "catalogue_version_id": index["catalogue_version_id"],
        "primary_metric": "recall_at_5",
        "requested_limit": limit,
        "label_scope": "Current approved positive decisions, newest first; "
        "inactive canonical labels excluded.",
        **retrieval_metrics(results, latencies),
    }

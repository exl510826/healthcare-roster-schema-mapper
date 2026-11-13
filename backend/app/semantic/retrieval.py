from app.db.memory import resolve_sheet
from app.db.source_headers import get_source_headers
from app.memory.config import load_overlap_threshold
from app.semantic import embeddings
from app.semantic.hybrid import bm25_index, hybrid_top_k
from app.semantic.index import current_index, load_index
from app.semantic.query_context import build_query_context


def prepare_retrieval(connection, file_id, sheet_id, settings):
    memory = resolve_sheet(connection, file_id, sheet_id, load_overlap_threshold())
    headers = get_source_headers(connection, sheet_id)
    try:
        index, vectors, columns = load_index(connection, settings)
    except ValueError:
        index, vectors, columns = None, [], []
    if columns and "output_schema_id" in memory["context"]:
        from app.db.queries import fetch_active_lob_targets
        from app.output_schema.catalogue import scope_catalogue

        columns, _ = scope_catalogue(
            connection,
            memory["context"].get("output_schema_id"),
            columns,
            fetch_active_lob_targets(connection),
        )
        identifiers = {item["canonical_id"] for item in columns}
        vectors = [item for item in vectors if item["canonical_id"] in identifiers]
    # Only a complete chain ending in Tier 3 no_match qualifies. Conservative
    # duplicate/blank skips from Phase 6 are not true unresolved semantic requests.
    eligible = {
        row["source_header_id"]
        for row in memory["suggestions"]
        if row["resolution"] == "no_match"
        and row["trace"][-1] == {"tier": "tier_3", "resolution": "no_match"}
    }
    return {
        "memory": memory,
        "headers": headers,
        "eligible": eligible,
        "index": index,
        "vectors": vectors,
        "columns": columns,
    }


def retrieve_prepared(prepared, settings, embed=None):
    embed = embed or embeddings.embed_texts
    result = []
    source = [
        header
        for header in prepared["headers"]
        if header["source_header_id"] in prepared["eligible"]
    ]
    retrieved = {}
    if source and prepared["index"]:
        try:
            lexical = bm25_index(prepared["columns"])
            values = embed(
                [build_query_context(header, prepared["memory"]["context"]) for header in source],
                settings,
            )
            if len(values) != len(source):
                raise ValueError("Invalid query embedding count.")
            for header, query in zip(source, values, strict=True):
                retrieved[header["source_header_id"]] = hybrid_top_k(
                    query, header, prepared["columns"], prepared["vectors"],
                    settings["top_k"], lexical,
                )
        except Exception:
            retrieved = {}
    metadata = {item["canonical_id"]: item for item in prepared["columns"]}
    for row in prepared["memory"]["suggestions"]:
        identifier = row["source_header_id"]
        status = (
            "memory_resolved"
            if row["resolution"] == "matched"
            else "memory_conflict"
            if row["resolution"] == "conflict"
            else "semantic_retrieved"
            if identifier in retrieved
            else "semantic_unavailable"
        )
        candidates = [
            {
                **{
                    key: metadata[candidate["canonical_id"]][key]
                    for key in (
                        "canonical_id",
                        "canonical_name",
                        "description",
                        "business_definition",
                        "domain",
                        "data_type",
                        "aliases",
                        "abbreviations",
                        "negative_keywords",
                        "valid_lob_target_ids",
                    )
                },
                **candidate,
            }
            for candidate in retrieved.get(identifier, [])
        ]
        result.append(
            {
                "source_header_id": identifier,
                "retrieval_status": status,
                "semantic_index_version_id": prepared["index"]["semantic_index_version_id"]
                if candidates
                else None,
                "candidates": candidates,
                "message": embeddings.UNAVAILABLE
                if status == "semantic_unavailable" and identifier in prepared["eligible"]
                else "Duplicate/blank header requires manual review."
                if status == "semantic_unavailable"
                else None,
            }
        )
    return {"rows": result}


def retrieve_sheet(connection_factory, file_id, sheet_id, settings, embed=None, header_ids=None):
    with connection_factory() as connection:
        prepared = prepare_retrieval(connection, file_id, sheet_id, settings)
        connection.commit()
    if header_ids is not None:
        prepared["eligible"] &= set(header_ids)
    result = retrieve_prepared(prepared, settings, embed)
    # Recheck index/extraction after inference, without holding business locks during it.
    with connection_factory() as connection:
        _, latest = current_index(connection, settings)
        current_headers = {
            header["source_header_id"] for header in get_source_headers(connection, sheet_id)
        }
        valid = (
            latest
            and latest["status"] == "ready"
            and prepared["index"]
            and latest["semantic_index_version_id"]
            == prepared["index"]["semantic_index_version_id"]
            and current_headers == {header["source_header_id"] for header in prepared["headers"]}
        )
    if not valid:
        for row in result["rows"]:
            if row["retrieval_status"] == "semantic_retrieved":
                row.update(
                    retrieval_status="semantic_unavailable",
                    semantic_index_version_id=None,
                    candidates=[],
                    message="Catalogue, index or extraction changed. "
                    "Retrieve candidates again after rebuilding the index.",
                )
    return result

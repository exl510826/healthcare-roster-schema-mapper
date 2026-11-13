from fastapi import HTTPException

from app.db.catalogue import lock_catalogue
from app.db.lob_defaults import defaults_for_catalogue
from app.db.memory import lock_memory
from app.reasoning.decision import decide_header
from app.reasoning.provenance import build_ai_provenance, digest, sign_evidence
from app.reasoning.sample_context import sample_context
from app.reasoning.staging import stage_discovery
from app.semantic.hybrid import retrieval_evidence
from app.semantic.retrieval import prepare_retrieval, retrieve_sheet


def input_identity(header, context, row):
    return digest(
        {
            "header": {
                key: header.get(key)
                for key in (
                    "source_header_id",
                    "raw_header",
                    "normalized_header",
                    "inferred_data_type",
                    "neighbor_headers",
                )
            },
            "sample_context": sample_context(header),
            "context": {
                key: context.get(key) for key in ("lob", "state", "provider_name", "roster_id")
            },
            "index": row["semantic_index_version_id"],
            "candidates": [
                {key: value for key, value in candidate.items() if key != "similarity_score"}
                for candidate in row["candidates"]
            ],
        }
    )


def reason_header(
    connection_factory,
    file_id,
    sheet_id,
    header_id,
    semantic_settings,
    settings,
    secret,
    embed=None,
    jev=None,
    qwen=None,
):
    retrieved = retrieve_sheet(
        connection_factory, file_id, sheet_id, semantic_settings, embed, [header_id]
    )
    row = next((item for item in retrieved["rows"] if item["source_header_id"] == header_id), None)
    if row is None:
        raise HTTPException(404, "Source header is not part of the active extraction.")
    if row["retrieval_status"] != "semantic_retrieved" or not row["candidates"]:
        return {
            **row,
            "recommendation_source": "needs_review",
            "decision": "needs_review",
            "canonical_id": None,
            "reasoning_summary": "Memory or semantic state prevents AI reasoning.",
        }
    with connection_factory() as connection:
        prepared = prepare_retrieval(connection, file_id, sheet_id, semantic_settings)
        header = next(item for item in prepared["headers"] if item["source_header_id"] == header_id)
        context = prepared["memory"]["context"]
        if (
            header_id not in prepared["eligible"]
            or not prepared["index"]
            or (prepared["index"]["semantic_index_version_id"] != row["semantic_index_version_id"])
        ):
            raise HTTPException(409, "AI evidence changed before inference. Retrieve again.")
    result = decide_header(header, context, row["candidates"], settings, jev, qwen)
    provenance = build_ai_provenance(result, settings, row["semantic_index_version_id"])
    provenance["semantic_candidate_ids"] = [item["canonical_id"] for item in row["candidates"]]
    provenance["retrieval_evidence"] = [
        {"canonical_id": item["canonical_id"], "rank": item["rank"], **retrieval_evidence(item)}
        for item in row["candidates"]
    ]
    provenance["similarity_score"] = next(
        (
            item["similarity_score"]
            for item in row["candidates"]
            if item["canonical_id"] == result["canonical_id"]
        ),
        None,
    )
    identity = input_identity(header, context, row)
    with connection_factory() as connection:
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        current = prepare_retrieval(connection, file_id, sheet_id, semantic_settings)
        if (
            header_id not in current["eligible"]
            or not current["index"]
            or current["index"]["semantic_index_version_id"] != row["semantic_index_version_id"]
        ):
            raise HTTPException(
                409, "AI evidence changed during inference. Retrieve candidates again."
            )
        defaults = defaults_for_catalogue(connection)
        info = defaults.get(result["canonical_id"], {})
        lob = info.get("default_lob_target_id")
        staging_id = stage_discovery(connection, header, context, result, provenance, lob, identity)
        connection.commit()
    evidence = {
        "file_id": file_id,
        "sheet_id": sheet_id,
        "source_header_id": header_id,
        "input_hash": identity,
        "result": result,
        "provenance": provenance,
        "staging_id": staging_id,
    }
    # Only validated summaries and allowlisted fields are carried; never raw thinking.
    return {
        **row,
        **result,
        "semantic_index_version_id": row["semantic_index_version_id"],
        "default_lob_target_id": lob,
        "lob_default_warning": info.get("lob_default_warning"),
        "tier3_staging_id": staging_id,
        "recommendation_token": sign_evidence(evidence, secret),
    }

import json
from uuid import uuid4

from app.db.audit import append_event
from app.db.catalogue import current_version, rows
from app.reasoning.provenance import digest


def discovery_scope(context):
    lob = context.get("lob")
    state = context.get("state") if lob else None
    return {
        "lob": lob,
        "state": state,
        "provider_name": context.get("provider_name") if state else None,
        "output_schema_id": context.get("output_schema_id"),
    }


def discovery_input_hash(retrieval_hash, provenance):
    return digest(
        {
            "retrieval": retrieval_hash,
            **{
                key: provenance.get(key)
                for key in (
                    "jev_model",
                    "jev_choice",
                    "jev_probability",
                    "jev_runner_up_probability",
                    "slm_model",
                    "prompt_version",
                    "model_decision",
                )
            },
        }
    )


def stage_discovery(connection, header, context, result, provenance, lob_target, input_hash):
    if result["decision"] not in {"map", "no_valid_mapping"}:
        return None
    if result["decision"] == "map" and not lob_target:
        return None
    input_hash = discovery_input_hash(input_hash, provenance)
    scope = discovery_scope(context)
    identity = {
        "normalized_header": header["normalized_header"].casefold(),
        "scope": {key: value.casefold() if value else None for key, value in scope.items()},
        "decision_kind": "mapping" if result["decision"] == "map" else "no_mapping",
        "canonical_id": result["canonical_id"],
        "lob_target_id": lob_target,
    }
    key = digest(identity)
    previous = rows(
        connection,
        "SELECT tier3_staging_id,occurrence_count FROM "
        "agent_mapper.tier3_mapping_staging WITH (UPDLOCK,HOLDLOCK) "
        "WHERE discovery_key=? AND review_status='pending'",
        key,
    )
    if previous:
        identifier = str(previous[0]["tier3_staging_id"]).lower()
        connection.execute(
            "UPDATE agent_mapper.tier3_mapping_staging SET "
            "occurrence_count=occurrence_count+1,last_seen_at=SYSUTCDATETIME(),"
            "updated_at=SYSUTCDATETIME(),input_hash=?,provenance_json=?,semantic_index_version_id=?,"
            "candidate_rank=?,decision_source=?,jev_model=?,jev_probability=?,"
            "jev_runner_up_probability=?,prompt_version=?,model_name=?,model_version=?,"
            "model_confidence=?,reasoning_summary=? WHERE tier3_staging_id=?",
            input_hash,
            json.dumps(provenance, sort_keys=True),
            provenance["semantic_index_version_id"],
            result.get("candidate_rank"),
            result["recommendation_source"],
            provenance["jev_model"],
            provenance["jev_probability"],
            provenance["jev_runner_up_probability"],
            provenance["prompt_version"],
            provenance["slm_model"],
            provenance["slm_model"],
            provenance["model_confidence_raw"],
            result["reasoning_summary"],
            identifier,
        )
        append_event(
            connection,
            str(uuid4()),
            "tier3_staging",
            identifier,
            "tier3_staging_updated",
            metadata={
                "ai_repeat_discovery": True,
                "occurrence_count": previous[0]["occurrence_count"] + 1,
            },
            actor_type="system",
            actor_id=None,
        )
        return identifier
    identifier = str(uuid4())
    fields = {
        "tier3_staging_id": identifier,
        "normalized_header": header["normalized_header"],
        "canonical_id": result["canonical_id"],
        "lob_target_id": lob_target,
        "decision_kind": identity["decision_kind"],
        **scope,
        "source_header_id": header["source_header_id"],
        "discovered_by": "ai",
        "decision_source": result["recommendation_source"],
        "semantic_index_version_id": provenance["semantic_index_version_id"],
        "candidate_rank": result.get("candidate_rank"),
        "jev_model": provenance["jev_model"],
        "jev_probability": provenance["jev_probability"],
        "jev_runner_up_probability": provenance["jev_runner_up_probability"],
        "prompt_version": provenance["prompt_version"],
        "model_name": provenance["slm_model"],
        "model_version": provenance["slm_model"],
        "model_confidence": provenance["model_confidence_raw"],
        "reasoning_summary": result["reasoning_summary"],
        "input_hash": input_hash,
        "discovery_key": key,
        "provenance_json": json.dumps(provenance, sort_keys=True),
    }
    connection.execute(
        "INSERT INTO agent_mapper.tier3_mapping_staging ("
        + ",".join(fields)
        + ") VALUES ("
        + ",".join("?" for _ in fields)
        + ")",
        *fields.values(),
    )
    append_event(
        connection,
        str(uuid4()),
        "tier3_staging",
        identifier,
        "tier3_staging_created",
        after={
            "decision_source": fields["decision_source"],
            "review_status": "pending",
            **identity,
        },
        catalogue_version_id=current_version(connection)["catalogue_version_id"],
        actor_type="system",
        actor_id=None,
    )
    return identifier

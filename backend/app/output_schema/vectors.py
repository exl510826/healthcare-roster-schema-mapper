"""Add an output version for repeating fields; never alter frozen V1 records."""

import json

from app.db.audit import append_event
from app.db.catalogue import apply_canonical, apply_lob, create_version, lock_catalogue
from app.normalization.headers import normalize_header
from app.output_schema.catalogue import load_manifest, transformation_rules
from app.services.catalogue import validate_record

SCHEMA_ID = "MEDICAID_PROVIDER_DEMOGRAPHICS_V2"


def activate_vector_policy(connection):
    from app.policy.store import activate_policy, active_policy

    config = active_policy(connection)["config"]
    config.update(
        rule_set_version="guardrails-v3-vector-fields",
        calibration=None,
        eligible_confidence_threshold=None,
        calibration_status="insufficient_labelled_data",
    )
    return activate_policy(connection, config, "Scalar/vector output governance")


def seed_vector_catalogue(connection):
    from uuid import uuid4

    lock_catalogue(connection)
    connection.execute(
        "INSERT INTO agent_mapper.output_schemas "
        "(output_schema_id,source_lob,schema_name,version,is_demo,active) VALUES (?,?,?,2,0,0)",
        SCHEMA_ID,
        "MEDICAID",
        "Medicaid Provider Demographics V2 — repeating fields",
    )
    records = [
        {**r, "field_type": "scalar", "targets": [r["lob_target"]]}
        for r in load_manifest()
        if r["standardized_col_name"] != "PROVIDER_SPECIALTY"
    ]
    records += [
        {
            "standardized_col_name": "PROVIDER_SPECIALTY",
            "domain": "Provider Classification",
            "data_type": "string",
            "field_type": "vector",
            "targets": ["Specialty_*"],
            "aliases": [
                "Specialty",
                "Primary Specialty",
                "Secondary Specialty",
                "Addl Specialty",
                "Additional Specialty",
            ],
            "transformation_rule": "Provider specialty; keep each numbered occurrence separate.",
        },
        {
            "standardized_col_name": "PROVIDER_LANGUAGE",
            "domain": "Provider Demographics",
            "data_type": "string",
            "field_type": "vector",
            "targets": ["Provider_language_*"],
            "aliases": ["Language", "Provider Language", "Language Spoken", "Spoken Language"],
            "transformation_rule": "Provider language; keep each occurrence separate.",
        },
    ]
    for position, item in enumerate(records, 1):
        identifier = "medicaid.v2." + item["standardized_col_name"].lower()
        name = item["targets"][0]
        target_id = "medicaid.v2." + (
            "specialty_template"
            if name == "Specialty_*"
            else "language_template"
            if name == "Provider_language_*"
            else name
        )
        apply_lob(
            connection,
            validate_record(
                {
                    "lob_target_id": target_id,
                    "lob_target_name": name,
                    "lob": "MEDICAID",
                    "active": True,
                },
                "lob",
            ),
        )
        connection.execute(
            "UPDATE agent_mapper.lob_targets SET output_schema_id=?,ordinal_position=?,"
            "output_data_type=? WHERE lob_target_id=?",
            SCHEMA_ID,
            position,
            item["data_type"],
            target_id,
        )
        apply_canonical(
            connection,
            validate_record(
                {
                    "canonical_id": identifier,
                    "canonical_name": item["standardized_col_name"],
                    "domain": item["domain"],
                    "data_type": item["data_type"],
                    "description": item["transformation_rule"],
                    "business_definition": item["standardized_col_name"].replace("_", " ")
                    + ". "
                    + item["transformation_rule"],
                    "aliases": list({normalize_header(a): a for a in item["aliases"]}.values()),
                    "active": True,
                    "field_type": item["field_type"],
                    "vector_target_template": name if item["field_type"] == "vector" else None,
                    "default_lob_target_id": target_id,
                    "valid_lob_target_ids": [target_id],
                }
            ),
        )
        rules = transformation_rules(item)
        connection.execute(
            "INSERT INTO agent_mapper.canonical_transformation_rules "
            "(canonical_id,rule_version,description,rules_json) VALUES (?,?,?,?)",
            identifier,
            "medicaid-transform-v2",
            item["transformation_rule"],
            json.dumps(rules),
        )
    version = create_version(connection, "Added scalar/vector fields and Medicaid V2 templates")
    activate_vector_policy(connection)
    append_event(
        connection,
        str(uuid4()),
        "catalogue",
        version["catalogue_version_id"],
        "output_schema_seeded",
        metadata={
            "output_schema_id": SCHEMA_ID,
            "canonical_count": len(records),
            "vector_fields": ["PROVIDER_SPECIALTY", "PROVIDER_LANGUAGE"],
        },
        catalogue_version_id=version["catalogue_version_id"],
        actor_type="system",
    )

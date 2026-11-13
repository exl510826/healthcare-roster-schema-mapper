"""Forward-only V2 catalogue amendments; stable IDs preserve approved history."""

import json
from pathlib import Path
from uuid import uuid4

from app.db.audit import append_event
from app.db.catalogue import (
    apply_canonical,
    apply_lob,
    create_version,
    get_record,
    lock_catalogue,
)
from app.normalization.headers import normalize_header
from app.output_schema.catalogue import transformation_rules
from app.output_schema.vectors import SCHEMA_ID
from app.services.catalogue import CANONICAL_FIELDS, validate_record


def amendment_fields():
    data = json.loads(
        (Path(__file__).resolve().parents[1] / "data/medicaid_v2_amendments.json").read_text(
            encoding="utf-8"
        )
    )
    if data["output_schema_id"] != SCHEMA_ID:
        raise ValueError("V2 amendments must belong to the V2 output schema.")
    return data["fields"]


def canonical_record(field):
    return validate_record(
        {
            "canonical_id": "medicaid.v2." + field["canonical_name"].lower(),
            "canonical_name": field["canonical_name"],
            "description": field["definition"],
            "business_definition": field["definition"],
            "domain": field["domain"],
            "data_type": field["data_type"],
            "field_type": "scalar",
            "aliases": list({normalize_header(a): a for a in field["aliases"]}.values()),
            "example_values": field["examples"],
            "default_lob_target_id": "medicaid.v2." + field["target"],
            "valid_lob_target_ids": ["medicaid.v2." + field["target"]],
            "active": True,
        }
    )


def apply_v2_amendments(connection):
    """Caller owns the transaction. No uploads, decisions or memory are created."""
    lock_catalogue(connection)
    if not connection.execute(
        "SELECT 1 FROM agent_mapper.output_schemas WHERE output_schema_id=?", SCHEMA_ID
    ).fetchone():
        raise ValueError("Initialize the Medicaid V2 catalogue before applying amendments.")

    # References throughout memory, staging, drafts and history use these immutable IDs.
    # Rename their business labels rather than rewriting prior approved decisions.
    tax = get_record(connection, "medicaid.v2.TaxID", "lob")
    apply_lob(
        connection,
        validate_record(
            {k: tax.get(k) for k in ("lob_target_id", "lob", "entity", "state", "active")}
            | {"lob_target_name": "TIN"},
            "lob",
        ),
    )
    provider = get_record(connection, "medicaid.v2.provider_entity_type")
    request = {k: provider[k] for k in CANONICAL_FIELDS}
    request["canonical_name"] = "PROVIDER_TYPE"
    request["aliases"] = list(
        {
            normalize_header(a): a
            for a in provider["aliases"] + ["Provider Type", "Provider Entity Type", "Entity Type"]
        }.values()
    )
    apply_canonical(connection, validate_record(request))

    position = (
        connection.execute(
            "SELECT MAX(ordinal_position) FROM agent_mapper.lob_targets "
            "WHERE output_schema_id=? AND vector_canonical_id IS NULL",
            SCHEMA_ID,
        ).fetchone()[0]
        or 0
    )
    changed = [provider["canonical_id"], "medicaid.v2.provider_tax_id"]
    for field in amendment_fields():
        record = canonical_record(field)
        target = record["default_lob_target_id"]
        existing = connection.execute(
            "SELECT ordinal_position FROM agent_mapper.lob_targets WHERE lob_target_id=?",
            target,
        ).fetchone()
        ordinal = existing[0] if existing else position + 1
        position = max(position, ordinal)
        apply_lob(
            connection,
            validate_record(
                {
                    "lob_target_id": target,
                    "lob_target_name": field["target"],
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
            ordinal,
            field["data_type"],
            target,
        )
        apply_canonical(connection, record)
        rule_item = {
            "standardized_col_name": field["canonical_name"],
            "data_type": field["data_type"],
        }
        rules = json.dumps(transformation_rules(rule_item))
        connection.execute(
            "IF EXISTS (SELECT 1 FROM agent_mapper.canonical_transformation_rules "
            "WHERE canonical_id=?) UPDATE agent_mapper.canonical_transformation_rules "
            "SET rule_version='medicaid-transform-v2-amendments-1',description=?,rules_json=? "
            "WHERE canonical_id=? ELSE INSERT INTO agent_mapper.canonical_transformation_rules "
            "(canonical_id,rule_version,description,rules_json) VALUES "
            "(?,'medicaid-transform-v2-amendments-1',?,?)",
            record["canonical_id"],
            field["rule"],
            rules,
            record["canonical_id"],
            record["canonical_id"],
            field["rule"],
            rules,
        )
        changed.append(record["canonical_id"])
    version = create_version(
        connection, "V2: TIN, provider type, directory, age and billing address"
    )
    append_event(
        connection,
        str(uuid4()),
        "catalogue",
        version["catalogue_version_id"],
        "catalogue_imported",
        metadata={
            "source": "017_medicaid_v2_amendments",
            "output_schema_id": SCHEMA_ID,
            "canonical_ids": changed,
            "retained_reference_ids": True,
        },
        catalogue_version_id=version["catalogue_version_id"],
        actor_type="system",
    )
    return version


def address_context_fields():
    return json.loads(
        (Path(__file__).resolve().parents[1] / "data/medicaid_v2_address_context.json").read_text(
            encoding="utf-8"
        )
    )


def apply_v2_address_context(connection):
    """Keep service address evidence distinct after introducing billing meanings."""
    lock_catalogue(connection)
    changed = []
    for key, meaning in address_context_fields().items():
        identifier = "medicaid.v2." + key
        record = get_record(connection, identifier)
        request = {k: record[k] for k in CANONICAL_FIELDS}
        request.update(description=meaning["definition"], business_definition=meaning["definition"])
        request["aliases"] = list(
            {normalize_header(a): a for a in record["aliases"] + meaning["aliases"]}.values()
        )
        apply_canonical(connection, validate_record(request))
        changed.append(identifier)
    version = create_version(connection, "V2: distinguish service and billing address meanings")
    append_event(
        connection,
        str(uuid4()),
        "catalogue",
        version["catalogue_version_id"],
        "catalogue_imported",
        metadata={
            "source": "018_medicaid_v2_address_context",
            "output_schema_id": SCHEMA_ID,
            "canonical_ids": changed,
        },
        catalogue_version_id=version["catalogue_version_id"],
        actor_type="system",
    )
    return version

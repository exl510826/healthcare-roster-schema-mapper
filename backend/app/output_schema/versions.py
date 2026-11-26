"""Import complete output definitions and choose the format used for new uploads."""

import csv
import hashlib
import io
import json
from uuid import uuid4

from fastapi import HTTPException

from app.db.audit import append_event
from app.db.catalogue import (
    apply_canonical,
    apply_lob,
    create_version,
    current_version,
    lock_catalogue,
)
from app.normalization.headers import normalize_header
from app.output_schema.catalogue import list_schemas, transformation_rules
from app.services.catalogue import validate_record

IMPORT_SIZE = 5 * 1024 * 1024
REQUIRED_FIELDS = {"standardized_col_name", "lob_target", "data_type", "domain"}
OPTIONAL_FIELDS = {"description", "aliases", "field_type"}


def parse_version_csv(content):
    if not content or len(content) > IMPORT_SIZE:
        raise HTTPException(422, "Upload a nonempty CSV file of up to 5 MiB.")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")), strict=True)
        fields = reader.fieldnames or []
        if (
            len(fields) != len(set(fields))
            or not REQUIRED_FIELDS <= set(fields) <= REQUIRED_FIELDS | OPTIONAL_FIELDS
        ):
            raise HTTPException(
                422,
                "Use the sample CSV headings, including standardized_col_name, "
                "lob_target, data_type and domain.",
            )
        records = []
        for row in reader:
            if len(records) >= 5000 or None in row or None in row.values():
                raise HTTPException(
                    422,
                    f"Check the cell count at CSV line {reader.line_num}. "
                    "A file may have up to 5,000 definitions.",
                )
            records.append({key: value.strip() for key, value in row.items()})
    except (UnicodeDecodeError, csv.Error) as error:
        raise HTTPException(422, "Use a valid UTF-8 CSV file.") from error
    if not records:
        raise HTTPException(422, "Add at least one standard column to the CSV.")
    return records


def version_records(records, version):
    columns, targets = set(), set()
    for position, record in enumerate(records, 1):
        name = record["standardized_col_name"]
        output = record["lob_target"]
        field_type = record.get("field_type") or "scalar"
        normalized = normalize_header(name)
        if not normalized or normalized in columns or output.casefold() in targets:
            raise HTTPException(
                422, f"CSV definition {position} needs a unique standard column and output name."
            )
        if field_type == "scalar" and "*" in output:
            raise HTTPException(
                422, f"CSV definition {position} uses a wildcard. Set field_type to vector."
            )
        columns.add(normalized)
        targets.add(output.casefold())
        canonical_id = f"medicaid.v{version}.column_{position}"
        target_id = f"medicaid.v{version}.target_{position}"
        target = validate_record(
            {"lob_target_id": target_id, "lob_target_name": output, "lob": "MEDICAID"},
            "lob",
            position,
        )
        description = record.get("description") or f"{name} in the provider roster."
        canonical = validate_record(
            {
                "canonical_id": canonical_id,
                "canonical_name": name,
                "domain": record["domain"],
                "description": description,
                "business_definition": description,
                "data_type": record["data_type"],
                "field_type": field_type,
                "aliases": [
                    value for value in record.get("aliases", "").split("|") if value.strip()
                ],
                "default_lob_target_id": target_id,
                "valid_lob_target_ids": [target_id],
                "vector_target_template": output if field_type == "vector" else None,
            },
            row=position,
        )
        yield position, canonical, target


def import_output_version(connection, content):
    records = parse_version_csv(content)
    try:
        lock_catalogue(connection)
        digest = hashlib.sha256(content).hexdigest()
        schemas = list_schemas(connection, active_only=False)
        if any(item["source_manifest_hash"] == digest for item in schemas):
            raise HTTPException(
                409, "This file already defines an output version. Select it from the list."
            )
        version = max((item["version"] for item in schemas), default=0) + 1
        definitions = list(version_records(records, version))
        schema_id = f"MEDICAID_PROVIDER_DEMOGRAPHICS_V{version}"
        name = f"Medicaid Provider Demographics V{version}"
        connection.execute(
            "INSERT INTO agent_mapper.output_schemas "
            "(output_schema_id,source_lob,schema_name,version,active,source_manifest_hash) "
            "VALUES (?,'MEDICAID',?,?,0,?)",
            schema_id,
            name,
            version,
            digest,
        )
        for position, canonical, target in definitions:
            apply_lob(connection, target)
            connection.execute(
                "UPDATE agent_mapper.lob_targets SET output_schema_id=?,ordinal_position=?,"
                "output_data_type=? WHERE lob_target_id=?",
                schema_id,
                position,
                canonical["data_type"],
                target["lob_target_id"],
            )
            apply_canonical(connection, canonical)
            rules = transformation_rules(
                {
                    "standardized_col_name": canonical["canonical_name"],
                    "data_type": canonical["data_type"],
                }
            )
            connection.execute(
                "INSERT INTO agent_mapper.canonical_transformation_rules "
                "(canonical_id,rule_version,description,rules_json) VALUES (?,?,?,?)",
                canonical["canonical_id"],
                f"medicaid-transform-v{version}",
                canonical["description"],
                json.dumps(rules),
            )
        snapshot = create_version(connection, f"Imported output format V{version}")
        snapshot_id = snapshot["catalogue_version_id"]
        append_event(
            connection,
            str(uuid4()),
            "catalogue",
            snapshot_id,
            "output_schema_imported",
            metadata={"output_schema_id": schema_id, "row_count": len(records)},
            catalogue_version_id=snapshot_id,
            actor_type="import",
        )
        result = next(
            item
            for item in list_schemas(connection, False)
            if item["output_schema_id"] == schema_id
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def select_output_version(connection, identifier, actor_type="system"):
    """Runs inside the caller's transaction. Version selection does not change embeddings."""
    lock_catalogue(connection)
    schemas = list_schemas(connection, active_only=False)
    selected = next((item for item in schemas if item["output_schema_id"] == identifier), None)
    if not selected:
        raise HTTPException(404, "Output version was not found.")
    if not selected["active"]:
        previous = next((item["output_schema_id"] for item in schemas if item["active"]), None)
        connection.execute("UPDATE agent_mapper.output_schemas SET active=0 WHERE active=1")
        connection.execute(
            "UPDATE agent_mapper.output_schemas SET active=1 WHERE output_schema_id=?", identifier
        )
        snapshot_id = current_version(connection)["catalogue_version_id"]
        append_event(
            connection,
            str(uuid4()),
            "catalogue",
            snapshot_id,
            "output_schema_activated",
            before={"output_schema_id": previous},
            after={"output_schema_id": identifier},
            catalogue_version_id=snapshot_id,
            actor_type=actor_type,
            actor_id="local_user" if actor_type == "user" else None,
        )
    return {**selected, "active": True}

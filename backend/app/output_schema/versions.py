"""Import complete output definitions and choose the format used for new uploads."""

import csv
import hashlib
import io
import json
import re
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


def normalize_lob(value):
    lob = value.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,59}", lob):
        raise HTTPException(
            422, "Use a LOB code such as MEDICARE or DENTAL. Use hyphens for spaces."
        )
    return lob


def format_id(lob, version):
    if lob == "MEDICAID":
        return f"MEDICAID_PROVIDER_DEMOGRAPHICS_V{version}"
    return f"{lob}_V{version}"


def create_output_format(connection, source_lob, schema_name):
    lob, name = normalize_lob(source_lob), schema_name.strip()
    if not name or len(name) > 120:
        raise HTTPException(422, "Enter an output format name of up to 120 characters.")
    try:
        lock_catalogue(connection)
        if any(item["source_lob"] == lob for item in list_schemas(connection, False)):
            raise HTTPException(409, "This line of business already has an output format.")
        identifier = format_id(lob, 1)
        connection.execute(
            "INSERT INTO agent_mapper.output_schemas "
            "(output_schema_id,source_lob,schema_name,version,active) VALUES (?,?,?,1,1)",
            identifier,
            lob,
            name,
        )
        snapshot = create_version(connection, f"Created {lob} output format")
        append_event(
            connection,
            str(uuid4()),
            "catalogue",
            snapshot["catalogue_version_id"],
            "output_schema_created",
            metadata={"output_schema_id": identifier, "source_lob": lob},
            catalogue_version_id=snapshot["catalogue_version_id"],
        )
        result = next(
            item for item in list_schemas(connection) if item["output_schema_id"] == identifier
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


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


def version_records(records, version, lob="MEDICAID"):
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
        canonical_id = f"{lob.lower()}.v{version}.column_{position}"
        target_id = f"{lob.lower()}.v{version}.target_{position}"
        target = validate_record(
            {"lob_target_id": target_id, "lob_target_name": output, "lob": lob},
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


def import_output_version(connection, content, source_lob="MEDICAID", schema_name=None):
    records = parse_version_csv(content)
    lob = normalize_lob(source_lob)
    try:
        lock_catalogue(connection)
        digest = hashlib.sha256(content).hexdigest()
        schemas = [item for item in list_schemas(connection, False) if item["source_lob"] == lob]
        if any(item["source_manifest_hash"] == digest for item in schemas):
            raise HTTPException(
                409, "This file already defines an output version. Select it from the list."
            )
        version = max((item["version"] for item in schemas), default=0) + 1
        definitions = list(version_records(records, version, lob))
        schema_id = format_id(lob, version)
        title = "Medicaid Provider Demographics" if lob == "MEDICAID" else f"{lob.title()} Output"
        name = schema_name.strip() if schema_name else f"{title} V{version}"
        if not name or len(name) > 120:
            raise HTTPException(422, "Enter an output format name of up to 120 characters.")
        connection.execute(
            "INSERT INTO agent_mapper.output_schemas "
            "(output_schema_id,source_lob,schema_name,version,active,source_manifest_hash) "
            "VALUES (?,?,?,?,0,?)",
            schema_id,
            lob,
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
                f"{'medicaid' if lob == 'MEDICAID' else 'output'}-transform-v{version}",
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
        lob = selected["source_lob"]
        previous = next(
            (
                item["output_schema_id"]
                for item in schemas
                if item["active"] and item["source_lob"] == lob
            ),
            None,
        )
        connection.execute(
            "UPDATE agent_mapper.output_schemas SET active=0 WHERE active=1 AND source_lob=?", lob
        )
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

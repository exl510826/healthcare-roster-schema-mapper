import csv
import hashlib
import io
import json
from pathlib import Path

from fastapi import HTTPException

SCHEMA_ID = "MEDICAID_PROVIDER_DEMOGRAPHICS_V1"
SOURCE_LOB = "MEDICAID"
DEMO_SUITE = "phase10-medicaid-provider-v1"
MANIFEST_PATH = Path(__file__).resolve().parents[3] / "specs/medicaid-provider-demographics-v1.csv"


def verified_demo_fixture(filename, file_hash):
    manifest = MANIFEST_PATH.parent.parent / "backend/data/phase10/fixtures/manifest.json"
    if not manifest.exists():
        return False
    return any(
        item["filename"] == filename and item["sha256"] == file_hash
        for item in json.loads(manifest.read_text(encoding="utf-8"))["fixtures"]
    )


def load_manifest(path=None):
    content = Path(path or MANIFEST_PATH).read_bytes()
    records = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    if (
        len(records) != 33
        or len({item["standardized_col_name"] for item in records}) != 33
        or len({item["lob_target"] for item in records}) != 33
    ):
        raise ValueError(
            "The frozen Medicaid V1 manifest must contain 33 unique canonical/target pairs."
        )
    if any(
        item["data_type"] not in {"string", "date", "boolean"}
        or item["domain"] == item["lob_target"]
        for item in records
    ):
        raise ValueError("Invalid frozen output-column semantics.")
    return [
        {
            **item,
            "ordinal_position": ordinal,
            "canonical_id": "medicaid.v1." + item["standardized_col_name"].lower(),
            "lob_target_id": "medicaid.v1." + item["lob_target"],
            "aliases": item["raw_alias_examples"].split("|"),
            "manifest_hash": hashlib.sha256(content).hexdigest(),
        }
        for ordinal, item in enumerate(records, 1)
    ]


USABLE_OUTPUT_FORMAT = """EXISTS (
    SELECT 1 FROM agent_mapper.lob_targets l
    JOIN agent_mapper.canonical_lob_applicability a ON a.lob_target_id=l.lob_target_id
    JOIN agent_mapper.canonical_columns c ON c.canonical_id=a.canonical_id
    WHERE l.output_schema_id=s.output_schema_id AND l.active=1
        AND l.vector_canonical_id IS NULL AND a.active=1 AND c.active=1
)"""


def list_schemas(connection, active_only=True, *, upload_ready=False):
    from app.db.catalogue import rows

    return rows(
        connection,
        "SELECT output_schema_id,source_lob,schema_name,version,active,"
        "is_demo,source_manifest_hash FROM agent_mapper.output_schemas s WHERE 1=1"
        + (" AND active=1" if active_only else "")
        + (" AND " + USABLE_OUTPUT_FORMAT if upload_ready else "")
        + " ORDER BY schema_name,version",
    )


def schema_details(connection, identifier):
    from app.db.catalogue import rows

    schema = next(
        (
            item
            for item in list_schemas(connection, False)
            if item["output_schema_id"] == identifier
        ),
        None,
    )
    if not schema:
        raise HTTPException(404, "Output schema was not found.")
    columns = rows(
        connection,
        """SELECT l.lob_target_id AS output_column_id,
        l.lob_target_name AS output_column_name,l.ordinal_position,
        COALESCE(l.output_data_type,c.data_type) AS data_type,
        l.active,c.canonical_id,c.canonical_name AS standardized_col_name,c.domain,
        t.rule_version,t.description AS transformation_rule
        FROM agent_mapper.lob_targets l
        LEFT JOIN agent_mapper.canonical_columns c ON c.default_lob_target_id=l.lob_target_id
        LEFT JOIN agent_mapper.canonical_transformation_rules t ON t.canonical_id=c.canonical_id
        WHERE l.output_schema_id=? AND l.vector_canonical_id IS NULL ORDER BY l.ordinal_position""",
        identifier,
    )
    return {**schema, "columns": columns}


def scope_catalogue(connection, schema_id, canonicals, targets):
    if not schema_id:
        scoped_targets = [item for item in targets if not item.get("output_schema_id")]
        schema_canonicals = {
            str(row[0])
            for row in connection.execute(
                "SELECT c.canonical_id FROM agent_mapper.canonical_columns c "
                "JOIN agent_mapper.lob_targets l ON l.lob_target_id=c.default_lob_target_id "
                "WHERE l.output_schema_id IS NOT NULL"
            ).fetchall()
        }
        return (
            [item for item in canonicals if item["canonical_id"] not in schema_canonicals],
            scoped_targets,
        )
    scoped = {
        item["lob_target_id"] for item in targets if item.get("output_schema_id") == schema_id
    }
    allowed = {
        str(row[0])
        for row in connection.execute(
            "SELECT canonical_id FROM agent_mapper.canonical_lob_applicability WHERE active=1 "
            "AND lob_target_id IN (SELECT lob_target_id FROM agent_mapper.lob_targets "
            "WHERE output_schema_id=? AND active=1)",
            schema_id,
        ).fetchall()
    }
    return (
        [item for item in canonicals if item["canonical_id"] in allowed],
        [item for item in targets if item["lob_target_id"] in scoped],
    )


def transformation_rules(item):
    canonical = item["standardized_col_name"]
    return {
        "trim": True,
        "data_type": item["data_type"],
        "preserve_identifier": item["data_type"] == "string",
        "pattern": r"\d{10}" if canonical == "PROVIDER_NPI" else None,
        "uppercase": canonical == "PROVIDER_TAXONOMY_CODE",
        "boolean_values": {
            "true": True,
            "false": False,
            "yes": True,
            "no": False,
            "y": True,
            "n": False,
            "1": True,
            "0": False,
        }
        if item["data_type"] == "boolean"
        else None,
        "date_format": "%Y-%m-%d" if item["data_type"] == "date" else None,
    }


def seed_catalogue(connection):
    from uuid import uuid4

    from app.db.audit import append_event
    from app.db.catalogue import apply_canonical, apply_lob, create_version, lock_catalogue
    from app.services.catalogue import validate_record

    records = load_manifest()
    lock_catalogue(connection)
    existing = connection.execute(
        "SELECT source_manifest_hash FROM agent_mapper.output_schemas WHERE output_schema_id=?",
        SCHEMA_ID,
    ).fetchone()
    if existing and existing[0] != records[0]["manifest_hash"]:
        raise ValueError("Frozen V1 manifest changed; create a new output schema version.")
    connection.execute(
        """IF NOT EXISTS(SELECT 1 FROM agent_mapper.output_schemas WHERE output_schema_id=?)
        INSERT INTO agent_mapper.output_schemas(output_schema_id,source_lob,schema_name,
        version,is_demo,source_manifest_hash)
        VALUES (?,?,?,1,1,?)""",
        SCHEMA_ID,
        SCHEMA_ID,
        SOURCE_LOB,
        SCHEMA_ID,
        records[0]["manifest_hash"],
    )
    connection.execute(
        "UPDATE agent_mapper.output_schemas SET active=1 WHERE output_schema_id=?", SCHEMA_ID
    )
    for item in records:
        apply_lob(
            connection,
            validate_record(
                {
                    "lob_target_id": item["lob_target_id"],
                    "lob_target_name": item["lob_target"],
                    "lob": SOURCE_LOB,
                    "active": True,
                },
                "lob",
            ),
        )
        connection.execute(
            "UPDATE agent_mapper.lob_targets SET output_schema_id=?,ordinal_position=?,"
            "output_data_type=?,is_synthetic=1 WHERE lob_target_id=?",
            SCHEMA_ID,
            item["ordinal_position"],
            item["data_type"],
            item["lob_target_id"],
        )
        # Normalization collapses NPI 1/NPI1; keep one normalized alias per canonical.
        from app.normalization.headers import normalize_header

        aliases = list({normalize_header(alias): alias for alias in item["aliases"]}.values())
        definition = (
            "Synthetic provider catalogue. "
            + item["standardized_col_name"].replace("_", " ").title()
            + ". "
            + item["transformation_rule"]
        )
        if item["standardized_col_name"] == "PROVIDER_NPI":
            definition += (
                " National Provider Identifier identifying a healthcare provider; "
                "not a tax ID or Medicaid ID."
            )
        if item["standardized_col_name"] == "PROVIDER_MEDICAID_EFFECTIVE_DATE":
            definition += " Date Medicaid participation begins."
        apply_canonical(
            connection,
            validate_record(
                {
                    "canonical_id": item["canonical_id"],
                    "canonical_name": item["standardized_col_name"],
                    "description": definition,
                    "business_definition": definition,
                    "domain": item["domain"],
                    "data_type": item["data_type"],
                    "aliases": aliases,
                    "valid_lob_target_ids": [item["lob_target_id"]],
                    "default_lob_target_id": item["lob_target_id"],
                    "active": True,
                }
            ),
        )
        connection.execute(
            "UPDATE agent_mapper.canonical_columns SET is_synthetic=1 WHERE canonical_id=?",
            item["canonical_id"],
        )
        connection.execute(
            """IF EXISTS(SELECT 1 FROM agent_mapper.canonical_transformation_rules
            WHERE canonical_id=?)
            UPDATE agent_mapper.canonical_transformation_rules
            SET rule_version='medicaid-transform-v1',
            description=?,rules_json=? WHERE canonical_id=?
            ELSE INSERT INTO agent_mapper.canonical_transformation_rules
            (canonical_id,rule_version,description,rules_json)
            VALUES (?,'medicaid-transform-v1',?,?)""",
            item["canonical_id"],
            item["transformation_rule"],
            json.dumps(transformation_rules(item)),
            item["canonical_id"],
            item["canonical_id"],
            item["transformation_rule"],
            json.dumps(transformation_rules(item)),
        )
    version = create_version(connection, "Phase 10: frozen Medicaid provider output schema V1")
    append_event(
        connection,
        str(uuid4()),
        "catalogue",
        version["catalogue_version_id"],
        "output_schema_seeded",
        metadata={
            "output_schema_id": SCHEMA_ID,
            "mapping_count": 33,
            "manifest_hash": records[0]["manifest_hash"],
        },
        catalogue_version_id=version["catalogue_version_id"],
        actor_type="system",
    )
    return {
        "mapping_count": len(records),
        "output_schema_id": SCHEMA_ID,
        "catalogue_version": version,
    }

"""Transactional managed catalogue queries. All mutations share one database lock."""

import json
from uuid import uuid4

from fastapi import HTTPException

from app.services.catalogue import invalid, serialize_snapshot

CANONICAL_SQL = """SELECT canonical_id,canonical_name,description,business_definition,domain,
    default_lob_target_id,
    field_type,vector_target_template,data_type,negative_keywords_json,example_values_json,active,is_synthetic,created_at,updated_at
    FROM agent_mapper.canonical_columns"""
LOB_SQL = """SELECT lob_target_id,lob_target_name,lob,entity,state,active,is_synthetic,
    output_schema_id,ordinal_position,output_data_type,
    created_at,updated_at,vector_canonical_id,vector_occurrence FROM agent_mapper.lob_targets"""


def rows(connection, sql, *parameters):
    cursor = connection.execute(sql, *parameters)
    fields = [column[0] for column in cursor.description]
    return [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]


def header_detection_labels(connection):
    """Read label clues only; detection does not restrict later mapping choices."""
    return [
        item[0]
        for item in connection.execute(
            "SELECT canonical_name FROM agent_mapper.canonical_columns WHERE active=1 "
            "UNION SELECT a.alias_text FROM agent_mapper.canonical_aliases a "
            "JOIN agent_mapper.canonical_columns c ON c.canonical_id=a.canonical_id "
            "WHERE a.active=1 AND c.active=1"
        ).fetchall()
    ]


def lock_catalogue(connection, mode="Exclusive"):
    connection.execute("SET XACT_ABORT ON;")
    connection.execute(
        """
        DECLARE @result int;
        EXEC @result=sys.sp_getapplock @Resource=N'agent_mapper_catalogue',
            @LockMode=?, @LockOwner='Transaction', @LockTimeout=10000;
        IF @result < 0 THROW 51005, 'Catalogue is busy. Please retry.', 1;
    """,
        mode,
    )


def list_lobs(connection, q="", active="all", output_schema_id=None):
    return rows(
        connection,
        LOB_SQL + " WHERE (?='all' OR active=?) AND "
        "(?='' OR CHARINDEX(?,lob_target_id+' '+lob_target_name+' '+lob+"
        "' '+COALESCE(entity,'')+' '+COALESCE(state,''))>0) "
        "AND (? IS NULL OR output_schema_id=?) ORDER BY lob_target_id",
        active,
        active == "true",
        q,
        q,
        output_schema_id,
        output_schema_id,
    )


def list_canonicals(
    connection, q="", active="all", domain="", data_type="", lob="", output_schema_id=None
):
    records = rows(
        connection,
        CANONICAL_SQL
        + """
        WHERE (?='all' OR active=?) AND (?='' OR domain=?) AND (?='' OR data_type=?)
        AND (?='' OR CHARINDEX(?,canonical_id+' '+canonical_name+' '+description+' '+domain)>0
            OR EXISTS (SELECT 1 FROM agent_mapper.canonical_aliases a
                WHERE a.canonical_id=canonical_columns.canonical_id AND a.active=1
                AND CHARINDEX(?,a.alias_text+' '+a.normalized_alias)>0))
        AND (?='' OR NOT EXISTS (SELECT 1 FROM agent_mapper.canonical_lob_applicability p
            WHERE p.canonical_id=canonical_columns.canonical_id AND p.active=1)
            OR EXISTS (SELECT 1 FROM agent_mapper.canonical_lob_applicability p
            WHERE p.canonical_id=canonical_columns.canonical_id AND p.active=1
            AND p.lob_target_id=?))
        AND (? IS NULL OR EXISTS (SELECT 1 FROM agent_mapper.lob_targets t
            WHERE t.output_schema_id=? AND (t.lob_target_id=canonical_columns.default_lob_target_id
                OR EXISTS (SELECT 1 FROM agent_mapper.canonical_lob_applicability p
                    WHERE p.canonical_id=canonical_columns.canonical_id AND p.active=1
                    AND p.lob_target_id=t.lob_target_id))))
        ORDER BY canonical_id
    """,
        active,
        active == "true",
        domain,
        domain,
        data_type,
        data_type,
        q,
        q,
        q,
        lob,
        lob,
        output_schema_id,
        output_schema_id,
    )
    aliases = rows(
        connection,
        "SELECT alias_id,canonical_id,alias_text,normalized_alias,alias_type,active "
        "FROM agent_mapper.canonical_aliases ORDER BY normalized_alias,alias_type",
    )
    applicability = rows(
        connection,
        "SELECT canonical_id,lob_target_id FROM "
        "agent_mapper.canonical_lob_applicability WHERE active=1 ORDER BY lob_target_id",
    )
    for record in records:
        record["negative_keywords"] = json.loads(record.pop("negative_keywords_json"))
        record["example_values"] = json.loads(record.pop("example_values_json"))
        record["alias_records"] = [
            {**alias, "alias_id": str(alias["alias_id"]).lower()}
            for alias in aliases
            if alias["canonical_id"] == record["canonical_id"]
        ]
        for field, kind in [("aliases", "alias"), ("abbreviations", "abbreviation")]:
            record[field] = [
                alias["alias_text"]
                for alias in record["alias_records"]
                if alias["alias_type"] == kind and alias["active"]
            ]
        record["valid_lob_target_ids"] = [
            pair["lob_target_id"]
            for pair in applicability
            if pair["canonical_id"] == record["canonical_id"]
        ]
    return records


def snapshot(connection, include_instances=False):
    return {
        "canonical_columns": rows(
            connection,
            """SELECT canonical_id,canonical_name,description,
            business_definition,domain,data_type,negative_keywords_json,example_values_json,active,
            default_lob_target_id,field_type,vector_target_template,
            is_synthetic FROM agent_mapper.canonical_columns""",
        ),
        "aliases": rows(
            connection,
            "SELECT canonical_id,alias_text,normalized_alias,alias_type,active "
            "FROM agent_mapper.canonical_aliases",
        ),
        "lob_targets": rows(
            connection,
            "SELECT lob_target_id,lob_target_name,lob,entity,state,active,"
            "is_synthetic,output_schema_id,ordinal_position,output_data_type,"
            "vector_canonical_id,vector_occurrence FROM agent_mapper.lob_targets"
            + ("" if include_instances else " WHERE vector_canonical_id IS NULL"),
        ),
        "applicability": rows(
            connection,
            "SELECT canonical_id,lob_target_id,active FROM "
            "agent_mapper.canonical_lob_applicability",
        ),
        "output_schemas": rows(
            connection,
            "SELECT output_schema_id,source_lob,schema_name,"
            "version,active,is_demo,source_manifest_hash FROM agent_mapper.output_schemas",
        ),
        "transformations": rows(
            connection,
            "SELECT canonical_id,rule_version,description,rules_json "
            "FROM agent_mapper.canonical_transformation_rules",
        ),
    }


def versions(connection, identifier=None, details=False):
    fields = "catalogue_version_id,version_number,snapshot_hash,change_summary,created_at"
    if details:
        fields += ",snapshot_json"
    result = rows(
        connection,
        "SELECT "
        + fields
        + " FROM agent_mapper.catalogue_versions"
        + (" WHERE catalogue_version_id=?" if identifier else "")
        + " ORDER BY version_number DESC",
        *([identifier] if identifier else []),
    )
    return [
        {**record, "catalogue_version_id": str(record["catalogue_version_id"]).lower()}
        for record in result
    ]


def current_version(connection):
    result = rows(
        connection,
        "SELECT TOP(1) catalogue_version_id,version_number,snapshot_hash,"
        "change_summary,created_at FROM agent_mapper.catalogue_versions ORDER BY "
        "version_number DESC",
    )
    if not result:
        raise HTTPException(
            503, "Run the documented database migrations to initialize the catalogue."
        )
    return {**result[0], "catalogue_version_id": str(result[0]["catalogue_version_id"]).lower()}


def create_version(connection, summary):
    text, digest = serialize_snapshot(snapshot(connection))
    latest = versions(connection)
    if latest and latest[0]["snapshot_hash"] == digest:
        return latest[0]
    identifier = str(uuid4())
    connection.execute(
        """INSERT INTO agent_mapper.catalogue_versions
        (catalogue_version_id,version_number,snapshot_json,snapshot_hash,change_summary)
        VALUES (?,?,?,?,?)""",
        identifier,
        latest[0]["version_number"] + 1 if latest else 1,
        text,
        digest,
        summary,
    )
    return current_version(connection)


def initialize_catalogue(connection):
    lock_catalogue(connection)
    version = create_version(connection, "Initial catalogue baseline")
    connection.execute(
        "UPDATE agent_mapper.mapping_decisions SET catalogue_version_id=? "
        "WHERE catalogue_version_id IS NULL",
        version["catalogue_version_id"],
    )
    connection.execute(
        "ALTER TABLE agent_mapper.mapping_decisions ADD CONSTRAINT "
        "CK_mapping_catalogue_required CHECK (catalogue_version_id IS NOT NULL)"
    )


def get_record(connection, identifier, kind="canonical"):
    records = list_canonicals(connection) if kind == "canonical" else list_lobs(connection)
    key = "canonical_id" if kind == "canonical" else "lob_target_id"
    found = next(
        (record for record in records if record[key].casefold() == identifier.casefold()), None
    )
    if found is None:
        raise HTTPException(404, f"{kind} ID was not found.")
    return found


def apply_canonical(connection, record):
    identifier = record["canonical_id"]
    validate_frozen_mapping(record, "canonical")
    existing = rows(
        connection,
        "SELECT canonical_id FROM agent_mapper.canonical_columns WHERE canonical_id=?",
        identifier,
    )
    if existing and existing[0]["canonical_id"] != identifier:
        invalid(
            [
                {
                    "row": 1,
                    "field": "canonical_id",
                    "message": "ID spelling is immutable, including letter case.",
                }
            ]
        )
    if existing:
        prior = get_record(connection, identifier)
        if (prior.get("field_type"), prior.get("vector_target_template")) != (
            record.get("field_type", "scalar"),
            record.get("vector_target_template"),
        ) and connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.lob_targets WHERE vector_canonical_id=?", identifier
        ).fetchone()[0]:
            invalid(
                [
                    {
                        "row": 1,
                        "field": "field_type",
                        "message": "Instances exist. Create a new field/version to change this.",
                    }
                ]
            )
    fields = (
        "canonical_name",
        "description",
        "business_definition",
        "domain",
        "data_type",
        "field_type",
        "vector_target_template",
        "negative_keywords_json",
        "example_values_json",
        "active",
        "default_lob_target_id",
    )
    values = [
        record["canonical_name"],
        record["description"],
        record["business_definition"],
        record["domain"],
        record["data_type"],
        record.get("field_type", "scalar"),
        record.get("vector_target_template"),
        json.dumps(record["negative_keywords"], ensure_ascii=True),
        json.dumps(record["example_values"], ensure_ascii=True),
        record["active"],
        record.get("default_lob_target_id"),
    ]
    if existing:
        connection.execute(
            "UPDATE agent_mapper.canonical_columns SET "
            + ",".join(field + "=?" for field in fields)
            + ",updated_at=SYSUTCDATETIME() WHERE canonical_id=?",
            *values,
            identifier,
        )
    else:
        connection.execute(
            "INSERT INTO agent_mapper.canonical_columns (canonical_id,"
            + ",".join(fields)
            + ") VALUES ("
            + ",".join("?" for _ in range(len(fields) + 1))
            + ")",
            identifier,
            *values,
        )
    previous = rows(
        connection,
        "SELECT normalized_alias,alias_type,active FROM agent_mapper.canonical_aliases "
        "WHERE canonical_id=?",
        identifier,
    )
    desired = {
        (alias["normalized_alias"].casefold(), alias["alias_type"])
        for alias in record["alias_records"]
    }
    for alias in previous:
        if (alias["normalized_alias"].casefold(), alias["alias_type"]) not in desired and alias[
            "active"
        ]:
            connection.execute(
                "UPDATE agent_mapper.canonical_aliases SET active=0,updated_at=SYSUTCDATETIME() "
                "WHERE canonical_id=? AND normalized_alias=? AND alias_type=?",
                identifier,
                alias["normalized_alias"],
                alias["alias_type"],
            )
    for alias in record["alias_records"]:
        params = (identifier, alias["normalized_alias"], alias["alias_type"])
        if any(
            (x["normalized_alias"].casefold(), x["alias_type"])
            == (alias["normalized_alias"].casefold(), alias["alias_type"])
            for x in previous
        ):
            connection.execute(
                "UPDATE agent_mapper.canonical_aliases SET "
                "alias_text=?,active=?,updated_at=SYSUTCDATETIME() "
                "WHERE canonical_id=? AND normalized_alias=? AND alias_type=?",
                alias["alias_text"],
                alias["active"],
                *params,
            )
        else:
            connection.execute(
                "INSERT INTO agent_mapper.canonical_aliases "
                "(alias_id,canonical_id,normalized_alias,alias_type,alias_text,active) "
                "VALUES (?,?,?,?,?,?)",
                str(uuid4()),
                *params,
                alias["alias_text"],
                alias["active"],
            )
    connection.execute(
        "UPDATE agent_mapper.canonical_lob_applicability SET "
        "active=0,updated_at=SYSUTCDATETIME() WHERE canonical_id=? AND active=1",
        identifier,
    )
    for target in record["valid_lob_target_ids"]:
        connection.execute(
            "IF EXISTS(SELECT 1 FROM agent_mapper.canonical_lob_applicability WHERE "
            "canonical_id=? AND lob_target_id=?) "
            "UPDATE agent_mapper.canonical_lob_applicability SET "
            "active=1,updated_at=SYSUTCDATETIME() WHERE canonical_id=? AND lob_target_id=? "
            "ELSE INSERT INTO "
            "agent_mapper.canonical_lob_applicability(canonical_id,lob_target_id) VALUES (?,?)",
            identifier,
            target,
            identifier,
            target,
            identifier,
            target,
        )


def apply_lob(connection, record):
    identifier = record["lob_target_id"]
    validate_frozen_mapping(record, "lob")
    if connection.execute(
        "SELECT COUNT(*) FROM agent_mapper.lob_targets WHERE lob_target_id=? "
        "AND vector_canonical_id IS NOT NULL",
        identifier,
    ).fetchone()[0]:
        invalid(
            [
                {
                    "row": 1,
                    "field": "lob_target_id",
                    "message": "Generated vector targets cannot be edited directly.",
                }
            ]
        )
    previous = rows(
        connection,
        "SELECT lob_target_id FROM agent_mapper.lob_targets WHERE lob_target_id=?",
        identifier,
    )
    if previous and previous[0]["lob_target_id"] != identifier:
        invalid([{"row": 1, "field": "lob_target_id", "message": "ID spelling is immutable."}])
    fields = ("lob_target_name", "lob", "entity", "state", "active")
    values = [
        record[field] or None if field in ("entity", "state") else record[field] for field in fields
    ]
    if previous:
        connection.execute(
            "UPDATE agent_mapper.lob_targets SET "
            + ",".join(field + "=?" for field in fields)
            + ",updated_at=SYSUTCDATETIME() WHERE lob_target_id=?",
            *values,
            identifier,
        )
    else:
        connection.execute(
            "INSERT INTO agent_mapper.lob_targets(lob_target_id,"
            + ",".join(fields)
            + ") VALUES (?,?,?,?,?,?)",
            identifier,
            *values,
        )


def check_scoped_ids(records, key, previous_rows, scoped_ids):
    existing_ids = {row[key].casefold() for row in previous_rows}
    if any(
        record[key].casefold() in existing_ids and record[key] not in scoped_ids
        for record in records
    ):
        raise HTTPException(409, "An existing ID belongs to a different catalogue. Use a new ID.")


def save_lob_target(connection, record, schema, scoped_ids):
    if schema:
        if record["lob"].casefold() != schema["source_lob"].casefold():
            raise HTTPException(422, f"Enter {schema['source_lob']} for this output format.")
        if connection.execute(
            "SELECT 1 FROM agent_mapper.lob_targets WHERE output_schema_id=? "
            "AND lob_target_name=? AND lob_target_id<>?",
            schema["output_schema_id"],
            record["lob_target_name"],
            record["lob_target_id"],
        ).fetchone():
            raise HTTPException(409, "This LOB target name already exists in the output format.")
        record = {**record, "lob": schema["source_lob"]}
    apply_lob(connection, record)
    if schema and record["lob_target_id"] not in scoped_ids:
        schema_id = schema["output_schema_id"]
        connection.execute(
            "UPDATE agent_mapper.lob_targets SET output_schema_id=?,ordinal_position="
            "(SELECT COALESCE(MAX(ordinal_position),0)+1 FROM agent_mapper.lob_targets "
            "WHERE output_schema_id=?) WHERE lob_target_id=?",
            schema_id,
            schema_id,
            record["lob_target_id"],
        )


def save_records(
    connection,
    records,
    kind="canonical",
    create_only=False,
    summary="Catalogue import",
    import_operation=False,
    output_schema_id=None,
    *,
    lob_records=(),
):
    try:
        lock_catalogue(connection)
        old_version = current_version(connection)
        previous_rows = (
            list_canonicals(connection) if kind == "canonical" else list_lobs(connection)
        )
        key = "canonical_id" if kind == "canonical" else "lob_target_id"
        schema = None
        scoped_ids = set()
        if output_schema_id:
            from app.output_schema.catalogue import schema_details

            schema = schema_details(connection, output_schema_id)
            if not schema["active"]:
                raise HTTPException(
                    409, "The active output version changed. Refresh Standard Columns."
                )
            scoped_rows = (
                list_canonicals(connection, output_schema_id=output_schema_id)
                if kind == "canonical"
                else list_lobs(connection, output_schema_id=output_schema_id)
            )
            scoped_ids = {row[key] for row in scoped_rows}
            check_scoped_ids(records, key, previous_rows, scoped_ids)
        if lob_records:
            # Resolve new defaults against the imported targets in the same transaction.
            previous_lobs = list_lobs(connection)
            if create_only:
                existing_ids = {row["lob_target_id"].casefold() for row in previous_lobs}
                if any(
                    target["lob_target_id"].casefold() in existing_ids for target in lob_records
                ):
                    raise HTTPException(409, "This LOB target ID already exists. Enter a new ID.")
            scoped_lob_ids = {
                row["lob_target_id"]
                for row in previous_lobs
                if row["output_schema_id"] == output_schema_id
            }
            if schema:
                check_scoped_ids(lob_records, "lob_target_id", previous_lobs, scoped_lob_ids)
            for target in lob_records:
                save_lob_target(connection, target, schema, scoped_lob_ids)
        errors = []
        if kind == "canonical":
            target_rows = list_lobs(connection)
            targets = {item["lob_target_id"] for item in target_rows}
            active_targets = {item["lob_target_id"] for item in target_rows if item["active"]}
            scope_targets = {
                target["lob_target_id"]
                for target in target_rows
                if target["output_schema_id"] == output_schema_id
            }
            for row, record in enumerate(records, 1):
                if "default_lob_target_id" not in record:
                    prior = next(
                        (
                            item
                            for item in previous_rows
                            if item["canonical_id"] == record["canonical_id"]
                        ),
                        {},
                    )
                    allowed = record["valid_lob_target_ids"]
                    record["default_lob_target_id"] = prior.get("default_lob_target_id") or (
                        allowed[0] if len(allowed) == 1 and allowed[0] in active_targets else None
                    )
                if "field_type" not in record:
                    record["field_type"] = next(
                        (
                            p.get("field_type", "scalar")
                            for p in previous_rows
                            if p["canonical_id"] == record["canonical_id"]
                        ),
                        "scalar",
                    )
                default = record.get("default_lob_target_id")
                if schema:
                    if (
                        default not in scope_targets
                        or set(record["valid_lob_target_ids"]) - scope_targets
                    ):
                        invalid(
                            [
                                {
                                    "row": row,
                                    "field": "default_lob_target_id",
                                    "message": "Choose targets from the active output version.",
                                }
                            ]
                        )
                    if not record["valid_lob_target_ids"]:
                        record["valid_lob_target_ids"] = [default]
                if record.get("field_type") == "vector" and not any(
                    t["lob_target_id"] == default
                    and t["active"]
                    and t["lob_target_name"] == record.get("vector_target_template")
                    for t in target_rows
                ):
                    errors.append(
                        {
                            "row": row,
                            "field": "default_lob_target_id",
                            "message": "Vector default must match its active wildcard template.",
                        }
                    )
                if default and (
                    default not in targets
                    or (
                        record["valid_lob_target_ids"]
                        and default not in record["valid_lob_target_ids"]
                    )
                ):
                    errors.append(
                        {
                            "row": row,
                            "field": "default_lob_target_id",
                            "message": "Default target must be a configured allowed target.",
                        }
                    )
                for target in record["valid_lob_target_ids"]:
                    if target not in targets:
                        errors.append(
                            {
                                "row": row,
                                "field": "valid_lob_target_ids",
                                "message": f"Unknown lob_target_id {target}.",
                            }
                        )
        if errors:
            invalid(errors)
        previous = {row[key]: row for row in previous_rows}
        for record in records:
            if create_only:
                try:
                    get_record(connection, record[key], kind)
                except HTTPException as error:
                    if error.status_code != 404:
                        raise
                else:
                    raise HTTPException(409, "This ID already exists. Open it to edit.")
            if kind == "canonical":
                apply_canonical(connection, record)
            else:
                save_lob_target(connection, record, schema, scoped_ids)
        version = create_version(connection, summary)
        identifiers = {record[key] for record in records}
        persisted = list_canonicals(connection) if kind == "canonical" else list_lobs(connection)
        result = {
            "version": version,
            "records": [record for record in persisted if record[key] in identifiers],
        }
        if lob_records:
            lob_ids = {record["lob_target_id"] for record in lob_records}
            result["lob_targets"] = [
                target for target in target_rows if target["lob_target_id"] in lob_ids
            ]
        if version["catalogue_version_id"] != old_version["catalogue_version_id"]:
            from app.db.audit import append_event
            from app.services.audit import configuration_events

            operation = str(uuid4())
            events = [
                event
                for row in result["records"]
                for event in configuration_events(previous.get(row[key]), row, kind)
            ]
            if import_operation:
                append_event(
                    connection,
                    operation,
                    "catalogue",
                    version["catalogue_version_id"],
                    "catalogue_imported",
                    metadata={
                        "canonical_inserted": sum(
                            row[key] not in previous for row in result["records"]
                        ),
                        "canonical_updated": sum(
                            event[0] == "canonical_column" and event[3] is not None
                            for event in events
                        ),
                        "aliases_changed": sum(event[0] == "canonical_alias" for event in events),
                        "row_count": len(records) + len(lob_records),
                        **({"lob_row_count": len(lob_records)} if lob_records else {}),
                    },
                    catalogue_version_id=version["catalogue_version_id"],
                    actor_type="import",
                    actor_id=None,
                )
            else:
                if lob_records:
                    events.extend(
                        event
                        for target in result["lob_targets"]
                        for event in configuration_events(None, target, "lob")
                    )
                for entity, identifier, event, before, after in events:
                    append_event(
                        connection,
                        operation,
                        entity,
                        identifier,
                        event,
                        before,
                        after,
                        catalogue_version_id=version["catalogue_version_id"],
                    )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def validate_frozen_mapping(record, kind):
    key = "canonical_id" if kind == "canonical" else "lob_target_id"
    if not record[key].startswith("medicaid.v1."):
        return
    from app.output_schema.catalogue import load_manifest

    expected = next((item for item in load_manifest() if item[key] == record[key]), None)
    valid = expected is not None
    if valid and kind == "canonical":
        valid = (
            record.get("field_type", "scalar") == "scalar"
            and record.get("vector_target_template") is None
            and record["canonical_name"] == expected["standardized_col_name"]
            and record["data_type"] == expected["data_type"]
            and record["default_lob_target_id"] == expected["lob_target_id"]
            and record["valid_lob_target_ids"] == [expected["lob_target_id"]]
        )
    elif valid:
        valid = record["lob_target_name"] == expected["lob_target"] and record["lob"] == "MEDICAID"
    if not valid:
        invalid(
            [
                {
                    "row": 1,
                    "field": key,
                    "message": (
                        "Frozen Medicaid V1 mappings require a new schema version for "
                        "structural changes."
                    ),
                }
            ]
        )

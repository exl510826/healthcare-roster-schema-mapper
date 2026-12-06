import json
from uuid import UUID

from fastapi import HTTPException

from app.db.catalogue import rows

JOINS = """FROM agent_mapper.mapping_decisions d
    JOIN agent_mapper.source_headers h ON h.source_header_id=d.source_header_id
    JOIN agent_mapper.source_sheets s ON s.source_sheet_id=h.source_sheet_id
    JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
    LEFT JOIN agent_mapper.catalogue_versions v ON v.catalogue_version_id=d.catalogue_version_id
    LEFT JOIN agent_mapper.canonical_columns c ON c.canonical_id=d.standardized_col_id
    LEFT JOIN agent_mapper.lob_targets l ON l.lob_target_id=d.lob_target_id"""
CORE_JOINS = JOINS.split("    LEFT JOIN agent_mapper.catalogue_versions", 1)[0]


def where_history(filters):
    conditions = [] if filters.get("include_archived") else ["f.archived=0"]
    parameters = []
    for key, column in [
        ("raw_header", "h.raw_header"),
        ("filename", "f.original_filename"),
        ("sheet", "s.sheet_name"),
    ]:
        if filters.get(key):
            conditions.append(f"CHARINDEX(?,{column})>0")
            parameters.append(filters[key])
    if filters.get("roster_id"):
        conditions.append("CHARINDEX(LOWER(?),LOWER(f.roster_id))>0")
        parameters.append(filters["roster_id"])
    for key, column in [
        ("status", "d.status"),
        ("canonical_id", "d.standardized_col_id"),
        ("lob_target_id", "d.lob_target_id"),
        ("catalogue_version_id", "d.catalogue_version_id"),
    ]:
        if filters.get(key):
            conditions.append(column + "=?")
            parameters.append(str(filters[key]))
    if filters.get("start_date"):
        conditions.append("d.updated_at>=?")
        parameters.append(filters["start_date"])
    if filters.get("end_date"):
        conditions.append("d.updated_at<DATEADD(day,1,CAST(? AS date))")
        parameters.append(filters["end_date"])
    return " WHERE " + " AND ".join(conditions) if conditions else "", parameters


def normalize_record(record):
    uuid_fields = {
        "mapping_decision_id",
        "source_header_id",
        "source_file_id",
        "source_sheet_id",
        "catalogue_version_id",
        "audit_event_id",
        "operation_id",
    }
    return {
        key: str(value).lower()
        if value is not None and (isinstance(value, UUID) or key in uuid_fields)
        else value
        for key, value in record.items()
    }


def hydrate_mapping(record, snapshots):
    record = normalize_record(record)
    snapshot = snapshots.get(record["catalogue_version_id"], {})
    for collection, key, name in [
        ("canonical_columns", "standardized_col_id", "canonical_name"),
        ("lob_targets", "lob_target_id", "lob_target_name"),
    ]:
        id_key = "canonical_id" if collection == "canonical_columns" else "lob_target_id"
        found = next(
            (item for item in snapshot.get(collection, []) if item[id_key] == record[key]), None
        )
        target = "standardized_col_name" if collection == "canonical_columns" else "lob_target_name"
        if found:
            record[target] = found[name]
        elif not record.get(target):
            record[target] = record.get(key)
    if record["status"] == "no_mapping":
        record["standardized_col_name"] = "NO_VALID_MAPPING"
    return record


def mapping_rows(connection, where, parameters, suffix=""):
    records = rows(
        connection,
        """SELECT d.*,
        h.raw_header,h.normalized_header,h.column_index,h.column_letter,h.extraction_revision,
        h.active AS source_header_active,h.superseded_at,s.sheet_name,s.source_sheet_id,
        f.source_file_id,f.original_filename,f.roster_id,
        v.version_number AS catalogue_version_number,
        c.canonical_name AS standardized_col_name,l.lob_target_name """
        + JOINS
        + where
        + suffix
        + " OPTION (LOOP JOIN)",
        *parameters,
    )
    snapshots = {}
    for record in records:
        identifier = str(record["catalogue_version_id"]).lower()
        if identifier not in snapshots:
            found = connection.execute(
                "SELECT snapshot_json FROM agent_mapper.catalogue_versions "
                "WHERE catalogue_version_id=?",
                identifier,
            ).fetchone()
            snapshots[identifier] = json.loads(found[0]) if found else {}
    return [hydrate_mapping(record, snapshots) for record in records]


def list_history(connection, filters, page=1, page_size=50):
    where, parameters = where_history(filters)
    count_where, count_parameters = where_history({**filters, "status": None})
    counts = {
        status: count
        for status, count in connection.execute(
            "SELECT d.status, COUNT(*) "
            + CORE_JOINS
            + count_where
            + " GROUP BY d.status OPTION (LOOP JOIN)",
            *count_parameters,
        ).fetchall()
    }
    status = filters.get("status")
    total = counts.get(status, 0) if status else sum(counts.values())
    # Page narrow IDs first. Sorting MAX text payloads can exhaust SQL Express query memory.
    identifiers = [
        str(row[0]).lower()
        for row in connection.execute(
            "SELECT d.mapping_decision_id "
            + CORE_JOINS
            + where
            + " ORDER BY d.updated_at DESC,d.mapping_decision_id "
            "OFFSET ? ROWS FETCH NEXT ? ROWS ONLY OPTION (LOOP JOIN)",
            *parameters,
            (page - 1) * page_size,
            page_size,
        ).fetchall()
    ]
    items = (
        mapping_rows(
            connection,
            " WHERE d.mapping_decision_id IN (" + ",".join("?" for _ in identifiers) + ")",
            identifiers,
        )
        if identifiers
        else []
    )
    positions = {identifier: index for index, identifier in enumerate(identifiers)}
    items.sort(key=lambda record: positions[record["mapping_decision_id"]])
    return {
        "items": items,
        "total": total,
        "status_counts": counts,
        "page": page,
        "page_size": page_size,
        "audit_boundary": "Before Phase 5, only baseline/current state is guaranteed. "
        "Audit history is authoritative from Phase 5 onward.",
    }


def mapping_detail(connection, identifier):
    result = mapping_rows(connection, " WHERE d.mapping_decision_id=?", [identifier])
    if not result:
        raise HTTPException(404, "Mapping history record was not found.")
    return result[0]


def decode_events(records):
    result = []
    for raw in records:
        record = normalize_record(raw)
        for source, target in [
            ("before_state_json", "before_state"),
            ("after_state_json", "after_state"),
            ("metadata_json", "metadata"),
        ]:
            value = record.pop(source)
            record[target] = json.loads(value) if value else None
        result.append(record)
    return result


def list_events(connection, entity_type="", entity_id="", operation_id="", page=1, page_size=50):
    conditions = []
    parameters = []
    for key, value in [
        ("entity_type", entity_type),
        ("entity_id", entity_id),
        ("operation_id", operation_id),
    ]:
        if value:
            conditions.append(key + "=?")
            parameters.append(value)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    total = connection.execute(
        "SELECT COUNT(*) FROM agent_mapper.audit_events" + where, *parameters
    ).fetchone()[0]
    identifiers = [
        str(row[0]).lower()
        for row in connection.execute(
            "SELECT audit_event_id FROM agent_mapper.audit_events"
            + where
            + " ORDER BY created_at,audit_event_id OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
            *parameters,
            (page - 1) * page_size,
            page_size,
        ).fetchall()
    ]
    # Fetch MAX JSON payloads by primary key. A wide IN-list plan can exhaust
    # this local SQL Express instance's small query workspace even after paging.
    records = [
        record
        for identifier in identifiers
        for record in rows(
            connection,
            "SELECT * FROM agent_mapper.audit_events WHERE audit_event_id=?",
            identifier,
        )
    ]
    positions = {identifier: index for index, identifier in enumerate(identifiers)}
    records.sort(key=lambda record: positions[str(record["audit_event_id"]).lower()])
    return {"items": decode_events(records), "total": total, "page": page, "page_size": page_size}


def export_history(connection, filters):
    where, parameters = where_history(filters)
    identifiers = rows(
        connection,
        "SELECT d.mapping_decision_id " + CORE_JOINS + where + " OPTION (LOOP JOIN)",
        *parameters,
    )
    # Keep MAX audit payloads out of the cross-file semi-join plan, as with paging.
    result = decode_events(
        [
            event
            for identifier in identifiers
            for event in rows(
                connection,
                "SELECT * FROM agent_mapper.audit_events "
                "WHERE entity_type='mapping_decision' AND entity_id=?",
                str(identifier["mapping_decision_id"]).lower(),
            )
        ]
    )
    return sorted(result, key=lambda record: (record["created_at"], record["audit_event_id"]))

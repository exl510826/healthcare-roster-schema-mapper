"""Human-reviewed staging promotion. Runtime resolution never reads staging."""

import hashlib
from uuid import uuid4

from fastapi import HTTPException

from app.db.audit import append_event
from app.db.catalogue import current_version, lock_catalogue, rows, snapshot
from app.db.memory import lock_memory
from app.memory.resolver import usable
from app.normalization.headers import normalize_header


def normalize_row(record):
    return {
        key: str(value).lower()
        if value is not None
        and key
        in {
            "tier3_staging_id",
            "tier3_mapping_id",
            "approved_from_staging_id",
            "source_header_id",
            "source_mapping_decision_id",
        }
        else value
        for key, value in record.items()
    }


def validate_staging(payload):
    allowed = {
        "normalized_header",
        "canonical_id",
        "lob_target_id",
        "decision_kind",
        "lob",
        "state",
        "provider_name",
        "reasoning_summary",
        "output_schema_id",
    }
    if set(payload) - allowed:
        raise ValueError(
            "Staging accepts manual mapping fields only; discovery and review metadata are "
            "system-owned."
        )
    result = {field: payload.get(field) for field in allowed}
    for field in allowed - {"decision_kind"}:
        value = result[field]
        limit = (
            2000 if field == "normalized_header" else 500 if field == "reasoning_summary" else 80
        )
        if value is not None and (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > limit
            or any(ord(char) < 32 for char in value)
        ):
            raise ValueError(
                f"{field} must be nonempty text of at most {limit} characters, "
                "or null where optional."
            )
        if isinstance(value, str):
            result[field] = value.strip()
    result["normalized_header"] = normalize_header(result["normalized_header"] or "")
    if not result["normalized_header"] or not result["reasoning_summary"]:
        raise ValueError("Header and reasoning summary are required.")
    kind = result["decision_kind"]
    if kind not in {"mapping", "no_mapping"}:
        raise ValueError("decision_kind must be mapping or no_mapping.")
    if (kind == "mapping" and not (result["canonical_id"] and result["lob_target_id"])) or (
        kind == "no_mapping"
        and (result["canonical_id"] is not None or result["lob_target_id"] is not None)
    ):
        raise ValueError("A mapping needs canonical and LOB IDs; no_mapping requires both null.")
    if (result["state"] and not result["lob"]) or (result["provider_name"] and not result["state"]):
        raise ValueError("Scopes must be global, LOB, LOB+state, or LOB+state+provider.")
    for field in ("lob", "state"):
        if result[field]:
            result[field] = result[field].upper()
    return result


def list_entries(connection, kind, filters, page=1, page_size=50):
    table = "tier3_mapping_staging" if kind == "staging" else "tier3_mapping_registry"
    id_field = "tier3_staging_id" if kind == "staging" else "tier3_mapping_id"
    conditions, parameters = (["archived=0"] if kind == "staging" else []), []
    for field in ("normalized_header", "lob", "state", "provider_name", "canonical_id"):
        if filters.get(field):
            conditions.append(f"CHARINDEX(?,{field})>0")
            parameters.append(filters[field])
    if kind == "staging" and filters.get("review_status"):
        conditions.append("review_status=?")
        parameters.append(filters["review_status"])
    for field, operator in (("start_date", ">="), ("end_date", "<")):
        if filters.get(field):
            conditions.append(
                f"created_at{operator}"
                + ("DATEADD(day,1,CAST(? AS date))" if field == "end_date" else "?")
            )
            parameters.append(filters[field])
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    total = connection.execute(
        f"SELECT COUNT(*) FROM agent_mapper.{table}" + where, *parameters
    ).fetchone()[0]
    ids = rows(
        connection,
        f"SELECT {id_field} FROM agent_mapper.{table}"
        + where
        + f" ORDER BY created_at DESC,{id_field} OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
        *parameters,
        (page - 1) * page_size,
        page_size,
    )
    items = []
    for identifier in ids:
        record = rows(
            connection,
            f"SELECT * FROM agent_mapper.{table} WHERE {id_field}=?",
            identifier[id_field],
        )[0]
        items.append(normalize_row(record))
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def create_staging(connection, payload):
    record = validate_staging(payload)
    try:
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        validate_output_scope(connection, record)
        if not usable({**record, "active": True}, snapshot(connection, include_instances=True)):
            raise ValueError(
                "Canonical/LOB selection is inactive, missing, or contradicts catalogue "
                "applicability."
            )
        identifier = str(uuid4())
        fields = sorted(record)
        connection.execute(
            "INSERT INTO agent_mapper.tier3_mapping_staging (tier3_staging_id,"
            + ",".join(fields)
            + ") VALUES ("
            + ",".join("?" for _ in range(len(fields) + 1))
            + ")",
            identifier,
            *(record[field] for field in fields),
        )
        append_event(
            connection,
            str(uuid4()),
            "tier3_staging",
            identifier,
            "tier3_staging_created",
            after={**record, "review_status": "pending"},
            catalogue_version_id=current_version(connection)["catalogue_version_id"],
        )
        connection.commit()
        return {"tier3_staging_id": identifier, **record, "review_status": "pending"}
    except Exception:
        connection.rollback()
        raise


def review_staging(connection, identifier, action):
    try:
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        found = rows(
            connection,
            "SELECT * FROM agent_mapper.tier3_mapping_staging WITH (UPDLOCK,HOLDLOCK) WHERE"
            " tier3_staging_id=?",
            identifier,
        )
        if not found:
            raise HTTPException(404, "Staging entry was not found.")
        record = normalize_row(found[0])
        if record["review_status"] != "pending":
            raise HTTPException(409, "This staging entry was already reviewed. Reload the list.")
        registry_id = None
        operation = str(uuid4())
        version_id = current_version(connection)["catalogue_version_id"]
        if action == "approve":
            if record.get("discovered_by") == "ai" and record["decision_kind"] == "mapping":
                import json

                from app.db.lob_defaults import defaults_for_catalogue, validate_lob_selection

                provenance = json.loads(record.get("provenance_json") or "{}")
                validate_lob_selection(
                    defaults_for_catalogue(connection),
                    record["canonical_id"],
                    record["lob_target_id"],
                    provenance.get("lob_selection", {}).get("human_override", False),
                )
            validated = validate_staging(
                {
                    key: record[key]
                    for key in (
                        "normalized_header",
                        "canonical_id",
                        "lob_target_id",
                        "decision_kind",
                        "lob",
                        "state",
                        "provider_name",
                        "reasoning_summary",
                        "output_schema_id",
                    )
                }
            )
            validate_output_scope(connection, validated)
            if not usable(
                {**validated, "active": True}, snapshot(connection, include_instances=True)
            ):
                raise ValueError(
                    "Canonical/LOB selection is inactive, missing, or contradicts catalogue"
                    " applicability."
                )
            registry_id = str(uuid4())
            connection.execute(
                """INSERT INTO agent_mapper.tier3_mapping_registry
                (tier3_mapping_id,normalized_header,header_hash,canonical_id,lob_target_id,
                lob,state,provider_name,decision_kind,approved_from_staging_id,output_schema_id,demo_suite)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                registry_id,
                record["normalized_header"],
                hashlib.sha256(record["normalized_header"].encode()).hexdigest(),
                record["canonical_id"],
                record["lob_target_id"],
                record["lob"],
                record["state"],
                record["provider_name"],
                record["decision_kind"],
                identifier,
                record.get("output_schema_id"),
                record.get("demo_suite"),
            )
            append_event(
                connection,
                operation,
                "tier3_registry",
                registry_id,
                "tier3_registry_activated",
                after={"active": True, "approved_from_staging_id": identifier},
                catalogue_version_id=version_id,
            )
        status = "approved" if action == "approve" else "rejected"
        connection.execute(
            "UPDATE agent_mapper.tier3_mapping_staging SET "
            "review_status=?,reviewed_at=SYSUTCDATETIME(),reviewed_by='local_user',updated_at=SYSUTCDATETIME()"
            " WHERE tier3_staging_id=?",
            status,
            identifier,
        )
        append_event(
            connection,
            operation,
            "tier3_staging",
            identifier,
            "tier3_staging_" + status,
            before={"review_status": "pending"},
            after={
                "review_status": status,
                "reviewed_by": "local_user",
                "tier3_mapping_id": registry_id,
            },
            catalogue_version_id=version_id,
        )
        connection.commit()
        return {
            "tier3_staging_id": identifier,
            "review_status": status,
            "tier3_mapping_id": registry_id,
        }
    except Exception:
        connection.rollback()
        raise


def set_registry_active(connection, identifier, active):
    try:
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        found = rows(
            connection,
            "SELECT * FROM agent_mapper.tier3_mapping_registry WHERE tier3_mapping_id=?",
            identifier,
        )
        if not found:
            raise HTTPException(404, "Registry entry was not found.")
        old = found[0]
        if active and not usable(
            {**old, "active": True}, snapshot(connection, include_instances=True)
        ):
            raise ValueError("Registry entry no longer has a usable canonical/LOB selection.")
        if bool(old["active"]) != active:
            connection.execute(
                "UPDATE agent_mapper.tier3_mapping_registry SET "
                "active=?,updated_at=SYSUTCDATETIME() WHERE tier3_mapping_id=?",
                active,
                identifier,
            )
            append_event(
                connection,
                str(uuid4()),
                "tier3_registry",
                identifier,
                "tier3_registry_activated" if active else "tier3_registry_deactivated",
                before={"active": bool(old["active"])},
                after={"active": active},
                catalogue_version_id=current_version(connection)["catalogue_version_id"],
            )
        connection.commit()
        return {"tier3_mapping_id": identifier, "active": active}
    except Exception:
        connection.rollback()
        raise


def validate_output_scope(connection, record):
    identifier = record.get("output_schema_id")
    if not identifier:
        return
    from app.output_schema.catalogue import schema_details

    schema = schema_details(connection, identifier)
    if not schema["active"] or (record.get("lob") and record["lob"] != schema["source_lob"]):
        raise ValueError("The output schema is inactive or contradicts source LOB.")
    if record["decision_kind"] == "mapping" and not any(
        item["output_column_id"] == record["lob_target_id"]
        and item["canonical_id"] == record["canonical_id"]
        and item["active"]
        for item in schema["columns"]
    ):
        raise ValueError("Mapping must belong to the selected output schema.")

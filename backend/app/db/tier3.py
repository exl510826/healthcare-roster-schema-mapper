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
    for field, operator in (("start_date", ">="), ("end_date", "<")):
        if filters.get(field):
            conditions.append(
                f"created_at{operator}"
                + ("DATEADD(day,1,CAST(? AS date))" if field == "end_date" else "?")
            )
            parameters.append(filters[field])
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    status_counts = None
    if kind == "staging":
        status_counts = {
            status: count
            for status, count in connection.execute(
                f"SELECT review_status, COUNT(*) FROM agent_mapper.{table}"
                + where
                + " GROUP BY review_status",
                *parameters,
            ).fetchall()
        }
        if review_status := filters.get("review_status"):
            where += " AND review_status=?"
            parameters.append(review_status)
            total = status_counts.get(review_status, 0)
        else:
            total = sum(status_counts.values())
    else:
        total = connection.execute(
            f"SELECT COUNT(*) FROM agent_mapper.{table}" + where, *parameters
        ).fetchone()[0]
    registry_link = (
        ", (SELECT r.tier3_mapping_id FROM agent_mapper.tier3_mapping_registry r "
        "WHERE r.approved_from_staging_id=s.tier3_staging_id) AS tier3_mapping_id"
        if kind == "staging"
        else ""
    )
    items = rows(
        connection,
        f"SELECT s.*{registry_link} FROM agent_mapper.{table} s"
        + where
        + f" ORDER BY created_at DESC,{id_field} OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
        *parameters,
        (page - 1) * page_size,
        page_size,
    )
    return {
        "items": [normalize_row(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        **({"status_counts": status_counts} if status_counts is not None else {}),
    }


def staging_export_rows(connection):
    return connection.execute("""
        SELECT s.tier3_staging_id,s.normalized_header,s.review_status,s.decision_kind,
            s.output_schema_id,s.canonical_id,c.canonical_name,s.lob_target_id,t.lob_target_name,
            s.lob,s.state,s.provider_name,s.discovered_by,s.decision_source,s.reasoning_summary,
            s.model_name,s.model_version,s.model_confidence,s.jev_model,s.jev_probability,
            s.candidate_rank,s.occurrence_count,s.source_header_id,s.source_mapping_decision_id,
            s.first_seen_at,s.last_seen_at,s.created_at,s.updated_at,s.reviewed_at,s.reviewed_by
        FROM agent_mapper.tier3_mapping_staging s
        LEFT JOIN agent_mapper.canonical_columns c ON c.canonical_id=s.canonical_id
        LEFT JOIN agent_mapper.lob_targets t ON t.lob_target_id=s.lob_target_id
        WHERE s.archived=0
        ORDER BY s.created_at DESC,s.tier3_staging_id
    """)


def create_staging(connection, payload):
    record = validate_staging(payload)
    try:
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        if record["lob_target_id"] and not record["output_schema_id"]:
            target = connection.execute(
                "SELECT output_schema_id FROM agent_mapper.lob_targets WHERE lob_target_id=?",
                record["lob_target_id"],
            ).fetchone()
            if target:
                record["output_schema_id"] = target[0]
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
            header_hash = hashlib.sha256(record["normalized_header"].encode()).hexdigest()
            if connection.execute(
                "SELECT 1 FROM agent_mapper.tier3_mapping_registry WHERE header_hash=?",
                header_hash,
            ).fetchone():
                raise HTTPException(
                    409,
                    "This header already has a production entry. "
                    "Move that entry back to staging before approving another.",
                )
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
                header_hash,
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


def return_to_staging(connection, identifier):
    try:
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        found = rows(
            connection,
            """SELECT r.* FROM agent_mapper.tier3_mapping_registry r
            JOIN agent_mapper.tier3_mapping_staging s
                ON s.tier3_staging_id=r.approved_from_staging_id
            WHERE r.tier3_mapping_id=? AND s.review_status='approved' AND s.archived=0""",
            identifier,
        )
        if not found:
            raise HTTPException(
                404, "Production entry with an approved staging record was not found."
            )
        registry = normalize_row(found[0])
        staging_id = registry["approved_from_staging_id"]
        connection.execute(
            "DELETE FROM agent_mapper.tier3_mapping_registry WHERE tier3_mapping_id=?", identifier
        )
        connection.execute(
            """UPDATE agent_mapper.tier3_mapping_staging
            SET review_status='pending',reviewed_at=NULL,reviewed_by=NULL,discovery_key=NULL,
                updated_at=SYSUTCDATETIME() WHERE tier3_staging_id=?""",
            staging_id,
        )
        operation = str(uuid4())
        version_id = current_version(connection)["catalogue_version_id"]
        append_event(
            connection,
            operation,
            "tier3_registry",
            identifier,
            "tier3_registry_returned",
            before=registry,
            catalogue_version_id=version_id,
        )
        append_event(
            connection,
            operation,
            "tier3_staging",
            staging_id,
            "tier3_staging_reopened",
            before={"review_status": "approved"},
            after={"review_status": "pending"},
            catalogue_version_id=version_id,
        )
        connection.commit()
        return {"tier3_staging_id": staging_id, "review_status": "pending"}
    except Exception:
        connection.rollback()
        raise


def validate_output_scope(connection, record):
    identifier = record.get("output_schema_id")
    if not identifier:
        return
    from app.output_schema.catalogue import schema_details

    schema = schema_details(connection, identifier)
    if record.get("lob") and record["lob"] != schema["source_lob"]:
        raise ValueError("The output schema and source LOB must match.")
    if (
        record["decision_kind"] == "mapping"
        and not connection.execute(
            "SELECT 1 FROM agent_mapper.lob_targets WHERE output_schema_id=? AND lob_target_id=?",
            identifier,
            record["lob_target_id"],
        ).fetchone()
    ):
        raise ValueError("Mapping must belong to the selected output schema.")

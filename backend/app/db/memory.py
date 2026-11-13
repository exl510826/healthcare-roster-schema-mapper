"""Transactional projection and deterministic resolution over SQL Server memory."""

import hashlib
import json
from uuid import UUID, uuid5

from app.db.catalogue import lock_catalogue, rows, snapshot
from app.db.source_files import get_source_file
from app.db.source_headers import get_source_headers
from app.memory.filename_context import parse_source_filename
from app.memory.fingerprints import build_structure_fingerprint
from app.memory.resolver import resolve_memory_mapping


def lock_memory(connection, mode="Exclusive"):
    connection.execute("SET XACT_ABORT ON;")
    connection.execute(
        """DECLARE @result int;
        EXEC @result=sys.sp_getapplock @Resource=N'agent_mapper_memory',
        @LockMode=?, @LockOwner='Transaction', @LockTimeout=10000;
        IF @result<0 THROW 51007, 'Mapping memory is busy. Please retry.', 1;""",
        mode,
    )


def fingerprint_revision(connection, sheet_id, revision):
    existing = rows(
        connection,
        "SELECT structure_fingerprint_id FROM agent_mapper.structure_fingerprints WHERE "
        "source_sheet_id=? AND extraction_revision=?",
        sheet_id,
        revision,
    )
    if existing:
        return str(existing[0]["structure_fingerprint_id"]).lower()
    headers = rows(
        connection,
        "SELECT column_index,normalized_header FROM agent_mapper.source_headers WHERE "
        "source_sheet_id=? AND extraction_revision=?",
        sheet_id,
        revision,
    )
    if not headers:
        return None
    value = build_structure_fingerprint(headers)
    identifier = str(uuid5(UUID(str(sheet_id)), f"fingerprint:{revision}"))
    connection.execute(
        """INSERT INTO agent_mapper.structure_fingerprints
        (structure_fingerprint_id,source_sheet_id,extraction_revision,exact_structure_hash,
        ordered_headers_json,header_multiset_json,header_count) VALUES (?,?,?,?,?,?,?)""",
        identifier,
        sheet_id,
        revision,
        value["exact_structure_hash"],
        value["ordered_headers_json"],
        value["header_multiset_json"],
        value["header_count"],
    )
    return identifier


def sync_mapping_memory(connection, identifiers=None):
    """No commits: caller owns mapping/audit/projection atomicity and memory lock."""
    keys = (
        identifiers
        if identifiers is not None
        else [
            row[0]
            for row in connection.execute(
                "SELECT mapping_decision_id FROM agent_mapper.mapping_decisions"
            ).fetchall()
        ]
    )
    decisions = [
        record
        for key in keys
        for record in rows(
            connection,
            """SELECT d.mapping_decision_id,d.revision_number,d.source_header_id,
        d.standardized_col_id,d.lob_target_id,d.status,d.reviewed_at,d.catalogue_version_id,
        JSON_VALUE(d.provenance_json,'$.approval_mode') AS approval_mode,
        h.source_sheet_id,h.extraction_revision,h.normalized_header,
        f.lob,f.state,f.roster_id,f.provider_name,f.archived
        FROM agent_mapper.mapping_decisions d
        JOIN agent_mapper.source_headers h ON h.source_header_id=d.source_header_id
        JOIN agent_mapper.source_sheets s ON s.source_sheet_id=h.source_sheet_id
        JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id"""
            + " WHERE d.mapping_decision_id=? OPTION (LOOP JOIN)",
            key,
        )
    ]
    for decision in decisions:
        identifier = str(decision["mapping_decision_id"]).lower()
        # An automatic copy is an approved output, but not a new independent memory observation.
        eligible = (
            decision["status"] in {"approved", "no_mapping"}
            and not decision["archived"]
            and decision["approval_mode"] != "automatic_tier_0"
        )
        # Existing Phase 5 no_mapping rows may have an unknown review timestamp.
        connection.execute(
            "UPDATE agent_mapper.approved_mapping_memory SET active=0, "
            "invalidated_at=SYSUTCDATETIME() WHERE mapping_decision_id=? AND active=1 AND "
            "(mapping_revision_number<>? OR ?=0)",
            identifier,
            decision["revision_number"],
            eligible,
        )
        if not eligible:
            continue
        fingerprint_id = fingerprint_revision(
            connection, decision["source_sheet_id"], decision["extraction_revision"]
        )
        exists = connection.execute(
            "SELECT memory_entry_id FROM agent_mapper.approved_mapping_memory WHERE "
            "mapping_decision_id=? AND mapping_revision_number=?",
            identifier,
            decision["revision_number"],
        ).fetchone()
        if exists:
            connection.execute(
                "UPDATE agent_mapper.approved_mapping_memory SET "
                "active=1,invalidated_at=NULL WHERE memory_entry_id=? AND active=0",
                exists[0],
            )
            continue
        connection.execute(
            """INSERT INTO agent_mapper.approved_mapping_memory
            (memory_entry_id,mapping_decision_id,mapping_revision_number,source_header_id,
            structure_fingerprint_id,normalized_header,header_hash,canonical_id,lob_target_id,
            decision_kind,lob,state,roster_id,provider_name,catalogue_version_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            str(uuid5(UUID(identifier), f"memory:{decision['revision_number']}")),
            identifier,
            decision["revision_number"],
            decision["source_header_id"],
            fingerprint_id,
            decision["normalized_header"],
            hashlib.sha256(decision["normalized_header"].encode()).hexdigest(),
            decision["standardized_col_id"],
            decision["lob_target_id"],
            "no_mapping" if decision["status"] == "no_mapping" else "mapping",
            decision["lob"],
            decision["state"],
            decision["roster_id"],
            decision["provider_name"],
            decision["catalogue_version_id"],
        )
    return {
        "decisions_checked": len(decisions),
        "active_entries": connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.approved_mapping_memory WHERE active=1"
        ).fetchone()[0],
    }


def initialize_memory(connection):
    lock_catalogue(connection, "Shared")
    lock_memory(connection)
    for file in rows(
        connection, "SELECT source_file_id,original_filename FROM agent_mapper.source_files"
    ):
        context = parse_source_filename(file["original_filename"])
        connection.execute(
            "UPDATE agent_mapper.source_files SET "
            "lob=?,state=?,roster_id=?,provider_name=?,source_datetime=?,filename_parse_status=?"
            " WHERE source_file_id=?",
            *(
                context[field]
                for field in (
                    "lob",
                    "state",
                    "roster_id",
                    "provider_name",
                    "source_datetime",
                    "filename_parse_status",
                )
            ),
            file["source_file_id"],
        )
    revisions = rows(
        connection,
        "SELECT source_sheet_id,extraction_revision FROM agent_mapper.source_headers GROUP "
        "BY source_sheet_id,extraction_revision",
    )
    for revision in revisions:
        fingerprint_revision(
            connection, revision["source_sheet_id"], revision["extraction_revision"]
        )
    return sync_mapping_memory(connection)


def load_evidence(connection):
    fingerprints = {}
    keys = connection.execute(
        "SELECT memory_entry_id FROM agent_mapper.approved_mapping_memory WHERE active=1"
    ).fetchall()
    memory = [
        record
        for key in keys
        for record in rows(
            connection,
            """SELECT m.*,h.column_index,f.output_schema_id
        FROM agent_mapper.approved_mapping_memory m
        JOIN agent_mapper.source_headers h ON h.source_header_id=m.source_header_id
        JOIN agent_mapper.source_sheets s ON s.source_sheet_id=h.source_sheet_id
        JOIN agent_mapper.source_files f ON f.source_file_id=s.source_file_id
        WHERE m.memory_entry_id=? AND m.active=1 AND f.archived=0 OPTION (LOOP JOIN)""",
            key[0],
        )
    ]
    for entry in memory:
        for key in ("memory_entry_id", "structure_fingerprint_id", "source_header_id"):
            entry[key] = str(entry[key]).lower()
        fingerprint_id = entry["structure_fingerprint_id"]
        if fingerprint_id not in fingerprints:
            fingerprints[fingerprint_id] = rows(
                connection,
                "SELECT exact_structure_hash,header_multiset_json FROM "
                "agent_mapper.structure_fingerprints WHERE structure_fingerprint_id=?",
                fingerprint_id,
            )[0]
        fingerprint = fingerprints[fingerprint_id]
        entry.update(
            exact_structure_hash=fingerprint["exact_structure_hash"],
            multiset=json.loads(fingerprint["header_multiset_json"]),
            filename_parse_status="parsed"
            if all(entry[field] for field in ("lob", "state", "roster_id", "provider_name"))
            else "invalid_format",
        )
    registry = rows(connection, "SELECT * FROM agent_mapper.tier3_mapping_registry WHERE active=1")
    for entry in registry:
        entry["tier3_mapping_id"] = str(entry["tier3_mapping_id"]).lower()
    return memory, registry, snapshot(connection, include_instances=True)


def resolve_sheet(connection, file_id, sheet_id, threshold):
    from app.db.mapping_decisions import require_sheet

    lock_catalogue(connection, "Shared")
    lock_memory(connection, "Shared")
    require_sheet(connection, file_id, sheet_id)
    headers = get_source_headers(connection, sheet_id)
    context = get_source_file(connection, file_id)
    memory, registry, catalogue = load_evidence(connection)
    schema_id = context.get("output_schema_id")
    memory = [item for item in memory if item.get("output_schema_id") == schema_id]
    registry = [item for item in registry if item.get("output_schema_id") == schema_id]
    return {
        "context": {
            key: context.get(key)
            for key in (
                "lob",
                "state",
                "roster_id",
                "provider_name",
                "source_datetime",
                "filename_parse_status",
                "output_schema_id",
                "output_schema_version",
            )
        },
        **resolve_memory_mapping(
            headers,
            build_structure_fingerprint(headers),
            context,
            memory,
            registry,
            catalogue,
            threshold,
        ),
    }

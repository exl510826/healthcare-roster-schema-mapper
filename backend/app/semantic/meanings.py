"""Versioned business meanings for the shipped Medicaid V1/V2 catalogue."""

import json
from pathlib import Path
from uuid import uuid4

from app.db.audit import append_event
from app.db.catalogue import create_version, lock_catalogue, rows
from app.normalization.headers import normalize_header


def load_meanings():
    return json.loads(
        (Path(__file__).resolve().parents[1] / "data/canonical_meanings_v1.json").read_text(
            encoding="utf-8"
        )
    )["fields"]


def apply_meanings(connection):
    """Explicit migration only; preserve mappings, templates, rules and other aliases."""
    lock_catalogue(connection)
    meanings = load_meanings()
    protected_v2 = set()
    if connection.execute(
        "SELECT 1 FROM agent_mapper.applied_scripts WHERE kind='migration' "
        "AND version='018_medicaid_v2_address_context.sql'"
    ).fetchone():
        from app.output_schema.v2_amendments import address_context_fields

        protected_v2 = {"medicaid.v2." + key for key in address_context_fields()}
    changed = []
    for column in rows(
        connection,
        "SELECT canonical_id,canonical_name FROM agent_mapper.canonical_columns",
    ):
        identifier, name = column["canonical_id"], column["canonical_name"]
        if identifier in protected_v2:
            continue
        if name not in meanings or identifier not in {
            "medicaid.v1." + name.lower(),
            "medicaid.v2." + name.lower(),
        }:
            continue
        meaning = meanings[name]
        connection.execute(
            "UPDATE agent_mapper.canonical_columns SET description=?,business_definition=?,"
            "updated_at=SYSUTCDATETIME() WHERE canonical_id=?",
            meaning["definition"],
            meaning["definition"],
            identifier,
        )
        for alias in meaning["aliases"]:
            normalized = normalize_header(alias)
            connection.execute(
                "IF EXISTS (SELECT 1 FROM agent_mapper.canonical_aliases "
                "WHERE canonical_id=? AND normalized_alias=? AND alias_type='alias') "
                "UPDATE agent_mapper.canonical_aliases SET active=1,updated_at=SYSUTCDATETIME() "
                "WHERE canonical_id=? AND normalized_alias=? AND alias_type='alias' "
                "ELSE INSERT INTO agent_mapper.canonical_aliases "
                "(alias_id,canonical_id,normalized_alias,alias_type,alias_text,active) "
                "VALUES (?,?,?,'alias',?,1)",
                identifier,
                normalized,
                identifier,
                normalized,
                str(uuid4()),
                identifier,
                normalized,
                alias,
            )
        changed.append(identifier)
    version = create_version(connection, "Clearer business meanings for hybrid retrieval v1")
    append_event(
        connection,
        str(uuid4()),
        "catalogue",
        version["catalogue_version_id"],
        "catalogue_imported",
        metadata={"source": "016_hybrid_retrieval", "canonical_ids": changed},
        catalogue_version_id=version["catalogue_version_id"],
        actor_type="system",
    )
    return version

"""SELECT-only snapshot: catalogue and vectors, never uploaded records or test data."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.config import load_settings
from app.db.catalogue import current_version, rows
from app.db.connection import open_connection
from app.output_schema.catalogue import scope_catalogue
from app.semantic.config import load_semantic_settings
from app.semantic.documents import build_canonical_document, content_hash
from app.semantic.index import load_index


def take_snapshot(destination):
    semantic = load_semantic_settings()
    with open_connection({**load_settings(), "timeout": 15}) as connection:
        database = connection.execute("SELECT DB_NAME()").fetchone()[0]
        version = current_version(connection)
        index, vectors, columns = load_index(connection, semantic)
        if index is None:
            raise ValueError("A compatible ready index is required for a fair baseline.")
        targets = rows(
            connection,
            "SELECT lob_target_id,output_schema_id,active FROM "
            "agent_mapper.lob_targets WHERE active=1",
        )
        scopes = {}
        for schema in ("MEDICAID_PROVIDER_DEMOGRAPHICS_V1", "MEDICAID_PROVIDER_DEMOGRAPHICS_V2"):
            scoped, _ = scope_catalogue(connection, schema, columns, targets)
            scopes[schema] = sorted(item["canonical_id"] for item in scoped)
        stored_hashes = {
            item["canonical_id"]: item["content_hash"]
            for item in rows(
                connection,
                "SELECT canonical_id,content_hash FROM "
                "agent_mapper.canonical_embeddings WHERE semantic_index_version_id=?",
                index["semantic_index_version_id"],
            )
        }
        mismatched = [
            item["canonical_id"]
            for item in columns
            if content_hash(build_canonical_document(item)) != stored_hashes[item["canonical_id"]]
        ]
        if mismatched:
            raise ValueError(
                "Stored vector documents differ from current catalogue: " + str(mismatched)
            )
        count = connection.execute(
            "SELECT COUNT_BIG(*) FROM agent_mapper.mapping_decisions"
        ).fetchone()[0]
    safe_columns = [
        {
            key: item.get(key)
            for key in (
                "canonical_id",
                "canonical_name",
                "description",
                "business_definition",
                "domain",
                "data_type",
                "aliases",
                "abbreviations",
                "field_type",
            )
        }
        for item in columns
    ]
    payload = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "database": database,
        "catalogue_version": version,
        "index": index,
        "settings": semantic,
        "scopes": scopes,
        "columns": safe_columns,
        "vectors": [
            {"canonical_id": item["canonical_id"], "vector": item["vector"].tolist()}
            for item in vectors
        ],
        "checks": {
            "document_hash_mismatches": mismatched,
            "mapping_decisions_count": count,
            "database_write_statements": 0,
        },
    }
    encoded = json.dumps(payload, default=str, sort_keys=True).encode()
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    Path(destination).write_bytes(encoded)
    print(
        json.dumps(
            {
                "snapshot": destination,
                "sha256": hashlib.sha256(encoded).hexdigest(),
                "columns": len(columns),
                "scope_counts": {k: len(v) for k, v in scopes.items()},
                "index_id": index["semantic_index_version_id"],
                "database_writes": 0,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    take_snapshot(parser.parse_args().output)

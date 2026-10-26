"""Versioned SQL Server embeddings. Model work occurs without catalogue/mapping locks."""

import json
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException

from app.db.catalogue import current_version, list_canonicals, lock_catalogue, rows
from app.semantic import embeddings
from app.semantic.config import (
    DOCUMENT_VERSION,
    INSTRUCTION_VERSION,
    RETRIEVAL_VERSION,
    RETRIEVAL_WINDOW,
    RRF_CONSTANT,
)
from app.semantic.documents import build_canonical_document, content_hash
from app.semantic.similarity import deserialize_vector, serialize_vector


def normalize_index(record):
    return {
        **record,
        **{
            key: str(record[key]).lower()
            for key in ("semantic_index_version_id", "catalogue_version_id")
        },
    }


def compatible(index, settings):
    return all(
        index[key] == value
        for key, value in {
            "embedding_model_name": settings["model"],
            "embedding_model_revision": settings["revision"],
            "embedding_dimension": settings["dimension"],
            "document_template_version": DOCUMENT_VERSION,
            "query_instruction_version": INSTRUCTION_VERSION,
        }.items()
    )


def current_index(connection, settings):
    version = current_version(connection)
    records = rows(
        connection,
        "SELECT * FROM agent_mapper.semantic_index_versions WHERE catalogue_version_id=?",
        version["catalogue_version_id"],
    )
    valid = [normalize_index(record) for record in records if compatible(record, settings)]
    valid.sort(
        key=lambda item: (
            item["status"] == "ready",
            item["created_at"],
            item["semantic_index_version_id"],
        ),
        reverse=True,
    )
    return version, valid[0] if valid else None


def index_status(connection, settings):
    version, index = current_index(connection, settings)
    if index is None:
        latest = rows(connection, "SELECT * FROM agent_mapper.semantic_index_versions")
        latest.sort(
            key=lambda item: (item["created_at"], str(item["semantic_index_version_id"])),
            reverse=True,
        )
        index = normalize_index(latest[0]) if latest else None
        state = "stale" if index else "failed"
    else:
        state = index["status"]
    if index:
        index["catalogue_version_number"] = connection.execute(
            "SELECT version_number FROM agent_mapper.catalogue_versions WHERE "
            "catalogue_version_id=?",
            index["catalogue_version_id"],
        ).fetchone()[0]
    return {
        "status": state,
        "catalogue_version_id": version["catalogue_version_id"],
        "catalogue_version_number": version["version_number"],
        "index": index,
        "embedding_model_name": settings["model"],
        "embedding_model_revision": settings["revision"],
        "embedding_dimension": settings["dimension"],
        "top_k": settings["top_k"],
        "retrieval_method": RETRIEVAL_VERSION,
        "retrieval_window": RETRIEVAL_WINDOW,
        "rrf_constant": RRF_CONSTANT,
        "query_mode": "header_only",
        "message": index.get("status_detail")
        if index
        else "Rebuild the semantic index to enable candidates.",
    }


def load_index(connection, settings):
    version, index = current_index(connection, settings)
    if not index or index["status"] != "ready":
        return None, [], []
    records = rows(
        connection,
        "SELECT canonical_id,embedding_vector,embedding_dimension,embedding_dtype FROM "
        "agent_mapper.canonical_embeddings WHERE semantic_index_version_id=?",
        index["semantic_index_version_id"],
    )
    vectors = [
        {
            "canonical_id": record["canonical_id"],
            "vector": deserialize_vector(bytes(record["embedding_vector"]), settings["dimension"]),
        }
        for record in records
        if record["embedding_dimension"] == settings["dimension"]
        and record["embedding_dtype"] == "float32"
    ]
    columns = list_canonicals(connection, active="true")
    if len(vectors) != index["canonical_count"] or {item["canonical_id"] for item in vectors} != {
        item["canonical_id"] for item in columns
    }:
        return None, [], []
    return index, vectors, columns


def rebuild_index(connection_factory, settings, embed=None):
    embed = embed or embeddings.embed_texts
    # Session lock spans committed build-state publication and model invocation.
    with connection_factory() as connection:
        lock = connection.execute("""DECLARE @result int;
            EXEC @result=sys.sp_getapplock @Resource=N'agent_mapper_semantic_build',
            @LockMode='Exclusive',@LockOwner='Session',@LockTimeout=0;
            SELECT @result;""").fetchone()[0]
        if lock < 0:
            raise HTTPException(409, "A semantic index rebuild is already running.")
        identifier = None
        try:
            lock_catalogue(connection, "Shared")
            version = current_version(connection)
            columns = list_canonicals(connection, active="true")
            documents = [
                (column["canonical_id"], build_canonical_document(column)) for column in columns
            ]
            signature = {
                "catalogue_version_id": version["catalogue_version_id"],
                "model": settings["model"],
                "revision": settings["revision"],
                "dimension": settings["dimension"],
                "document_template_version": DOCUMENT_VERSION,
                "query_instruction_version": INSTRUCTION_VERSION,
                "documents": [(key, content_hash(document)) for key, document in documents],
            }
            digest = content_hash(json.dumps(signature, sort_keys=True, separators=(",", ":")))
            existing = rows(
                connection,
                "SELECT * FROM agent_mapper.semantic_index_versions WHERE index_hash=? AND "
                "status='ready'",
                digest,
            )
            if existing:
                connection.commit()
                return {**normalize_index(existing[0]), "reused": True}
            identifier = str(uuid4())
            connection.execute(
                "UPDATE agent_mapper.semantic_index_versions SET "
                "status='failed',status_detail='Interrupted build; retry started.' WHERE "
                "status='building'"
            )
            connection.execute(
                """INSERT INTO agent_mapper.semantic_index_versions
                (semantic_index_version_id,catalogue_version_id,embedding_model_name,
                embedding_model_revision,embedding_dimension,document_template_version,
                query_instruction_version,status,index_hash) VALUES (?,?,?,?,?,?,?,'building',?)""",
                identifier,
                version["catalogue_version_id"],
                settings["model"],
                settings["revision"],
                settings["dimension"],
                DOCUMENT_VERSION,
                INSTRUCTION_VERSION,
                digest,
            )
            connection.commit()
            try:
                vectors = []
                for offset in range(0, len(documents), 16):
                    batch = [document for _, document in documents[offset : offset + 16]]
                    values = embed(batch, settings)
                    if len(values) != len(batch):
                        raise ValueError("Invalid embedding count.")
                    vectors.extend(
                        serialize_vector(value, settings["dimension"]) for value in values
                    )
            except Exception:
                connection.rollback()
                connection.execute(
                    "UPDATE agent_mapper.semantic_index_versions SET "
                    "status='failed',status_detail=?,completed_at=SYSUTCDATETIME() WHERE "
                    "semantic_index_version_id=?",
                    embeddings.UNAVAILABLE,
                    identifier,
                )
                connection.commit()
                return {
                    "status": "failed",
                    "semantic_index_version_id": identifier,
                    "message": embeddings.UNAVAILABLE,
                }
            lock_catalogue(connection, "Shared")
            if (
                current_version(connection)["catalogue_version_id"]
                != version["catalogue_version_id"]
            ):
                connection.execute(
                    "UPDATE agent_mapper.semantic_index_versions SET "
                    "status='stale',status_detail='Catalogue changed during "
                    "rebuild.',completed_at=SYSUTCDATETIME() WHERE "
                    "semantic_index_version_id=?",
                    identifier,
                )
            else:
                for (canonical, document), vector in zip(documents, vectors, strict=True):
                    connection.execute(
                        """INSERT INTO agent_mapper.canonical_embeddings
                        (canonical_embedding_id,semantic_index_version_id,canonical_id,content_hash,
                        embedding_vector,embedding_dimension,embedding_dtype)
                        VALUES (?,?,?,?,?,?,'float32')""",
                        str(uuid5(UUID(identifier), canonical)),
                        identifier,
                        canonical,
                        content_hash(document),
                        vector,
                        settings["dimension"],
                    )
                connection.execute(
                    "UPDATE agent_mapper.semantic_index_versions SET "
                    "status='ready',canonical_count=?,completed_at=SYSUTCDATETIME(),status_detail=NULL"
                    " WHERE semantic_index_version_id=?",
                    len(documents),
                    identifier,
                )
            connection.commit()
            return normalize_index(
                rows(
                    connection,
                    "SELECT * FROM agent_mapper.semantic_index_versions WHERE "
                    "semantic_index_version_id=?",
                    identifier,
                )[0]
            )
        except Exception:
            connection.rollback()
            if identifier:
                connection.execute(
                    "UPDATE agent_mapper.semantic_index_versions SET "
                    "status='failed',status_detail='Index persistence failed; retry "
                    "rebuild.',completed_at=SYSUTCDATETIME() WHERE "
                    "semantic_index_version_id=?",
                    identifier,
                )
                connection.commit()
            raise
        finally:
            connection.execute(
                "EXEC sys.sp_releaseapplock "
                "@Resource=N'agent_mapper_semantic_build',@LockOwner='Session'"
            )
            connection.commit()

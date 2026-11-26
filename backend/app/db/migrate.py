"""Transactional, forward-only SQL scripts. Run explicitly; never during API startup."""

import argparse
import hashlib
import logging
import re
from pathlib import Path

import pyodbc

from app.config import load_settings
from app.db.connection import open_connection
from app.db.diagnostics import log_database_error

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT_NAME = re.compile(r"^\d{3,}_[a-z0-9_]+\.sql$")


def load_scripts(directory: Path) -> list[tuple[str, str, str]]:
    scripts = []
    versions = set()
    for path in sorted(directory.glob("*.sql")):
        if not SCRIPT_NAME.fullmatch(path.name):
            raise ValueError(f"Invalid SQL script name: {path.name}")
        version = int(path.name.split("_", 1)[0])
        if version in versions:
            raise ValueError(f"Duplicate SQL version: {version}")
        versions.add(version)
        # Normalized newlines make checksums stable across Windows/Git checkouts.
        sql = path.read_text(encoding="utf-8-sig")
        if re.search(r"^\s*GO\s*(?:--.*)?$", sql, re.IGNORECASE | re.MULTILINE):
            raise ValueError(f"GO is not supported in {path.name}; use executable T-SQL batches.")
        scripts.append((path.name, hashlib.sha256(sql.encode()).hexdigest(), sql))
    return sorted(scripts, key=lambda script: int(script[0].split("_", 1)[0]))


def apply_scripts(connection, directory: Path, kind: str) -> list[str]:
    if kind not in {"migration", "seed"}:
        raise ValueError("Script kind must be migration or seed.")
    scripts = load_scripts(directory)
    cursor = connection.cursor()
    try:
        # pyodbc's default manual-commit mode already opens a transaction.
        # Starting another would leave a nested transaction uncommitted on close.
        cursor.execute("SET NOCOUNT ON; SET XACT_ABORT ON; IF @@TRANCOUNT = 0 BEGIN TRANSACTION;")
        # Serializes concurrent migration/seed invocations in this database.
        cursor.execute("""
            DECLARE @result int;
            EXEC @result = sys.sp_getapplock
                @Resource = N'agent_mapper_schema', @LockMode = 'Exclusive',
                @LockOwner = 'Transaction', @LockTimeout = 10000;
            IF @result < 0 THROW 51000, 'Could not acquire Agent-Mapper migration lock.', 1;
        """)
        if kind == "seed":
            cursor.execute("""
                IF OBJECT_ID(N'agent_mapper.canonical_columns', N'U') IS NULL
                    THROW 51001, 'Run migrations before loading synthetic seeds.', 1;
            """)
        cursor.execute("""
            IF SCHEMA_ID(N'agent_mapper') IS NULL
                EXEC(N'CREATE SCHEMA agent_mapper');
        """)
        cursor.execute("""
            IF OBJECT_ID(N'agent_mapper.applied_scripts', N'U') IS NULL
            CREATE TABLE agent_mapper.applied_scripts (
                kind varchar(16) NOT NULL,
                version varchar(200) NOT NULL,
                checksum char(64) NOT NULL,
                applied_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
                CONSTRAINT PK_agent_mapper_applied_scripts PRIMARY KEY (kind, version)
            );
        """)
        cursor.execute(
            "SELECT version, checksum FROM agent_mapper.applied_scripts WHERE kind = ?",
            kind,
        )
        applied = dict(cursor.fetchall())
        available = {name for name, _, _ in scripts}
        if missing := set(applied) - available:
            raise ValueError(f"Previously applied {kind} files are missing: {sorted(missing)}")
        latest = max((int(name.split("_", 1)[0]) for name in applied), default=-1)
        pending = []
        for name, checksum, sql in scripts:
            if name in applied:
                if applied[name] != checksum:
                    raise ValueError(
                        f"Applied SQL script changed: {name}. Add a new version instead."
                    )
                continue
            if int(name.split("_", 1)[0]) <= latest:
                raise ValueError(f"Out-of-order SQL script: {name}. Add a newer version instead.")
            cursor.execute(sql)
            # SQL Server can report a later batch error only when advancing results.
            # Drain every result before recording success or sending another statement.
            while cursor.nextset():
                pass
            cursor.execute(
                "INSERT INTO agent_mapper.applied_scripts (kind, version, checksum) "
                "VALUES (?, ?, ?)",
                kind,
                name,
                checksum,
            )
            pending.append(name)
        if "004_managed_catalogue.sql" in pending:
            from app.db.catalogue import initialize_catalogue

            initialize_catalogue(connection)
        if "005_governed_history.sql" in pending:
            from app.db.audit import initialize_governance

            initialize_governance(connection)
        if "006_mapping_memory.sql" in pending:
            from app.db.memory import initialize_memory

            initialize_memory(connection)
        if "009_phase8_reasoning.sql" in pending:
            from app.db.catalogue import create_version, lock_catalogue

            lock_catalogue(connection)
            create_version(
                connection, "Phase 8: explicit default LOB targets; prior data preserved"
            )
        if "010_mapping_policy.sql" in pending:
            from app.policy.store import activate_policy

            activate_policy(connection)
        if "011_medicaid_output_schema.sql" in pending:
            from app.output_schema.catalogue import seed_catalogue
            from app.policy.store import activate_policy, active_policy

            seed_catalogue(connection)
            config = active_policy(connection)["config"]
            config.update(
                rule_set_version="guardrails-v2-output-schema",
                calibration=None,
                eligible_confidence_threshold=None,
                calibration_status="insufficient_labelled_data",
            )
            activate_policy(connection, config, "Phase 10 output-schema governance")
        if "015_vector_fields.sql" in pending:
            from app.output_schema.vectors import seed_vector_catalogue

            seed_vector_catalogue(connection)
        if "016_hybrid_retrieval.sql" in pending:
            from app.semantic.meanings import apply_meanings

            apply_meanings(connection)
        if "017_medicaid_v2_amendments.sql" in pending:
            from app.output_schema.v2_amendments import apply_v2_amendments

            apply_v2_amendments(connection)
        if "018_medicaid_v2_address_context.sql" in pending:
            from app.output_schema.v2_amendments import apply_v2_address_context

            apply_v2_address_context(connection)
        if "019_output_version_and_registry.sql" in pending:
            from app.output_schema.versions import select_output_version

            latest_schema = connection.execute(
                "SELECT TOP (1) output_schema_id FROM agent_mapper.output_schemas "
                "ORDER BY version DESC, created_at DESC, output_schema_id DESC"
            ).fetchone()
            if latest_schema:
                select_output_version(connection, latest_schema[0])
        if kind == "seed" and pending:
            if (
                connection.execute(
                    "SELECT COL_LENGTH('agent_mapper.canonical_columns','default_lob_target_id')"
                ).fetchone()[0]
                is not None
            ):
                from app.db.lob_defaults import initialize_synthetic_defaults

                initialize_synthetic_defaults(connection)
            if connection.execute(
                "SELECT OBJECT_ID(N'agent_mapper.catalogue_versions',N'U')"
            ).fetchone()[0]:
                from app.db.catalogue import create_version, current_version, lock_catalogue

                lock_catalogue(connection)
                previous = current_version(connection)
                version = create_version(connection, "Loaded synthetic catalogue seeds")
                if (
                    version["catalogue_version_id"] != previous["catalogue_version_id"]
                    and connection.execute(
                        "SELECT OBJECT_ID(N'agent_mapper.audit_events',N'U')"
                    ).fetchone()[0]
                ):
                    from uuid import uuid4

                    from app.db.audit import append_event

                    append_event(
                        connection,
                        str(uuid4()),
                        "catalogue",
                        version["catalogue_version_id"],
                        "catalogue_imported",
                        metadata={"source": "synthetic_seed"},
                        catalogue_version_id=version["catalogue_version_id"],
                        actor_type="system",
                        actor_id=None,
                    )
        connection.commit()
        return pending
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("migrate", "seed"))
    args = parser.parse_args()
    kind = "migration" if args.command == "migrate" else "seed"
    directory = BACKEND / ("migrations" if kind == "migration" else "app/data/seeds")
    try:
        with open_connection(load_settings()) as connection:
            applied = apply_scripts(connection, directory, kind)
    except pyodbc.Error as error:
        log_database_error(error)
        raise SystemExit(1) from None
    except ValueError as error:
        logging.error("%s", error)
        raise SystemExit(1) from None
    print(f"{args.command}: " + (", ".join(applied) if applied else "already up to date"))


if __name__ == "__main__":
    main()

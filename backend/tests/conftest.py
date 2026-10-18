"""Temporarily expose legacy fixtures for opt-in regressions, then restore V1 demo state."""

import os

import pytest


@pytest.fixture(scope="session", autouse=True)
def legacy_sql_catalogue_scope():
    if os.environ.get("RUN_SQL_INTEGRATION") != "1":
        yield
        return
    from app.config import load_settings

    if load_settings()["database"] != "agent_parser_cr001_test":
        pytest.exit(
            "SQL tests require DB_NAME=agent_parser_cr001_test; working databases are forbidden.",
            returncode=2,
        )
    from app.certification.workflow import connection_factory, known_demo_filename
    from app.db.catalogue import apply_lob, create_version, lock_catalogue, rows
    from app.db.memory import sync_mapping_memory
    from app.services.catalogue import validate_record

    identifiers = [
        "synthetic.member_id",
        "synthetic.member_first_name",
        "synthetic.member_last_name",
        "synthetic.member_date_of_birth",
        "synthetic.provider_npi",
    ]
    alternate = "synthetic.phase10_regression_target"
    with connection_factory() as connection:
        # Fresh Phase 1-9 setups retain their existing behavior and initialization tests.
        schema = connection.execute(
            "SELECT OBJECT_ID(N'agent_mapper.output_schemas',N'U')"
        ).fetchone()[0]
        if not schema:
            connection.rollback()
            restore = False
        else:
            lock_catalogue(connection)
            before_files = {
                str(item[0])
                for item in connection.execute(
                    "SELECT source_file_id FROM agent_mapper.source_files"
                ).fetchall()
            }
            previous = {
                item["canonical_id"]: item["active"]
                for item in rows(
                    connection, "SELECT canonical_id,active FROM agent_mapper.canonical_columns"
                )
                if item["canonical_id"] in identifiers
            }
            targets = {
                item["lob_target_id"]: item["active"]
                for item in rows(
                    connection, "SELECT lob_target_id,active FROM agent_mapper.lob_targets"
                )
                if item["lob_target_id"] in {"synthetic.demographics", alternate}
            }
            for identifier in identifiers:
                connection.execute(
                    "UPDATE agent_mapper.canonical_columns SET active=1 WHERE canonical_id=?",
                    identifier,
                )
            connection.execute(
                "UPDATE agent_mapper.lob_targets SET active=1 "
                "WHERE lob_target_id='synthetic.demographics'"
            )
            apply_lob(
                connection,
                validate_record(
                    {
                        "lob_target_id": alternate,
                        "lob_target_name": "Regression Provider",
                        "lob": "Provider",
                        "active": True,
                    },
                    "lob",
                ),
            )
            create_version(connection, "Temporary legacy integration-test catalogue")
            connection.commit()
            restore = True
    try:
        yield
    finally:
        if restore:
            with connection_factory() as connection:
                lock_catalogue(connection)
                for identifier, active in previous.items():
                    connection.execute(
                        "UPDATE agent_mapper.canonical_columns SET active=? WHERE canonical_id=?",
                        active,
                        identifier,
                    )
                for identifier in {"synthetic.demographics", alternate}:
                    connection.execute(
                        "UPDATE agent_mapper.lob_targets SET active=? WHERE lob_target_id=?",
                        targets.get(identifier, False),
                        identifier,
                    )
                for item in rows(
                    connection,
                    "SELECT source_file_id,original_filename "
                    "FROM agent_mapper.source_files WHERE archived=0",
                ):
                    if str(item["source_file_id"]) not in before_files and (
                        known_demo_filename(item["original_filename"])
                        or item["original_filename"].startswith("phase10_sql_")
                    ):
                        connection.execute(
                            "UPDATE agent_mapper.source_files SET archived=1,is_demo=1 "
                            "WHERE source_file_id=?",
                            item["source_file_id"],
                        )
                sync_mapping_memory(connection)
                create_version(connection, "Restored catalogue after legacy integration tests")
                connection.commit()

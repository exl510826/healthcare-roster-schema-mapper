"""Only the named test database may receive these migration/retrieval fixtures."""

import os

import pytest

from app.config import load_settings
from app.db.connection import open_connection
from app.db.migrate import BACKEND, apply_scripts
from app.semantic.meanings import apply_meanings, load_meanings

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


def test_business_meanings_do_not_change_mappings_targets_rules_or_memory():
    settings = load_settings()
    assert settings["database"] == "agent_parser_cr001_test"
    with open_connection(settings) as connection:
        assert apply_scripts(connection, BACKEND / "migrations", "migration") == []
        tables = (
            "source_files",
            "source_headers",
            "mapping_decisions",
            "approved_mapping_memory",
            "canonical_transformation_rules",
            "lob_targets",
            "canonical_lob_applicability",
        )
        before = {
            t: [
                tuple(row)
                for row in connection.execute("SELECT * FROM agent_mapper.[" + t + "]").fetchall()
            ]
            for t in tables
        }
        columns_before = [
            tuple(row)
            for row in connection.execute(
                "SELECT canonical_id,canonical_name,field_type,vector_target_template,"
                "default_lob_target_id,active FROM agent_mapper.canonical_columns "
                "ORDER BY canonical_id"
            ).fetchall()
        ]
        apply_meanings(connection)
        meanings = load_meanings()
        for name, description, definition in connection.execute(
            "SELECT canonical_name,description,business_definition "
            "FROM agent_mapper.canonical_columns WHERE canonical_id LIKE 'medicaid.v[12].%'"
        ).fetchall():
            assert description == definition == meanings[name]["definition"]
        assert columns_before == [
            tuple(row)
            for row in connection.execute(
                "SELECT canonical_id,canonical_name,field_type,vector_target_template,"
                "default_lob_target_id,active FROM agent_mapper.canonical_columns "
                "ORDER BY canonical_id"
            ).fetchall()
        ]
        after = {
            t: [
                tuple(row)
                for row in connection.execute("SELECT * FROM agent_mapper.[" + t + "]").fetchall()
            ]
            for t in tables
        }
        assert all(sorted(map(repr, before[t])) == sorted(map(repr, after[t])) for t in tables)
        connection.rollback()

"""Opt-in local integration checks. No database recreation or unrelated object changes."""

import os
import shutil

import pyodbc
import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.connection import open_connection
from app.db.migrate import BACKEND, apply_scripts
from app.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


def test_real_initialization_is_idempotent():
    with open_connection(load_settings()) as connection:
        apply_scripts(connection, BACKEND / "migrations", "migration")
        apply_scripts(connection, BACKEND / "app/data/seeds", "seed")
        before = connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.canonical_columns WHERE is_synthetic=1"
        ).fetchone()[0]
        assert apply_scripts(connection, BACKEND / "migrations", "migration") == []
        assert apply_scripts(connection, BACKEND / "app/data/seeds", "seed") == []
        after = connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.canonical_columns WHERE is_synthetic=1"
        ).fetchone()[0]
        assert before == after and before >= 5
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.lob_targets "
                "WHERE is_synthetic=1 AND lob_target_id='synthetic.demographics'"
            ).fetchone()[0]
            == 1
        )
        assert connection.execute("SELECT DB_NAME()").fetchone()[0] == load_settings()["database"]


def test_real_api_reads_database():
    with TestClient(create_app()) as client:
        assert client.get("/api/health").json()["database"] == "connected"
        response = client.get("/api/canonical-columns")
        assert response.status_code == 200, response.text
        columns = response.json()
        assert "MEMBER_ID" in [column["canonical_name"] for column in columns]
        target = next(
            item
            for item in client.get("/api/lob-targets").json()
            if item["lob_target_id"] == "synthetic.demographics"
        )
        assert target["lob"] == "Demographics"
        assert target["entity"] is None and target["state"] is None


def test_real_database_failure_returns_non_success():
    settings = {**load_settings(), "database": "agent_mapper_phase1_missing_database", "timeout": 1}
    with TestClient(create_app(settings=settings)) as client:
        response = client.get("/api/health")
        assert response.status_code == 503
        assert response.json()["database"] == "disconnected"
        assert "Check SQL Server" in response.json()["detail"]


def test_failed_migration_rolls_back_data_and_version(tmp_path):
    for file in (BACKEND / "migrations").glob("*.sql"):
        shutil.copyfile(file, tmp_path / file.name)
    (tmp_path / "999_rollback_probe.sql").write_text("""
        INSERT INTO agent_mapper.canonical_columns
          (canonical_id,canonical_name,description,domain,data_type,is_synthetic)
        VALUES ('synthetic.rollback_probe','ROLLBACK_PROBE','Test only','Test','string',1);
        THROW 51002, 'Intentional rollback verification', 1;
    """)
    with open_connection(load_settings()) as connection:
        with pytest.raises(pyodbc.Error):
            apply_scripts(connection, tmp_path, "migration")
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.canonical_columns "
                "WHERE canonical_id='synthetic.rollback_probe'"
            ).fetchone()[0]
            == 0
        )
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.applied_scripts "
                "WHERE version='999_rollback_probe.sql'"
            ).fetchone()[0]
            == 0
        )

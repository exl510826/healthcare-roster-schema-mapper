from contextlib import contextmanager
from unittest.mock import MagicMock

import pyodbc
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import load_settings
from app.db.connection import build_connection_string, open_connection
from app.db.migrate import apply_scripts, load_scripts
from app.main import create_app
from app.providers.mock_mapping import mock_map_header

ENV = {
    "DB_SERVER": "test\\SQLEXPRESS",
    "DB_NAME": "agent_parser",
    "DB_DRIVER": "ODBC Driver 17 for SQL Server",
    "DB_TRUSTED_CONNECTION": "yes",
}


def test_configuration_and_connection_string():
    settings = load_settings(ENV)
    assert settings["timeout"] == 5
    assert build_connection_string(settings) == (
        "DRIVER={ODBC Driver 17 for SQL Server};SERVER={test\\SQLEXPRESS};"
        "DATABASE={agent_parser};Trusted_Connection=yes;"
    )


def test_connection_values_are_escaped():
    settings = {**load_settings(ENV), "server": "name};UID=unexpected"}
    assert "SERVER={name}};UID=unexpected}" in build_connection_string(settings)


@pytest.mark.parametrize(
    "changes",
    [
        {"DB_SERVER": ""},
        {"DB_NAME": "  "},
        {"DB_TRUSTED_CONNECTION": "no"},
        {"DB_TIMEOUT_SECONDS": "0"},
        {"DB_TIMEOUT_SECONDS": "61"},
        {"DB_TIMEOUT_SECONDS": "bad"},
    ],
)
def test_invalid_configuration(changes):
    with pytest.raises(ValueError):
        load_settings({**ENV, **changes})


def test_environment_overrides_file(monkeypatch, tmp_path):
    from app import config

    path = tmp_path / ".env"
    path.write_text("DB_SERVER=file-server\nDB_NAME=file-db\nDB_DRIVER=file-driver\n")
    monkeypatch.setattr(config, "ENV_FILE", path)
    for key in (*ENV, "DB_TIMEOUT_SECONDS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DB_SERVER", "environment-server")
    assert load_settings()["server"] == "environment-server"
    assert load_settings()["database"] == "file-db"


def test_connection_closes_when_query_fails():
    connection = MagicMock()
    connect = MagicMock(return_value=connection)
    with pytest.raises(RuntimeError), open_connection(load_settings(ENV), connect):
        raise RuntimeError("query failed")
    connection.close.assert_called_once()
    assert connect.call_args.kwargs == {"timeout": 5}


def test_lost_connection_cleanup_preserves_original_failure():
    connection = MagicMock()
    connection.rollback.side_effect = pyodbc.Error("08S01", "Synthetic lost connection")
    with pytest.raises(RuntimeError, match="original operation"):
        with open_connection(load_settings(ENV), MagicMock(return_value=connection)):
            raise RuntimeError("original operation")
    connection.close.assert_called_once()


def client_for(connection=None, error=None):
    @contextmanager
    def factory():
        if error:
            raise error
        yield connection

    return TestClient(create_app(connection_factory=factory))


def test_health_success_and_startup():
    with client_for(MagicMock()) as client:
        assert client.get("/api/health").json()["database"] == "connected"
        assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize("endpoint", ["health", "canonical-columns", "lob-targets"])
def test_database_failure_is_visible_without_leaking_driver_message(endpoint, caplog):
    with client_for(error=pyodbc.Error("08001", "SECRET_CONNECTION_STRING")) as client:
        response = client.get(f"/api/{endpoint}")
    assert response.status_code == 503
    assert "Check SQL Server" in response.json()["detail"]
    assert "SECRET_CONNECTION_STRING" not in response.text + caplog.text
    assert "08001" in caplog.text
    if endpoint == "health":
        assert response.json()["status"] == "error"


@pytest.mark.parametrize(
    "endpoint,fields,row",
    [
        (
            "canonical-columns",
            [
                "canonical_id",
                "canonical_name",
                "description",
                "domain",
                "data_type",
                "active",
                "is_synthetic",
                "created_at",
                "updated_at",
            ],
            [
                "synthetic.member_id",
                "MEMBER_ID",
                "Synthetic",
                "Demographics",
                "string",
                True,
                True,
                "2026-10-16T00:00:00",
                "2026-10-16T00:00:00",
            ],
        ),
        (
            "lob-targets",
            [
                "lob_target_id",
                "lob_target_name",
                "lob",
                "entity",
                "state",
                "active",
                "is_synthetic",
                "created_at",
                "updated_at",
            ],
            [
                "synthetic.demographics",
                "Demographics",
                "Demographics",
                None,
                None,
                True,
                True,
                "2026-10-16T00:00:00",
                "2026-10-16T00:00:00",
            ],
        ),
    ],
)
def test_read_endpoints(endpoint, fields, row):
    connection = MagicMock()
    cursor = connection.execute.return_value
    cursor.description = [(field,) for field in fields]
    cursor.fetchall.return_value = [row]
    with client_for(connection) as client:
        response = client.get(f"/api/{endpoint}")
        assert response.status_code == 200
        assert response.json()[0][fields[0]] == row[0]
        assert client.post(f"/api/{endpoint}", json={}).status_code == 422
    assert "WHERE active = 1" in connection.execute.call_args.args[0]


def test_empty_catalogue():
    connection = MagicMock()
    connection.execute.return_value.description = []
    connection.execute.return_value.fetchall.return_value = []
    with client_for(connection) as client:
        assert client.get("/api/canonical-columns").json() == []


def test_mock_always_abstains_without_mutating_request():
    request = {"source_header": "Member ID", "candidate_canonical_ids": ["synthetic.member_id"]}
    expected = {
        "canonical_id": "NO_VALID_MAPPING",
        "status": "needs_review",
        "provider": "mock",
        "explanation": "No inference was performed. Human review is required.",
    }
    assert mock_map_header(request) == expected
    assert mock_map_header({"source_header": "", "candidate_canonical_ids": []}) == expected
    assert request["candidate_canonical_ids"] == ["synthetic.member_id"]


def test_mock_rejects_malformed_request():
    with pytest.raises(ValidationError):
        mock_map_header({"source_header": 123, "candidate_canonical_ids": "not-a-list"})


def test_script_versions_and_checksums(tmp_path):
    path = tmp_path / "001_initial.sql"
    path.write_bytes(b"SELECT 1;\r\n")
    first = load_scripts(tmp_path)
    path.write_bytes(b"SELECT 1;\n")
    assert load_scripts(tmp_path) == first
    (tmp_path / "001_duplicate.sql").write_text("SELECT 2;")
    with pytest.raises(ValueError, match="Duplicate"):
        load_scripts(tmp_path)


@pytest.mark.parametrize("name,sql", [("invalid.sql", "SELECT 1"), ("001_bad.sql", "SELECT 1\nGO")])
def test_invalid_script_rejected(tmp_path, name, sql):
    (tmp_path / name).write_text(sql)
    with pytest.raises(ValueError):
        load_scripts(tmp_path)


def test_migration_is_recorded_and_rerun_skips(tmp_path):
    (tmp_path / "001_initial.sql").write_text("SELECT 42;")
    connection = MagicMock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = []
    cursor.nextset.return_value = None
    assert apply_scripts(connection, tmp_path, "migration") == ["001_initial.sql"]
    connection.commit.assert_called_once()
    name, checksum, _ = load_scripts(tmp_path)[0]
    cursor.fetchall.return_value = [(name, checksum)]
    assert apply_scripts(connection, tmp_path, "migration") == []


def test_changed_migration_rolls_back(tmp_path):
    (tmp_path / "001_initial.sql").write_text("SELECT 42;")
    connection = MagicMock()
    connection.cursor.return_value.fetchall.return_value = [("001_initial.sql", "old-checksum")]
    with pytest.raises(ValueError, match="changed"):
        apply_scripts(connection, tmp_path, "migration")
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_late_sql_batch_error_rolls_back_without_recording_version(tmp_path):
    (tmp_path / "001_initial.sql").write_text("SELECT 42; THROW 51002, 'Fail', 1;")
    connection = MagicMock()
    cursor = connection.cursor.return_value
    cursor.fetchall.return_value = []
    cursor.nextset.side_effect = pyodbc.Error("42000", "Late batch failure")
    with pytest.raises(pyodbc.Error):
        apply_scripts(connection, tmp_path, "migration")
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()
    assert not any(
        "INSERT INTO agent_mapper.applied_scripts" in str(call)
        for call in cursor.execute.call_args_list
    )

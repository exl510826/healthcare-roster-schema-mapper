"""Prepare isolated CR-001 SQL databases. Never reset the working database."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pyodbc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings
from app.db.connection import build_connection_string, open_connection
from app.db.migrate import BACKEND, apply_scripts

TEST_DB = "agent_parser_cr001_test"
RECOVERY_DB = "agent_parser_cr001_recovery_check"
OUTPUT = BACKEND.parent / ".local/cr001-tests"


def fingerprint():
    settings = {**load_settings(), "database": "agent_parser"}
    with open_connection(settings) as connection:
        result = {}
        tables = connection.execute(
            "SELECT name FROM sys.tables WHERE schema_id=SCHEMA_ID('agent_mapper') ORDER BY name"
        ).fetchall()
        for (table,) in tables:
            records = connection.execute(f"SELECT * FROM agent_mapper.[{table}]").fetchall()
            serialized = sorted(repr(tuple(row)) for row in records)
            result[table] = {
                "count": len(records),
                "sha256": hashlib.sha256("\n".join(serialized).encode()).hexdigest(),
            }
        return result


def prepare():
    settings = {**load_settings(), "database": "master"}
    with pyodbc.connect(build_connection_string(settings), autocommit=True) as connection:
        if not connection.execute("SELECT DB_ID(?)", TEST_DB).fetchone()[0]:
            connection.execute(f"CREATE DATABASE [{TEST_DB}]")
    settings = {**settings, "database": TEST_DB}
    with open_connection(settings) as connection:
        assert connection.execute("SELECT DB_NAME()").fetchone()[0] == TEST_DB
        applied = apply_scripts(connection, BACKEND / "migrations", "migration")
    return {"database": TEST_DB, "migrations_applied": applied}


def restore_check():
    backup = json.loads((BACKEND.parent / ".local/cr001-preflight/sql-backup.json").read_text())
    assert backup["verified_with_checksum"]
    with pyodbc.connect(
        build_connection_string({**load_settings(), "database": "master"}), autocommit=True
    ) as connection:
        connection.timeout = 180
        if connection.execute("SELECT DB_ID(?)", RECOVERY_DB).fetchone()[0]:
            raise ValueError("Recovery-check database already exists; refusing to overwrite it.")
        directory = connection.execute(
            "SELECT CONVERT(nvarchar(4000),SERVERPROPERTY('InstanceDefaultDataPath'))"
        ).fetchone()[0]
        data = str(Path(directory) / (RECOVERY_DB + ".mdf"))
        log = str(Path(directory) / (RECOVERY_DB + "_log.ldf"))
        cursor = connection.execute(
            f"RESTORE DATABASE [{RECOVERY_DB}] FROM DISK=? "
            "WITH MOVE 'agent_parser' TO ?,MOVE 'agent_parser_log' TO ?,RECOVERY,CHECKSUM",
            backup["backup_path"],
            data,
            log,
        )
        while cursor.nextset():
            pass
        cursor = connection.execute(f"DBCC CHECKDB ([{RECOVERY_DB}]) WITH NO_INFOMSGS")
        while cursor.nextset():
            pass
        connection.execute(f"ALTER DATABASE [{RECOVERY_DB}] SET READ_ONLY")
    return {"database": RECOVERY_DB, "restore": "passed", "checkdb": "passed", "read_only": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "fingerprint", "restore-check"])
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    result = {"prepare": prepare, "fingerprint": fingerprint, "restore-check": restore_check}[
        args.command
    ]()
    (OUTPUT / (args.command + ".json")).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

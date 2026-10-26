"""SELECT-only table-count evidence, kept outside the application data store."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from app.config import load_settings
from app.db.connection import open_connection


def capture(output):
    with open_connection({**load_settings(), "timeout": 15}) as connection:
        tables = [
            item[0]
            for item in connection.execute(
                "SELECT t.name FROM sys.tables t JOIN sys.schemas s "
                "ON s.schema_id=t.schema_id WHERE s.name='agent_mapper'"
            ).fetchall()
        ]
        counts = {
            name: connection.execute(
                "SELECT COUNT_BIG(*) FROM agent_mapper.[" + name.replace("]", "]]") + "]"
            ).fetchone()[0]
            for name in sorted(tables)
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {"captured_at": datetime.now(timezone.utc).isoformat(), "table_counts": counts},
            indent=2,
        )
    )
    print(json.dumps({"tables": len(counts), "output": str(output), "write_statements": 0}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    capture(parser.parse_args().output)

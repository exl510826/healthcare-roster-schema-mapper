"""Explicit idempotent rebuild of derived approved mapping memory."""

import argparse
import json

from app.config import load_settings
from app.db.catalogue import lock_catalogue
from app.db.connection import open_connection
from app.db.memory import lock_memory, sync_mapping_memory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["rebuild-mapping-memory"])
    parser.parse_args()
    with open_connection(load_settings()) as connection:
        try:
            lock_catalogue(connection, "Shared")
            lock_memory(connection)
            result = sync_mapping_memory(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

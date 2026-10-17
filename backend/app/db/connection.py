from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress

import pyodbc

from app.config import Settings

# Keep ODBC transaction handles scoped to one request/command on the local
# shared-memory SQL Express connection, including after an attention/timeout.
pyodbc.pooling = False


def build_connection_string(settings: Settings) -> str:
    def escape(value: str) -> str:
        return "{" + value.replace("}", "}}") + "}"

    return (
        f"DRIVER={escape(settings['driver'])};SERVER={escape(settings['server'])};"
        f"DATABASE={escape(settings['database'])};Trusted_Connection=yes;"
    )


@contextmanager
def open_connection(settings: Settings, connect: Callable = pyodbc.connect) -> Iterator:
    connection = connect(build_connection_string(settings), timeout=settings["timeout"])
    try:
        connection.timeout = settings["timeout"]
        yield connection
    finally:
        try:
            # End read transactions as well as failed writes before ODBC can pool
            # the connection; transaction-owned application locks must not linger.
            with suppress(pyodbc.Error):
                connection.rollback()
        finally:
            connection.close()

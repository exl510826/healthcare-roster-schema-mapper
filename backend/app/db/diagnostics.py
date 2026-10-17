import logging

import pyodbc

DATABASE_HELP = (
    "Database unavailable. Check SQL Server, ODBC Driver 17, Windows permissions, "
    "and backend/.env. For catalogue errors, run the migration and seed commands."
)


def log_database_error(error: pyodbc.Error) -> None:
    # Driver messages may include connection details; log only the SQLSTATE.
    state = str(error.args[0]) if error.args else "unknown"
    state = state if len(state) == 5 and state.isalnum() else "unknown"
    logging.getLogger(__name__).error(
        "Database operation failed (SQLSTATE=%s). %s",
        state,
        DATABASE_HELP,
    )

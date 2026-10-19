import logging
import re

import pyodbc

DATABASE_HELP = (
    "Database operation failed. Your saved draft has been kept. Check SQL Server "
    "and backend diagnostics before trying again."
)


def log_database_error(error: pyodbc.Error) -> None:
    # Driver messages may include connection details; log only the SQLSTATE.
    state = str(error.args[0]) if error.args else "unknown"
    state = state if len(state) == 5 and state.isalnum() else "unknown"
    logging.getLogger(__name__).error(
        "Database operation failed (SQLSTATE=%s, native_codes=%s). %s",
        state,
        sorted(set(re.findall(r"\((-?\d{1,8})\)", " ".join(str(a) for a in error.args[1:])))),
        DATABASE_HELP,
    )


def database_failure(error):
    codes = set(re.findall(r"\((-?\d{1,8})\)", " ".join(str(a) for a in error.args[1:])))
    if codes & {"51005", "51007", "51023", "51020", "51010", "1222", "1205"}:
        return (
            409,
            "The database is busy with another operation. Your saved draft is kept. "
            "Wait a moment, reload saved state and try again.",
        )
    if "51022" in codes:
        return (
            409,
            "This mapping revision is already approved. Reload saved state or use Edit Mapping "
            "to create a new revision.",
        )
    return 503, DATABASE_HELP

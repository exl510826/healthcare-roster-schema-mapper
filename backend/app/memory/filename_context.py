"""Strict delimiter-based filename context. Ambiguous segmentation is never guessed."""

import re
from datetime import datetime
from pathlib import PurePath

CONTEXT_FIELDS = ("lob", "state", "roster_id", "provider_name")


def parse_source_filename(filename):
    result = dict.fromkeys((*CONTEXT_FIELDS, "source_datetime"))
    result["filename_parse_status"] = "invalid_format"
    path = PurePath(filename)
    parts = path.stem.split("_")
    if path.suffix.lower() not in {".xlsx", ".csv"} or len(parts) != 5:
        return result
    lob, state, roster, provider, timestamp = parts
    if (
        not all(value and value == value.strip() and len(value) <= 80 for value in parts[:4])
        or not re.fullmatch(r"[A-Za-z0-9-]+", lob)
        or not re.fullmatch(r"[A-Za-z]{2}", state)
        or not re.fullmatch(r"[A-Za-z0-9-]+", roster)
        or any(ord(char) < 32 for char in provider)
        or not re.fullmatch(r"[0-9]{8}T[0-9]{6}", timestamp)
    ):
        return result
    try:
        date = datetime.strptime(timestamp, "%Y%m%dT%H%M%S")
    except ValueError:
        return result
    return dict(
        zip(CONTEXT_FIELDS, (lob.upper(), state.upper(), roster, provider), strict=True),
        source_datetime=date,
        filename_parse_status="parsed",
    )


def context_key(context):
    if context.get("filename_parse_status") != "parsed":
        return None
    values = tuple(str(context.get(field) or "").casefold() for field in CONTEXT_FIELDS)
    return values if all(values) else None

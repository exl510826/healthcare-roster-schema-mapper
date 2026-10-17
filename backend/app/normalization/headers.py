import re
import unicodedata
from datetime import date, datetime


def cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def normalize_header(value) -> str:
    text = re.sub(r"[_\-/\\]", " ", cell_text(value).strip().lower())
    text = "".join(
        " " if unicodedata.category(char).startswith(("P", "S")) else char for char in text
    )
    return " ".join(text.split())

import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


def primitive_type(value) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return "unknown"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, datetime):
        return "datetime"
    if isinstance(value, date):
        return "date"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, (float, Decimal)):
        return "decimal" if math.isfinite(value) else "string"
    text = str(value).strip()
    if text.lower() in {"true", "false"}:
        return "boolean"
    # Leading zeroes are preserved as strings; 0/1 are integers, not booleans.
    if re.fullmatch(r"[+-]?(0|[1-9]\d*)", text):
        return "integer"
    if re.fullmatch(r"[+-]?(0|[1-9]\d*)\.\d+", text):
        try:
            return "decimal" if Decimal(text).is_finite() else "string"
        except InvalidOperation:
            return "string"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            date.fromisoformat(text)
            return "date"
        except ValueError:
            return "string"
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", text):
        try:
            datetime.fromisoformat(text)
            return "datetime"
        except ValueError:
            return "string"
    return "string"


def infer_data_type(values: list) -> str:
    types = {primitive_type(value) for value in values} - {"unknown"}
    if not types:
        return "unknown"
    if types <= {"integer", "decimal"}:
        return "decimal" if "decimal" in types else "integer"
    return next(iter(types)) if len(types) == 1 else "string"

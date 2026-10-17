import re
from datetime import date, datetime


def transform_value(value, rules):
    """Configured canonical-level value normalization; never dispatches on raw aliases."""
    if value is None or isinstance(value, str) and not value.strip():
        return {"value": None, "valid": True, "reason": "Optional value is empty."}
    text = str(value).strip() if rules.get("trim") else str(value)
    kind = rules["data_type"]
    if kind == "boolean":
        selected = (
            value if isinstance(value, bool) else rules["boolean_values"].get(text.casefold())
        )
        return {
            "value": selected,
            "valid": selected is not None,
            "reason": "Configured boolean mapping."
            if selected is not None
            else "Unsupported boolean code.",
        }
    if kind == "date":
        try:
            selected = (
                value.date()
                if isinstance(value, datetime)
                else value
                if isinstance(value, date)
                else date.fromisoformat(text)
            )
            return {
                "value": selected.strftime(rules["date_format"]),
                "valid": True,
                "reason": "Configured ISO date format.",
            }
        except ValueError:
            return {"value": text, "valid": False, "reason": "Date must be a valid ISO date."}
    text = text.upper() if rules.get("uppercase") else text
    valid = not rules.get("pattern") or bool(re.fullmatch(rules["pattern"], text))
    return {
        "value": text,
        "valid": valid,
        "reason": "Identifier preserved as text."
        if valid
        else "Populated NPI must contain ten digits.",
    }

import json

from app.file_splitter.planning import sheet_key


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Complexity configuration has duplicate keys.")
    return result


def load_rules(path):
    if path is None:
        config = {}
    else:
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
        except (OSError, UnicodeError, json.JSONDecodeError):
            raise ValueError("Could not read the local complexity configuration.") from None
    if not isinstance(config, dict) or not isinstance(config.get("routes", {}), dict):
        raise ValueError("Complexity configuration needs a routes object.")
    rules = {"routes": config.get("routes", {}), "configured": path is not None}
    for key, fallback in (
        ("avoid_sheet_keywords", ["instruction", "readme"]),
        ("empty_row_phrases", ["no data", "no records"]),
    ):
        items = config.get(key, fallback)
        if not isinstance(items, list) or any(not isinstance(item, str) for item in items):
            raise ValueError(f"Complexity configuration requires a list of strings for {key}.")
        clean = (
            sheet_key if key == "avoid_sheet_keywords" else lambda v: " ".join(v.casefold().split())
        )
        rules[key] = tuple(filter(None, map(clean, items)))
    return rules


def choose_route(config, roster_id, change_type):
    roster = config["routes"].get(roster_id, {})
    if not isinstance(roster, dict):
        raise ValueError("Complexity routing for this roster needs a change-type object.")
    key = change_type or "DEFAULT"
    selected = roster.get(key, roster.get("DEFAULT"))
    if selected is None:
        if config["configured"] and change_type:
            raise ValueError(
                "No complexity route is configured for this PDI roster and change type."
            )
        return {"complexity": "SIMPLE"}
    if isinstance(selected, str):
        selected = {"complexity": selected}
    value = selected.get("complexity") if isinstance(selected, dict) else None
    level = value.strip().upper() if isinstance(value, str) else None
    if level not in {"SIMPLE", "MEDIUM", "COMPLEX"}:
        raise ValueError("Unknown complexity route. Use SIMPLE, MEDIUM or COMPLEX.")
    return {**selected, "complexity": level}

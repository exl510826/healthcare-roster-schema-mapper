from app.db.catalogue import list_canonicals, list_lobs


def resolve_default(column, targets):
    active = {item["lob_target_id"] for item in targets if item["active"]}
    configured = set(column.get("valid_lob_target_ids", []))
    allowed = sorted(
        (active & configured if configured else active)
        | {
            t["lob_target_id"]
            for t in targets
            if column.get("field_type") == "vector"
            and t["active"]
            and t.get("vector_canonical_id") == column.get("canonical_id")
        }
    )
    default = column.get("default_lob_target_id")
    valid = bool(column.get("active") and default and default in allowed)
    return {
        "default_lob_target_id": default if valid else None,
        "allowed_lob_target_ids": allowed,
        "lob_default_warning": None
        if valid
        else "No valid default LOB target is configured. Choose an allowed target manually "
        "or update the canonical catalogue.",
    }


def defaults_for_catalogue(connection):
    targets = list_lobs(connection)
    return {
        item["canonical_id"]: resolve_default(item, targets)
        for item in list_canonicals(connection, active="true")
    }


def initialize_synthetic_defaults(connection):
    connection.execute("""UPDATE agent_mapper.canonical_columns
        SET default_lob_target_id='synthetic.demographics'
        WHERE canonical_id IN ('synthetic.member_id','synthetic.member_first_name',
        'synthetic.member_last_name','synthetic.member_date_of_birth','synthetic.provider_npi')
        AND default_lob_target_id IS NULL AND EXISTS(SELECT 1 FROM agent_mapper.lob_targets
        WHERE lob_target_id='synthetic.demographics' AND active=1)""")


def validate_lob_selection(defaults, canonical_id, submitted, override=False):
    info = defaults.get(canonical_id)
    if not info:
        raise ValueError("The canonical column is missing or inactive.")
    default = info["default_lob_target_id"]
    selected = submitted if override else default
    if not override and submitted is not None and submitted != default:
        raise ValueError("A different LOB target requires an explicit human dropdown override.")
    if not selected:
        raise ValueError(info["lob_default_warning"] or "Choose a configured LOB target.")
    if selected not in info["allowed_lob_target_ids"]:
        raise ValueError("The LOB target override is not allowed for this canonical column.")
    return selected, {
        "default_lob_target_id": default,
        "selected_lob_target_id": selected,
        "human_override": bool(override and selected != default),
    }

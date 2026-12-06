"""Pure catalogue validation, deterministic snapshots, and bounded import/export."""

import csv
import hashlib
import io
import json
import re

from fastapi import HTTPException

from app.normalization.headers import normalize_header

DATA_TYPES = ("string", "integer", "decimal", "boolean", "date", "datetime")
CANONICAL_FIELDS = (
    "canonical_id",
    "canonical_name",
    "description",
    "business_definition",
    "domain",
    "data_type",
    "field_type",
    "vector_target_template",
    "aliases",
    "abbreviations",
    "negative_keywords",
    "example_values",
    "valid_lob_target_ids",
    "default_lob_target_id",
    "active",
)
LOB_FIELDS = ("lob_target_id", "lob_target_name", "lob", "entity", "state", "active")
LIST_FIELDS = (
    "aliases",
    "abbreviations",
    "negative_keywords",
    "example_values",
    "valid_lob_target_ids",
)


def invalid(errors):
    raise HTTPException(422, errors)


def validate_record(value, kind="canonical", row=1):
    errors = []
    if not isinstance(value, dict):
        invalid([{"row": row, "field": "record", "message": "Expected an object."}])
    fields = CANONICAL_FIELDS if kind == "canonical" else LOB_FIELDS
    # Managed alias rows support explicit soft deactivation independently of simple import lists.
    allowed = set(fields) | ({"alias_records"} if kind == "canonical" else set())
    for key in value.keys() - allowed:
        errors.append({"row": row, "field": key, "message": "Unknown or system-owned field."})
    result = {}
    required = (
        ("canonical_id", "canonical_name", "domain", "data_type")
        if kind == "canonical"
        else ("lob_target_id", "lob_target_name", "lob")
    )
    for key in fields:
        item = value.get(key, True if key == "active" else [] if key in LIST_FIELDS else "")
        message = None
        if key == "field_type":
            item = value.get(key, "scalar")
            if item not in ("scalar", "vector"):
                message = "Choose scalar or vector."
        elif key == "vector_target_template":
            item = value.get(key) or None
            if item is not None:
                from app.services.vector_fields import validate_template

                if not validate_template(item):
                    message = "Use a target template ending in _*, for example Specialty_*."
        elif key == "default_lob_target_id":
            if item in (None, ""):
                item = None
            elif not isinstance(item, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}", item
            ):
                message = "Choose a valid default LOB target ID."
        elif key == "active":
            if type(item) is not bool:
                message = "Expected true or false."
        elif key in LIST_FIELDS:
            if (
                not isinstance(item, list)
                or len(item) > 500
                or any(not isinstance(x, str) or not x.strip() or len(x) > 200 for x in item)
            ):
                message = (
                    "Expected an array of nonempty strings (max 500 items, 200 characters each)."
                )
            else:
                item = [x.strip() for x in item]
                if len(set(x.casefold() for x in item)) != len(item):
                    message = "Duplicate list values."
        else:
            maximum = (
                4000
                if key == "business_definition"
                else 1000
                if key == "description"
                else 120
                if key.endswith("_name")
                else 80
            )
            if item is None and key in ("entity", "state"):
                item = ""
            if not isinstance(item, str) or len(item) > maximum:
                message = f"Expected text of at most {maximum} characters."
            else:
                item = item.strip()
                if key in required and not item:
                    message = "This field is required."
                if key.endswith("_id") and not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}", item
                ):
                    message = (
                        "Use 1–80 ASCII letters, digits, dots, underscores, colons or hyphens."
                    )
                if key == "canonical_id" and item.upper() in {"NO_VALID_MAPPING", "NEEDS_REVIEW"}:
                    message = "Use a standard column ID that is not reserved for an unmapped outcome."
                if key == "data_type" and item not in DATA_TYPES:
                    message = f"Choose one of: {', '.join(DATA_TYPES)}."
        if message:
            errors.append({"row": row, "field": key, "message": message})
        result[key] = item
    if kind == "canonical":
        aliases = value.get("alias_records")
        if aliases is None:
            aliases = [
                {"alias_text": text, "alias_type": alias_type, "active": True}
                for field, alias_type in [("aliases", "alias"), ("abbreviations", "abbreviation")]
                for text in (result[field] if isinstance(result[field], list) else [])
            ]
        if not isinstance(aliases, list) or len(aliases) > 1000:
            errors.append(
                {
                    "row": row,
                    "field": "alias_records",
                    "message": "Expected an array of at most 1000 aliases.",
                }
            )
            aliases = []
        normalized = []
        for alias in aliases:
            if (
                not isinstance(alias, dict)
                or set(alias) - {"alias_text", "alias_type", "active"}
                or not isinstance(alias.get("alias_text"), str)
                or not 0 < len(alias["alias_text"].strip()) <= 200
                or alias.get("alias_type") not in ("alias", "abbreviation")
                or type(alias.get("active", True)) is not bool
            ):
                errors.append(
                    {
                        "row": row,
                        "field": "aliases",
                        "message": (
                            "Each alias needs text, type alias/abbreviation "
                            "and a boolean active value."
                        ),
                    }
                )
                continue
            normalized_text = normalize_header(alias["alias_text"])
            if not normalized_text:
                errors.append(
                    {
                        "row": row,
                        "field": "aliases",
                        "message": "Alias must contain letters or digits.",
                    }
                )
            normalized.append(
                {
                    "alias_text": alias["alias_text"].strip(),
                    "alias_type": alias["alias_type"],
                    "normalized_alias": normalized_text,
                    "active": alias.get("active", True),
                }
            )
        keys = [(x["normalized_alias"].casefold(), x["alias_type"]) for x in normalized]
        if len(set(keys)) != len(keys):
            errors.append(
                {
                    "row": row,
                    "field": "aliases",
                    "message": "This standard column already has that alias and type.",
                }
            )
        result["alias_records"] = normalized
    if kind == "canonical" and (result.get("field_type") == "vector") != bool(
        result.get("vector_target_template")
    ):
        errors.append(
            {
                "row": row,
                "field": "vector_target_template",
                "message": "Vector fields need a template; scalar fields must not have one.",
            }
        )
    if errors:
        invalid(errors)
    if kind == "canonical" and "default_lob_target_id" not in value:
        result.pop("default_lob_target_id", None)
    return result


def serialize_snapshot(snapshot):
    """Exclude timestamps/UUIDs so equivalent configuration always hashes identically."""
    ordered = {
        key: sorted(rows, key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=True))
        for key, rows in snapshot.items()
    }
    text = json.dumps(ordered, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_import(content: bytes, format: str):
    if len(content) > 5 * 1024 * 1024:
        invalid([{"row": 0, "field": "file", "message": "Catalogue imports are limited to 5 MiB."}])
    lob_records = []
    try:
        text = content.decode("utf-8-sig")
        if format == "json":
            data = json.loads(text)
            records = data.get("canonical_columns") if isinstance(data, dict) else data
            if isinstance(data, dict):
                lob_records = data.get("lob_targets", [])
        elif format == "csv":
            reader = csv.DictReader(io.StringIO(text, newline=""))
            if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError("CSV needs unique column names.")
            records = list(reader)
            for record in records:
                if None in record or any(value is None for value in record.values()):
                    raise ValueError("CSV rows must match the header width.")
                for key in LIST_FIELDS:
                    record[key] = record.get(key, "").split("|") if record.get(key) else []
                boolean = record.get("active", "true").lower().strip()
                record["active"] = {"true": True, "false": False}.get(boolean, boolean)
        else:
            raise ValueError("Choose csv or json.")
        if not isinstance(records, list) or not 1 <= len(records) <= 5000:
            raise ValueError("Include between 1 and 5,000 standard columns.")
        if not isinstance(lob_records, list) or len(records) + len(lob_records) > 5000:
            raise ValueError("lob_targets must be an array. The combined limit is 5,000 records.")
    except (ValueError, UnicodeError, csv.Error, RecursionError) as error:
        invalid([{"row": 0, "field": "file", "message": f"Invalid import: {error}"}])
    canonicals, targets, errors = [], [], []
    for source, validated, kind, key in (
        (records, canonicals, "canonical", "canonical_id"),
        (lob_records, targets, "lob", "lob_target_id"),
    ):
        identifiers = set()
        for row, record in enumerate(source, 1):
            try:
                item = validate_record(record, kind, row)
            except HTTPException as error:
                errors.extend(error.detail)
                continue
            identifier = item[key].casefold()
            if identifier in identifiers:
                errors.append(
                    {"row": row, "field": key, "message": f"Duplicate {key} in import."}
                )
            identifiers.add(identifier)
            validated.append(item)
    if errors:
        invalid(errors)
    return canonicals, targets


def render_csv(records, fields):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, quoting=csv.QUOTE_ALL)
    writer.writeheader()
    writer.writerows(
        {
            key: "|".join(record[key])
            if isinstance(record[key], list)
            else str(record[key]).lower()
            if isinstance(record[key], bool)
            else record[key]
            for key in fields
        }
        for record in records
    )
    return stream.getvalue()

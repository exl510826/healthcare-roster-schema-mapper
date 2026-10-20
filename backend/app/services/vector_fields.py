"""Resolve repeating business fields without inference or fixed slot catalogues."""

import hashlib
import re

from app.db.catalogue import get_record, list_lobs, rows
from app.normalization.headers import normalize_header


def occurrence_from_header(raw_header):
    text = normalize_header(str(raw_header or ""))
    numbers = {int(n) for n in re.findall(r"(?<!\d)(\d+)(?!\d)", text)}
    named = {
        value
        for word, value in {
            "primary": 1,
            "first": 1,
            "secondary": 2,
            "second": 2,
            "tertiary": 3,
            "third": 3,
        }.items()
        if word in text.split()
    }
    explicit = numbers | named
    if not explicit and any(w in text.split() for w in ("addl", "additional")):
        explicit = {3}
    if len(explicit) != 1:
        raise ValueError("Vector occurrence is missing or ambiguous. Enter an occurrence number.")
    value = explicit.pop()
    if not 1 <= value <= 9223372036854775807:
        raise ValueError(
            "Vector occurrence must be a positive whole number within SQL bigint range."
        )
    return value


def validate_template(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,97}_\*", value))


def ensure_vector_target(connection, canonical_id, raw_header="", occurrence=None):
    column = get_record(connection, canonical_id)
    template = column.get("vector_target_template")
    if (
        not column["active"]
        or column.get("field_type") != "vector"
        or not validate_template(template)
    ):
        raise ValueError("Choose an active vector field with a configured target template.")
    number = occurrence_from_header(raw_header) if occurrence is None else occurrence
    if type(number) is not int or not 1 <= number <= 9223372036854775807:
        raise ValueError(
            "Vector occurrence must be a positive whole number within SQL bigint range."
        )
    base = get_record(connection, column["default_lob_target_id"], "lob")
    if not base["active"] or base["lob_target_name"] != template:
        raise ValueError("The vector's default target must be its active wildcard template.")
    identifier = "vector." + hashlib.sha256(f"{canonical_id}:{number}".encode()).hexdigest()
    # The transaction lock serializes only this occurrence, without changing catalogue versions.
    connection.execute(
        """DECLARE @r int; EXEC @r=sys.sp_getapplock @Resource=?,
        @LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;
        IF @r<0 THROW 51030,'Vector target is busy. Retry.',1;""",
        identifier,
    )
    existing = rows(
        connection, "SELECT * FROM agent_mapper.lob_targets WHERE lob_target_id=?", identifier
    )
    if existing:
        if not existing[0]["active"]:
            raise ValueError("This vector occurrence is inactive. Review its configuration.")
        return existing[0]
    name = template.replace("*", str(number))
    connection.execute(
        """INSERT INTO agent_mapper.lob_targets
        (lob_target_id,lob_target_name,lob,entity,state,active,output_schema_id,
         output_data_type,vector_canonical_id,vector_occurrence)
        VALUES (?,?,?,?,?,1,?,?,?,?)""",
        identifier,
        name,
        base["lob"],
        base["entity"],
        base["state"],
        base["output_schema_id"],
        base["output_data_type"],
        canonical_id,
        number,
    )
    return get_record(connection, identifier, "lob")


def resolve_vector_rows(connection, records, headers):
    by_header = {h["source_header_id"]: h for h in headers}
    vectors = {
        c["canonical_id"]: c
        for c in rows(
            connection,
            "SELECT canonical_id,default_lob_target_id,vector_target_template "
            "FROM agent_mapper.canonical_columns "
            "WHERE field_type='vector' AND active=1",
        )
    }
    if not vectors:
        return records
    targets = {t["lob_target_id"]: t for t in list_lobs(connection)}
    result = []
    for original in records:
        row = dict(original)
        canonical = row.get("standardized_col_id")
        if canonical in vectors and row.get("processing_status") == "done":
            try:
                target = row.get("lob_target_id")
                if not target or target == vectors[canonical]["default_lob_target_id"]:
                    instance = ensure_vector_target(
                        connection, canonical, by_header[row["source_header_id"]]["raw_header"]
                    )
                else:
                    instance = targets.get(target, {})
                    if instance.get("vector_canonical_id") != canonical or not instance["active"]:
                        raise ValueError(
                            "Choose a concrete occurrence belonging to this vector field."
                        )
                row.update(
                    lob_target_id=instance["lob_target_id"],
                    lob_target_name=instance["lob_target_name"],
                    provenance_json={
                        **(row.get("provenance_json") or {}),
                        "vector_target_resolution": {
                            "template": vectors[canonical]["vector_target_template"],
                            "occurrence": instance["vector_occurrence"],
                            "lob_target_name": instance["lob_target_name"],
                        },
                    },
                )
            except ValueError as error:
                row.update(
                    lob_target_id=None,
                    lob_target_name=None,
                    error=str(error),
                    status="needs_review",
                )
        result.append(row)
    return result

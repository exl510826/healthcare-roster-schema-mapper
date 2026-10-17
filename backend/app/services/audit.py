"""Allowlisted governance snapshots and truthful event classification."""

from fastapi.encoders import jsonable_encoder

MAPPING_FIELDS = (
    "source_header_id",
    "standardized_col_id",
    "lob_target_id",
    "tier_used",
    "reasoning_summary",
    "status",
    "confidence",
    "catalogue_version_id",
    "revision_number",
    "reviewed_at",
    "provenance_json",
)


def mapping_snapshot(record):
    return jsonable_encoder({key: record.get(key) for key in MAPPING_FIELDS})


def mapping_event(previous, current):
    if current["status"] == "no_mapping":
        return "mapping_no_mapping"
    if (
        previous
        and previous["status"] in ("approved", "rejected", "no_mapping")
        and current["status"] == "draft"
    ):
        return "mapping_reopened"
    if current["status"] in ("approved", "rejected"):
        return "mapping_" + current["status"]
    return "mapping_updated" if previous else "mapping_created"


def configuration_events(before, after, kind):
    """One entity edit can include distinct alias/applicability changes in its operation."""
    events = []
    key = "canonical_id" if kind == "canonical" else "lob_target_id"
    entity = "canonical_column" if kind == "canonical" else "lob_target"
    prefix = "canonical" if kind == "canonical" else "lob_target"
    fields = (
        (
            "canonical_id",
            "canonical_name",
            "description",
            "business_definition",
            "domain",
            "data_type",
            "negative_keywords",
            "example_values",
            "active",
            "default_lob_target_id",
        )
        if kind == "canonical"
        else ("lob_target_id", "lob_target_name", "lob", "entity", "state", "active")
    )
    old = {field: before[field] for field in fields} if before else None
    new = {field: after[field] for field in fields}
    if old != new:
        suffix = (
            "created"
            if old is None
            else ("reactivated" if new["active"] else "deactivated")
            if old["active"] != new["active"]
            else "updated"
        )
        events.append((entity, after[key], prefix + "_" + suffix, old, new))
    if kind == "canonical":
        previous = {alias["alias_id"]: alias for alias in before["alias_records"]} if before else {}
        for alias in after["alias_records"]:
            prior = previous.get(alias["alias_id"])
            selected = ("alias_text", "normalized_alias", "alias_type", "active", "canonical_id")
            old_alias = {field: prior[field] for field in selected} if prior else None
            new_alias = {field: alias[field] for field in selected}
            if old_alias != new_alias:
                event = (
                    "alias_created"
                    if prior is None
                    else "alias_deactivated"
                    if prior["active"] and not alias["active"]
                    else "alias_updated"
                )
                events.append(("canonical_alias", alias["alias_id"], event, old_alias, new_alias))
        old_lobs = before["valid_lob_target_ids"] if before else []
        if old_lobs != after["valid_lob_target_ids"]:
            events.append(
                (
                    "canonical_lob_applicability",
                    after[key],
                    "applicability_updated",
                    {"valid_lob_target_ids": old_lobs},
                    {"valid_lob_target_ids": after["valid_lob_target_ids"]},
                )
            )
    return events

import re


def default_config():
    types = ("string", "integer", "decimal", "date", "datetime", "boolean", "unknown", "identifier")
    matrix = {
        f"{source}:{target}": (
            "review" if "unknown" in (source, target) else "pass" if source == target else "review"
        )
        for source in types
        for target in types
    }
    matrix.update(
        {
            "date:datetime": "pass",
            "integer:decimal": "pass",
            "date:identifier": "block",
            "datetime:identifier": "block",
            "boolean:date": "block",
            "boolean:datetime": "block",
            "date:boolean": "block",
            "datetime:boolean": "block",
        }
    )
    return {
        "rule_set_version": "guardrails-v1",
        "datatype_matrix_version": "datatype-v1",
        "negative_keyword_policy_version": "negative-v1",
        "datatype_matrix": matrix,
        "negative_keyword_severity": "review",
        "allowed_alternative_severity": "pass",
        "overrideable_rules": ["duplicate_canonical", "negative_keywords", "lob_alternative"],
        "context_rules": {},
        "maximum_false_mapping_rate": 0.01,
        "eligible_confidence_threshold": None,
        "calibration": None,
        "calibration_status": "insufficient_labelled_data",
    }


def normalize_text(value):
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def result(rule, severity="pass", code="valid", summary="Check passed.", metadata=None):
    return {
        "rule_id": rule,
        "rule_version": "1",
        "result": severity,
        "reason_code": code,
        "reason_summary": summary,
        "metadata": metadata or {},
    }


def evaluate_guardrails(proposal, facts, config):
    """Pure, complete rules over authoritative facts, without model calls or scores."""
    canonical_id = proposal.get("standardized_col_id")
    negative = canonical_id is None
    canonical = facts.get("canonical") or {}
    provenance = proposal.get("provenance_json") or {}
    checks = []

    def check(rule, valid, message, severity="block", metadata=None):
        checks.append(
            result(
                rule,
                "pass" if valid else severity,
                "valid" if valid else rule + "_failed",
                message,
                metadata,
            )
        )

    check(
        "source_freshness",
        facts.get("source_current", False),
        "Source header must belong to the current extraction.",
    )
    check(
        "memory_conflict",
        not facts.get("memory_conflict", False),
        "An unresolved approved-memory conflict prevents approval.",
    )
    check(
        "catalogue_version",
        facts.get("catalogue_current", False),
        "New or edited mappings require the current catalogue version.",
    )
    check(
        "semantic_provenance",
        facts.get("semantic_valid", False),
        "Semantic evidence must be authentic and valid for this recommendation.",
    )
    check(
        "no_mapping",
        not negative or proposal.get("lob_target_id") is None,
        "Clear the standard column and LOB target when choosing NO_VALID_MAPPING.",
    )
    check(
        "output_schema",
        facts.get("output_schema_valid", True),
        "Final output column must belong to the source file's configured output schema.",
    )
    if negative:
        return checks
    check(
        "canonical_validity",
        bool(canonical.get("active")),
        "Choose a standard column that exists and is active.",
    )
    source_type = facts.get("source_type", "unknown")
    target_type = canonical.get("data_type", "unknown")
    # Catalogue may identify IDs as string; do not infer business types from names.
    severity = config["datatype_matrix"].get(f"{source_type}:{target_type}", "review")
    checks.append(
        result(
            "datatype_compatibility",
            severity,
            "datatype_" + severity,
            f"Source datatype {source_type}; canonical datatype {target_type}.",
            {
                "source_type": source_type,
                "canonical_type": target_type,
                "matrix_version": config["datatype_matrix_version"],
            },
        )
    )
    header = " " + normalize_text(facts.get("raw_header", "")) + " "
    triggered = [
        word
        for word in canonical.get("negative_keywords", [])
        if normalize_text(word) and " " + normalize_text(word) + " " in header
    ]
    checks.append(
        result(
            "negative_keywords",
            config["negative_keyword_severity"] if triggered else "pass",
            "negative_keyword_conflict" if triggered else "valid",
            "Canonical negative keyword matched the header."
            if triggered
            else "No negative keyword conflict.",
            {"matched_keywords": triggered, "version": config["negative_keyword_policy_version"]},
        )
    )
    info = facts.get("lob_default", {})
    target = proposal.get("lob_target_id")
    check(
        "lob_default",
        bool(info.get("default_lob_target_id")),
        "The standard column must have exactly one active, allowed default LOB target.",
    )
    check(
        "lob_target_allowed",
        bool(target and target in info.get("allowed_lob_target_ids", [])),
        "Choose an active LOB target allowed for this standard column.",
    )
    checks.append(
        result(
            "lob_alternative",
            config["allowed_alternative_severity"]
            if target != info.get("default_lob_target_id")
            else "pass",
            "allowed_alternative" if target != info.get("default_lob_target_id") else "default",
            "Final target is an allowed alternative."
            if target != info.get("default_lob_target_id")
            else "Default LOB target retained.",
        )
    )
    if canonical.get("field_type") == "vector":
        check(
            "vector_target",
            facts.get("vector_target_valid", False),
            "Vector fields need a concrete target. Wildcards cannot be approved.",
        )
        check(
            "vector_target_unique",
            not facts.get("vector_target_duplicate", False),
            "Two columns use the same vector target. Choose distinct occurrences.",
        )
    check(
        "duplicate_canonical",
        not facts.get("duplicate", False),
        "Multiple source headers propose this canonical in the active sheet.",
        "review",
    )
    restrictions = config.get("context_rules", {}).get(canonical_id, {})
    context = facts.get("context", {})
    invalid = [
        key for key, allowed in restrictions.items() if allowed and context.get(key) not in allowed
    ]
    check(
        "context_applicability",
        not invalid,
        "Configured canonical context restrictions must match.",
        metadata={"mismatched_fields": invalid},
    )
    # Historical advice attached to a human correction is retained, not used as confidence.
    if provenance.get("recommendation_evidence") == "historical":
        checks.append(
            result(
                "historical_advice",
                "review",
                "human_correction",
                "Original AI advice is historical; review the human correction.",
            )
        )
    return checks


def apply_overrides(checks, overrides, config):
    requested = {item["rule_id"]: item for item in overrides}
    if len(requested) != len(overrides):
        raise ValueError("A rule may only be overridden once.")
    for rule, item in requested.items():
        check = next((value for value in checks if value["rule_id"] == rule), None)
        if not check or check["result"] != "review" or rule not in config["overrideable_rules"]:
            raise ValueError("Only configured, currently triggered soft rules may be overridden.")
        if not item["reason"].strip():
            raise ValueError("An override reason is required.")
    return [
        {
            **item,
            "result": "pass",
            "original_result": "review",
            "override_reason": requested[item["rule_id"]]["reason"].strip(),
            "override_result": "pass",
        }
        if item["rule_id"] in requested
        else item
        for item in checks
    ]


def decide_policy_outcome(checks, confidence, threshold):
    if any(item["result"] == "block" for item in checks):
        return "blocked"
    if any(item["result"] == "review" for item in checks):
        return "needs_review"
    return (
        "eligible"
        if confidence is not None and threshold is not None and confidence >= threshold
        else "needs_review"
    )

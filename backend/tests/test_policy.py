import pytest

from app.policy.calibration import calibrate_confidence, fit_calibration, wilson_upper
from app.policy.evaluation import evaluate_policy, policy_metrics
from app.policy.rules import (
    apply_overrides,
    decide_policy_outcome,
    default_config,
    evaluate_guardrails,
)
from app.policy.store import validate_config


def facts(**changes):
    return {
        "source_current": True,
        "catalogue_current": True,
        "semantic_valid": True,
        "source_type": "string",
        "canonical": {"active": True, "data_type": "string"},
        "lob_default": {
            "default_lob_target_id": "demo",
            "allowed_lob_target_ids": ["demo", "alternative"],
        },
        **changes,
    }


def proposal(**changes):
    return {
        "standardized_col_id": "member",
        "lob_target_id": "demo",
        "tier_used": "jev",
        "provenance_json": {"jev_model": "test-v1", "jev_probability": 0.99},
        **changes,
    }


def test_all_guardrails_pass_and_remain_review_without_calibration():
    checks = evaluate_guardrails(proposal(), facts(), default_config())
    assert all(row["result"] == "pass" for row in checks)
    assert all(
        set(row)
        == {"rule_id", "rule_version", "result", "reason_code", "reason_summary", "metadata"}
        for row in checks
    )
    assert decide_policy_outcome(checks, None, None) == "needs_review"


@pytest.mark.parametrize(
    "flag,rule",
    [
        ("source_current", "source_freshness"),
        ("catalogue_current", "catalogue_version"),
        ("semantic_valid", "semantic_provenance"),
    ],
)
def test_hard_freshness_provenance_rules(flag, rule):
    checks = evaluate_guardrails(proposal(), facts(**{flag: False}), default_config())
    assert next(item for item in checks if item["rule_id"] == rule)["result"] == "block"
    assert decide_policy_outcome(checks, 1, 0.1) == "blocked"


@pytest.mark.parametrize("canonical", [None, {"active": False}, {}])
def test_missing_inactive_canonical_blocks(canonical):
    checks = evaluate_guardrails(proposal(), facts(canonical=canonical), default_config())
    assert decide_policy_outcome(checks, 1, 0.5) == "blocked"


@pytest.mark.parametrize(
    "source,target,expected",
    [
        ("date", "date", "pass"),
        ("date", "datetime", "pass"),
        ("integer", "decimal", "pass"),
        ("integer", "string", "review"),
        ("unknown", "date", "review"),
        ("boolean", "date", "block"),
        ("date", "identifier", "block"),
    ],
)
def test_versioned_datatype_matrix(source, target, expected):
    checks = evaluate_guardrails(
        proposal(),
        facts(source_type=source, canonical={"active": True, "data_type": target}),
        default_config(),
    )
    assert (
        next(item for item in checks if item["rule_id"] == "datatype_compatibility")["result"]
        == expected
    )


@pytest.mark.parametrize("severity", ["review", "block"])
def test_negative_keywords_use_token_boundaries_and_configured_severity(severity):
    config = {**default_config(), "negative_keyword_severity": severity}

    def check(header):
        return next(
            item
            for item in evaluate_guardrails(
                proposal(),
                facts(
                    raw_header=header,
                    canonical={
                        "active": True,
                        "data_type": "string",
                        "negative_keywords": ["member"],
                    },
                ),
                config,
            )
            if item["rule_id"] == "negative_keywords"
        )

    assert check("member_term_date")["result"] == severity
    assert check("membership_date")["result"] == "pass"


@pytest.mark.parametrize(
    "target,expected",
    [("demo", "pass"), ("alternative", "pass"), ("inactive", "block"), (None, "block")],
)
def test_lob_final_selection_and_default_invariant(target, expected):
    checks = evaluate_guardrails(proposal(lob_target_id=target), facts(), default_config())
    assert (
        next(item for item in checks if item["rule_id"] == "lob_target_allowed")["result"]
        == expected
    )
    missing = evaluate_guardrails(proposal(), facts(lob_default={}), default_config())
    assert decide_policy_outcome(missing, 1, 0) == "blocked"


def test_duplicate_reviews_but_memory_conflict_blocks():
    checks = evaluate_guardrails(proposal(), facts(duplicate=True), default_config())
    assert decide_policy_outcome(checks, 1, 0) == "needs_review"
    checks = evaluate_guardrails(
        proposal(), facts(duplicate=True, memory_conflict=True), default_config()
    )
    assert decide_policy_outcome(checks, 1, 0) == "blocked"


def test_context_and_negative_mapping_rules():
    config = {**default_config(), "context_rules": {"member": {"state": ["TX"]}}}
    checks = evaluate_guardrails(proposal(), facts(context={"state": "NY"}), config)
    assert decide_policy_outcome(checks, 1, 0) == "blocked"
    negative = evaluate_guardrails(
        proposal(standardized_col_id=None, lob_target_id=None), facts(canonical=None), config
    )
    assert all(item["result"] == "pass" for item in negative)
    assert decide_policy_outcome(negative, None, None) == "needs_review"


def test_only_supported_soft_override_with_reason():
    checks = evaluate_guardrails(proposal(), facts(duplicate=True), default_config())
    overridden = apply_overrides(
        checks,
        [{"rule_id": "duplicate_canonical", "reason": "Reviewed legitimate alternate field"}],
        default_config(),
    )
    assert (
        next(item for item in overridden if item["rule_id"] == "duplicate_canonical")[
            "original_result"
        ]
        == "review"
    )
    for request in (
        [{"rule_id": "duplicate_canonical", "reason": " "}],
        [{"rule_id": "memory_conflict", "reason": "ignore"}],
    ):
        with pytest.raises(ValueError):
            apply_overrides(checks, request, default_config())


def labelled(group, count=500, correct=True):
    return [
        {
            "group": group + str(index),
            "proposal": proposal(),
            "correct": correct,
            "guardrail_result": "pass",
        }
        for index in range(count)
    ]


def test_calibration_uses_training_labels_and_validates_target():
    fitted = fit_calibration(labelled("train"), labelled("validation"), 0.01)
    assert fitted["status"] == "validated" and fitted["threshold"] == 1
    assert fitted["tradeoffs"][0]["false_mapping_rate_upper_95"] < 0.01
    assert calibrate_confidence(proposal(), fitted["calibration"]) == 1
    assert (
        calibrate_confidence(
            proposal(provenance_json={"jev_model": "changed", "jev_probability": 0.99}),
            fitted["calibration"],
        )
        is None
    )
    assert calibrate_confidence(proposal(tier_used="manual"), fitted["calibration"]) is None
    assert (
        calibrate_confidence(
            proposal(
                provenance_json={
                    "jev_model": "test-v1",
                    "jev_probability": 0.99,
                    "recommendation_evidence": "historical",
                }
            ),
            fitted["calibration"],
        )
        is None
    )


def test_insufficient_or_inaccurate_calibration_cannot_grant_eligibility():
    for training, validation in [
        (labelled("t", 3), labelled("v", 3)),
        (labelled("t"), labelled("v", correct=False)),
    ]:
        fitted = fit_calibration(training, validation, 0.01)
        assert fitted["threshold"] is None
        assert calibrate_confidence(proposal(), fitted["calibration"]) is None
    with pytest.raises(ValueError):
        fit_calibration(labelled("same"), labelled("same"), 0.01)


def test_unseen_source_and_bin_cannot_borrow_validated_eligibility():
    other = [
        {
            **row,
            "proposal": proposal(
                provenance_json={"jev_model": "unseen-v2", "jev_probability": 0.99}
            ),
        }
        for row in labelled("other-training")
    ]
    fitted = fit_calibration(labelled("training") + other, labelled("validation"), 0.01)
    assert fitted["status"] == "validated"
    assert calibrate_confidence(other[0]["proposal"], fitted["calibration"]) is None


def test_memory_uses_empirical_source_reliability_and_slm_requires_model_digest():
    train, validation = labelled("memory-train"), labelled("memory-validation")
    for row in train + validation:
        row["proposal"] = proposal(tier_used="tier_0", provenance_json={})
    fitted = fit_calibration(train, validation, 0.01)
    assert calibrate_confidence(train[0]["proposal"], fitted["calibration"]) == 1
    assert (
        calibrate_confidence(
            proposal(
                tier_used="slm",
                provenance_json={
                    "slm_model": "qwen3:8b",
                    "prompt_version": "v1",
                    "model_confidence_raw": 1,
                },
            ),
            fitted["calibration"],
        )
        is None
    )


@pytest.mark.parametrize(
    "severity,confidence,threshold,outcome",
    [
        ("pass", 0.99, 0.9, "eligible"),
        ("pass", 0.8, 0.9, "needs_review"),
        ("pass", None, 0.9, "needs_review"),
        ("review", 1, 0.9, "needs_review"),
        ("block", 1, 0.9, "blocked"),
    ],
)
def test_outcome_precedence(severity, confidence, threshold, outcome):
    assert decide_policy_outcome([{"result": severity}], confidence, threshold) == outcome


def test_pooled_validation_cannot_hide_unsupported_eligible_bins():
    training, validation = labelled("train"), labelled("validation")
    for row in training[250:] + validation[250:]:
        row["proposal"] = proposal(
            provenance_json={"jev_model": "test-v1", "jev_probability": 0.85}
        )
    fitted = fit_calibration(training, validation, 0.01)
    assert fitted["threshold"] is None and fitted["status"] == "insufficient_labelled_data"


def test_policy_config_rejects_raw_threshold_and_hard_bypass():
    validate_config(default_config())
    for config in [
        {**default_config(), "eligible_confidence_threshold": 0.9},
        {**default_config(), "overrideable_rules": ["memory_conflict"]},
    ]:
        with pytest.raises(ValueError):
            validate_config(config)


def test_offline_report_has_held_out_metrics_and_no_guessed_threshold():
    report = evaluate_policy(labelled("small", 3), default_config())
    assert report["selected_threshold"] is None
    metrics = policy_metrics(labelled("test"), default_config())
    assert metrics["eligible_coverage"] == 0 and metrics["needs_review_rate"] == 1
    assert metrics["brier_score"] is None and metrics["approval_precision_eligible"] is None
    assert "retrieval miss" in metrics["error_categories"]
    assert wilson_upper(0, 500) < 0.01

"""Simple source/version-partitioned reliability bins and held-out validation."""

import math

from app.reasoning.provenance import digest


def source_identity(proposal):
    provenance = proposal.get("provenance_json") or {}
    source = proposal.get("tier_used", "manual")
    version = (
        provenance.get("jev_model")
        if source == "jev"
        else ":".join(
            str(provenance.get(key) or "")
            for key in ("slm_model", "slm_model_revision", "prompt_version")
        )
        if source == "slm"
        else "memory-v1"
        if source.startswith("tier_")
        else "manual"
    )
    raw = (
        provenance.get("jev_probability")
        if source == "jev"
        else provenance.get("model_confidence_raw")
        if source == "slm"
        else None
    )
    return source + ":" + str(version), raw


def calibration_score(proposal):
    identity, raw = source_identity(proposal)
    source = proposal.get("tier_used", "manual")
    provenance = proposal.get("provenance_json") or {}
    if source.startswith("tier_"):
        # Source-only empirical reliability, not a fabricated raw probability.
        return 0.5
    if source == "slm" and not provenance.get("slm_model_revision"):
        return None
    if source == "jev" and provenance.get("jev_model") in {None, "", "jev-latest"}:
        return None
    return raw


def calibrate_confidence(proposal, calibration):
    identity, raw = source_identity(proposal)
    raw = calibration_score(proposal)
    provenance = proposal.get("provenance_json") or {}
    if not calibration or provenance.get("recommendation_evidence") == "historical":
        return None
    if (
        not isinstance(raw, (float, int))
        or isinstance(raw, bool)
        or not math.isfinite(raw)
        or not 0 <= raw <= 1
    ):
        return None
    partition = calibration.get("partitions", {}).get(identity, {})
    bin_id = str(min(9, int(raw * 10)))
    return partition.get(bin_id, {}).get("confidence")


def wilson_upper(errors, count):
    if not count:
        return None
    z = 1.96
    p = errors / count
    return (
        p + z * z / (2 * count) + z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count))
    ) / (1 + z * z / count)


def fit_calibration(training, validation, maximum_false_mapping_rate):
    """Training and validation are separate sheet groups; never fit on validation labels."""
    if {row["group"] for row in training} & {row["group"] for row in validation}:
        raise ValueError("Calibration and validation groups overlap.")
    if not 0 <= maximum_false_mapping_rate <= 1:
        raise ValueError("Maximum false-mapping rate must be between zero and one.")
    partitions = {}
    for row in training:
        identity, raw = source_identity(row["proposal"])
        raw = calibration_score(row["proposal"])
        if (
            isinstance(raw, (int, float))
            and not isinstance(raw, bool)
            and math.isfinite(raw)
            and 0 <= raw <= 1
        ):
            bucket = partitions.setdefault(identity, {}).setdefault(str(min(9, int(raw * 10))), [])
            bucket.append(bool(row["correct"]))
    fitted = {
        identity: {
            key: {"count": len(values), "confidence": sum(values) / len(values)}
            for key, values in bins.items()
            if len(values) >= 20
        }
        for identity, bins in partitions.items()
    }
    fitted = {
        key: value
        for key, value in fitted.items()
        if sum(item["count"] for item in value.values()) >= 100
    }
    calibration = {
        "method": "reliability_bins_v1",
        "partitions": fitted,
        "dataset_hash": digest({"training": training, "validation": validation}),
        "training_count": len(training),
        "validation_count": len(validation),
    }
    tradeoffs = []
    scores = [(row, calibrate_confidence(row["proposal"], calibration)) for row in validation]
    observed = {score for _, score in scores if score is not None}
    # Diagnostic operating points only when calibration is unavailable; never activated.
    for threshold in sorted(observed or {0.80, 0.90, 0.93, 0.97}):
        eligible = [
            row
            for row, score in scores
            if score is not None
            and score >= threshold
            and row.get("guardrail_result", "pass") == "pass"
        ]
        errors = sum(not row["correct"] for row in eligible)
        # Require independent validation support for each source/version used at threshold.
        identities = {source_identity(row["proposal"])[0] for row in eligible}
        supported = all(
            sum(source_identity(row["proposal"])[0] == identity for row in eligible) >= 100
            and wilson_upper(
                sum(
                    not row["correct"]
                    for row in eligible
                    if source_identity(row["proposal"])[0] == identity
                ),
                sum(source_identity(row["proposal"])[0] == identity for row in eligible),
            )
            <= maximum_false_mapping_rate
            for identity in identities
        )
        bins = {
            (
                source_identity(row["proposal"])[0],
                str(min(9, int(calibration_score(row["proposal"]) * 10))),
            )
            for row in eligible
        }
        for identity, bin_id in bins:
            evidence = [
                row
                for row in eligible
                if source_identity(row["proposal"])[0] == identity
                and str(min(9, int(calibration_score(row["proposal"]) * 10))) == bin_id
            ]
            supported = (
                supported
                and len(evidence) >= 20
                and wilson_upper(sum(not row["correct"] for row in evidence), len(evidence))
                <= maximum_false_mapping_rate
            )
        upper = wilson_upper(errors, len(eligible))
        tradeoffs.append(
            {
                "threshold": threshold,
                "eligible_count": len(eligible),
                "eligible_coverage": len(eligible) / len(validation) if validation else 0,
                "false_mapping_rate": errors / len(eligible) if eligible else None,
                "false_mapping_rate_upper_95": upper,
                "validated": bool(
                    supported and upper is not None and upper <= maximum_false_mapping_rate
                ),
            }
        )
    chosen = next((item["threshold"] for item in tradeoffs if item["validated"]), None)
    # Without validated operating point no partition may grant eligibility.
    if chosen is None:
        calibration["partitions"] = {}
    else:
        # A validated source cannot lend eligibility to an unseen source or bin.
        verified = {}
        for identity, bins in fitted.items():
            selected = {}
            for bin_id, entry in bins.items():
                evidence = [
                    row
                    for row in validation
                    if source_identity(row["proposal"])[0] == identity
                    and calibration_score(row["proposal"]) is not None
                    and str(min(9, int(calibration_score(row["proposal"]) * 10))) == bin_id
                ]
                if len(evidence) >= 20 and (
                    entry["confidence"] < chosen
                    or wilson_upper(sum(not row["correct"] for row in evidence), len(evidence))
                    <= maximum_false_mapping_rate
                ):
                    selected[bin_id] = entry
            if selected:
                verified[identity] = selected
        calibration["partitions"] = verified
    return {
        "calibration": calibration,
        "threshold": chosen,
        "tradeoffs": tradeoffs,
        "status": "validated" if chosen is not None else "insufficient_labelled_data",
    }

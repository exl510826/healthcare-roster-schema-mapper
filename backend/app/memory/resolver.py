"""Pure, ordered resolution. Agreement is unanimous; conflicts are terminal."""

from collections import Counter

from app.memory.filename_context import context_key
from app.memory.fingerprints import calculate_multiset_overlap

REASONS = {
    "tier_0": "Previously approved for this exact structure and column position.",
    "tier_1": "Previously approved within the same roster context.",
    "tier_2": "Previously approved in sufficiently similar roster structures.",
    "tier_3": "Human-reviewed entry in the curated mapping registry.",
}


def outcome(entry):
    return (entry["decision_kind"], entry.get("canonical_id"), entry.get("lob_target_id"))


def usable(entry, catalogue):
    if not entry.get("active"):
        return False
    if entry["decision_kind"] == "no_mapping":
        return entry.get("canonical_id") is None and entry.get("lob_target_id") is None
    canonical = next(
        (
            c
            for c in catalogue["canonical_columns"]
            if c["canonical_id"] == entry.get("canonical_id")
        ),
        None,
    )
    lob = next(
        (
            target
            for target in catalogue["lob_targets"]
            if target["lob_target_id"] == entry.get("lob_target_id")
        ),
        None,
    )
    allowed = {
        p["lob_target_id"]
        for p in catalogue["applicability"]
        if p["canonical_id"] == entry.get("canonical_id") and p["active"]
    }
    return bool(
        canonical
        and canonical["active"]
        and lob
        and lob["active"]
        and (
            not allowed
            or lob["lob_target_id"] in allowed
            or canonical.get("field_type") == "vector"
            and lob.get("vector_canonical_id") == canonical["canonical_id"]
        )
        and (canonical.get("field_type") != "vector" or bool(lob.get("vector_occurrence")))
    )


def agreement(entries, tier, extra=None):
    if not entries:
        return {"resolution": "no_match", "tier": tier}
    entries = sorted(
        entries, key=lambda item: str(item.get("memory_entry_id", item.get("tier3_mapping_id")))
    )
    outcomes = sorted({outcome(entry) for entry in entries}, key=str)
    evidence = {"support_count": len(entries), **(extra or {})}
    if len(outcomes) > 1:
        return {
            "resolution": "conflict",
            "tier": tier,
            "reasoning_summary": "Memory conflict — manual review required",
            "outcomes": [
                {"decision_kind": kind, "canonical_id": canonical, "lob_target_id": lob}
                for kind, canonical, lob in outcomes
            ],
            "evidence": evidence,
        }
    kind, canonical, lob = outcomes[0]
    provenance = {"source": "memory", "tier": tier, "decision_kind": kind, **evidence}
    if tier == "tier_3":
        provenance.update(
            tier3_mapping_id=str(entries[0]["tier3_mapping_id"]),
            scope={field: entries[0].get(field) for field in ("lob", "state", "provider_name")},
        )
    else:
        provenance["memory_entry_ids"] = [str(entry["memory_entry_id"]) for entry in entries]
        provenance["structure_fingerprint_ids"] = sorted(
            {str(entry["structure_fingerprint_id"]) for entry in entries}
        )
    return {
        "resolution": "matched",
        "tier": tier,
        "decision_kind": kind,
        "standardized_col_id": canonical,
        "lob_target_id": lob,
        "reasoning_summary": REASONS[tier],
        "evidence": evidence,
        "provenance": provenance,
    }


def resolve_memory_mapping(headers, fingerprint, context, memory, registry, catalogue, threshold):
    trusted = [entry for entry in memory if usable(entry, catalogue)]
    production = [entry for entry in registry if usable(entry, catalogue)]
    duplicates = Counter(header["normalized_header"] for header in headers)
    results = []
    for header in sorted(headers, key=lambda item: item["column_index"]):
        name = header["normalized_header"]
        # Never use the current header's own decision to corroborate itself.
        available = [
            entry
            for entry in trusted
            if str(entry["source_header_id"]).lower() != header["source_header_id"]
        ]
        trace = []
        exact = [
            entry
            for entry in available
            if entry["exact_structure_hash"] == fingerprint["exact_structure_hash"]
            and entry["column_index"] == header["column_index"]
            and entry["normalized_header"] == name
        ]
        result = agreement(exact, "tier_0")
        trace.append({"tier": "tier_0", "resolution": result["resolution"]})
        if result["resolution"] == "no_match" and (duplicates[name] > 1 or not name):
            result = {
                "resolution": "skipped",
                "tier": None,
                "reasoning_summary": "Duplicate or blank normalized header requires "
                "exact structure evidence or manual review.",
            }
            trace += [{"tier": f"tier_{tier}", "resolution": "skipped"} for tier in (1, 2, 3)]
        elif result["resolution"] == "no_match":
            key = context_key(context)
            result = (
                agreement(
                    [
                        entry
                        for entry in available
                        if entry["normalized_header"] == name and context_key(entry) == key
                    ],
                    "tier_1",
                )
                if key
                else {"resolution": "skipped", "tier": "tier_1"}
            )
            trace.append({"tier": "tier_1", "resolution": result["resolution"]})
            if result["resolution"] in {"no_match", "skipped"}:
                similar = []
                scores = []
                for entry in available:
                    if entry["normalized_header"] == name:
                        score = calculate_multiset_overlap(
                            fingerprint["multiset"], entry["multiset"]
                        )
                        if score >= threshold:
                            similar.append(entry)
                            scores.append(score)
                result = agreement(
                    similar, "tier_2", {"structure_overlap_score": min(scores)} if scores else None
                )
                trace.append({"tier": "tier_2", "resolution": result["resolution"]})
                if result["resolution"] == "no_match":
                    scoped = [
                        entry
                        for entry in production
                        if entry["normalized_header"] == name
                        and all(
                            not entry.get(field)
                            or str(entry[field]).casefold()
                            == str(context.get(field) or "").casefold()
                            for field in ("lob", "state", "provider_name")
                        )
                    ]
                    specificity = max(
                        (
                            sum(
                                bool(entry.get(field))
                                for field in ("lob", "state", "provider_name")
                            )
                            for entry in scoped
                        ),
                        default=-1,
                    )
                    result = agreement(
                        [
                            entry
                            for entry in scoped
                            if sum(
                                bool(entry.get(field))
                                for field in ("lob", "state", "provider_name")
                            )
                            == specificity
                        ],
                        "tier_3",
                    )
                    trace.append({"tier": "tier_3", "resolution": result["resolution"]})
        results.append({"source_header_id": header["source_header_id"], **result, "trace": trace})
    return {
        "suggestions": results,
        "summary": {
            **{
                f"tier_{tier}": sum(
                    row["resolution"] == "matched" and row.get("tier") == f"tier_{tier}"
                    for row in results
                )
                for tier in range(4)
            },
            "conflicts": sum(row["resolution"] == "conflict" for row in results),
            "unresolved": sum(row["resolution"] in {"skipped", "no_match"} for row in results),
        },
    }

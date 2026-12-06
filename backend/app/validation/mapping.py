from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field
from typing_extensions import NotRequired, TypedDict

LookupId = Annotated[str, Field(strict=True, min_length=1, max_length=80)]
RuleOverride = TypedDict(
    "RuleOverride",
    {
        "rule_id": LookupId,
        "reason": Annotated[str, Field(strict=True, min_length=1, max_length=500)],
    },
    closed=True,
)
DecisionInput = TypedDict(
    "DecisionInput",
    {
        "source_header_id": UUID,
        "standardized_col_id": LookupId | None,
        "lob_target_id": LookupId | None,
        "status": Literal["draft", "approved", "rejected", "no_mapping"],
        "revision_number": NotRequired[Annotated[int, Field(strict=True, ge=0)]],
        "accept_memory": NotRequired[Annotated[bool, Field(strict=True)]],
        "accept_semantic": NotRequired[Annotated[bool, Field(strict=True)]],
        "accept_ai": NotRequired[Annotated[bool, Field(strict=True)]],
        "recommendation_token": NotRequired[
            Annotated[str, Field(strict=True, min_length=100, max_length=20000)]
        ],
        "lob_target_override": NotRequired[Annotated[bool, Field(strict=True)]],
        "policy_version_id": NotRequired[UUID],
        "rule_overrides": NotRequired[Annotated[list[RuleOverride], Field(max_length=10)]],
    },
    closed=True,
)
SaveDecisions = TypedDict(
    "SaveDecisions",
    {
        "decisions": Annotated[list[DecisionInput], Field(min_length=1, max_length=512)],
        "approval_mode": NotRequired[Literal["individual", "bulk"]],
    },
    closed=True,
)


def apply_status_transition(request: dict, previous: dict | None, now: datetime) -> dict:
    status = request["status"]
    changed = previous is not None and any(
        request[key] != previous[key] for key in ("standardized_col_id", "lob_target_id")
    )
    # A changed reviewed mapping must be saved as a fresh draft before re-approval.
    if (
        status != "no_mapping"
        and previous
        and previous["status"] in {"approved", "rejected", "no_mapping"}
        and changed
    ):
        status = "draft"
    reasoning = {
        "draft": "Manually selected by user.",
        "approved": "Manually selected by user.",
        "rejected": "Mapping rejected by user.",
        "no_mapping": "User selected NO_VALID_MAPPING.",
    }[status]
    reviewed = None
    if status in {"approved", "rejected", "no_mapping"}:
        reviewed = (
            previous["reviewed_at"]
            if previous and not changed and previous["status"] == status and previous["reviewed_at"]
            else now
        )
    return {
        **request,
        "status": status,
        "tier_used": "manual",
        "confidence": None,
        "reasoning_summary": reasoning,
        "reviewed_at": reviewed,
    }


def validate_mapping_decision(
    request: dict, header_ids: set[str], canonical_ids: set[str], lob_ids: set[str]
) -> dict:
    decision = {**request, "source_header_id": str(request["source_header_id"]).lower()}
    if (
        sum(bool(decision.get(key)) for key in ("accept_memory", "accept_semantic", "accept_ai"))
        > 1
    ):
        raise ValueError("Choose only one memory, semantic or AI selection intent.")
    if decision.get("accept_ai") and not decision.get("recommendation_token"):
        raise ValueError("AI acceptance requires a verified recommendation token.")
    if decision.get("accept_semantic") and decision["status"] == "no_mapping":
        raise ValueError("NO_VALID_MAPPING is a human decision, not a semantic candidate.")
    if decision["source_header_id"] not in header_ids:
        raise ValueError(
            "A source header does not belong to this extracted file/sheet. Reload the workspace."
        )
    canonical, lob = decision["standardized_col_id"], decision["lob_target_id"]
    if decision["status"] == "no_mapping":
        if canonical is not None or lob is not None:
            raise ValueError("Clear the standard column and LOB target when choosing NO_VALID_MAPPING.")
        return decision
    if (
        canonical is None
        and lob is None
        and decision["status"] == "draft"
        and (decision.get("accept_memory") or decision.get("accept_ai"))
    ):
        # Only the save service may accept this after revalidating a negative suggestion.
        return decision
    if canonical is None or lob is None:
        raise ValueError(
            "Choose both a standard column and a LOB target before saving or reviewing."
        )
    if canonical not in canonical_ids:
        raise ValueError(
            "The selected standard column is missing or inactive. Choose an active column."
        )
    if lob not in lob_ids:
        raise ValueError("The selected LOB target is missing or inactive. Choose an active target.")
    return decision

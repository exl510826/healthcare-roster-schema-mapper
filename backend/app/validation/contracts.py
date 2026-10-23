from collections.abc import Callable
from datetime import datetime
from typing import Literal

from pydantic import TypeAdapter
from typing_extensions import NotRequired, TypedDict

CanonicalColumn = TypedDict(
    "CanonicalColumn",
    {
        "canonical_id": str,
        "canonical_name": str,
        "description": str,
        "domain": str,
        "data_type": str,
        "active": bool,
        "is_synthetic": bool,
        "created_at": datetime,
        "updated_at": datetime,
    },
)
LobTarget = TypedDict(
    "LobTarget",
    {
        "lob_target_id": str,
        "lob_target_name": str,
        "output_schema_id": NotRequired[str | None],
        "vector_canonical_id": NotRequired[str | None],
        "vector_occurrence": NotRequired[int | None],
        "ordinal_position": NotRequired[int | None],
        "output_data_type": NotRequired[str | None],
        "lob": str,
        "entity": str | None,
        "state": str | None,
        "active": bool,
        "is_synthetic": bool,
        "created_at": datetime,
        "updated_at": datetime,
    },
)
MappingRequest = TypedDict(
    "MappingRequest",
    {
        "source_header": str,
        "candidate_canonical_ids": list[str],
    },
)
MappingResult = TypedDict(
    "MappingResult",
    {
        "canonical_id": Literal["NO_VALID_MAPPING"],
        "status": Literal["needs_review"],
        "provider": Literal["mock"],
        "explanation": str,
    },
)
MappingProvider = Callable[[MappingRequest], MappingResult]


def validate_mapping_request(request: MappingRequest) -> MappingRequest:
    return TypeAdapter(MappingRequest).validate_python(request, strict=True)

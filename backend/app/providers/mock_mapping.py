from app.validation.contracts import MappingRequest, MappingResult, validate_mapping_request


def mock_map_header(request: MappingRequest) -> MappingResult:
    validate_mapping_request(request)
    return {
        "canonical_id": "NO_VALID_MAPPING",
        "status": "needs_review",
        "provider": "mock",
        "explanation": "No inference was performed. Human review is required.",
    }

import pytest
from fastapi import HTTPException

from app.services.catalogue import validate_record
from app.services.vector_fields import occurrence_from_header, validate_template


@pytest.mark.parametrize(
    "header,number",
    [
        ("Language 1", 1),
        ("Language3", 3),
        ("Language_2500", 2500),
        ("Primary Specialty", 1),
        ("Secondary Specialty", 2),
        ("Addl Specialty", 3),
        ("Additional Specialty", 3),
        ("Additional Specialty 47", 47),
        ("Third Specialty", 3),
        ("Specialty 1048576", 1048576),
        ("Language 0007", 7),
    ],
)
def test_numbered_and_named_occurrences(header, number):
    assert occurrence_from_header(header) == number


@pytest.mark.parametrize(
    "header",
    [
        "Language",
        "Specialty",
        "Language 0",
        "Primary Specialty 2",
        "Language 1 2",
        "Primary Secondary Specialty",
        "Language 9223372036854775808",
    ],
)
def test_ambiguous_occurrences_require_review(header):
    with pytest.raises(ValueError):
        occurrence_from_header(header)


def test_template_configuration_is_separate_from_datatype():
    value = {
        "canonical_id": "vector.language",
        "canonical_name": "PROVIDER_LANGUAGE",
        "domain": "Provider",
        "data_type": "string",
        "field_type": "vector",
        "vector_target_template": "Provider_language_*",
    }
    assert validate_record(value)["field_type"] == "vector"
    for changes in [
        {"field_type": "scalar"},
        {"vector_target_template": None},
        {"vector_target_template": "*"},
        {"vector_target_template": "Name_*_*"},
    ]:
        with pytest.raises(HTTPException):
            validate_record({**value, **changes})
    assert validate_template("Specialty_*")
    assert not validate_template("Specialty_3")

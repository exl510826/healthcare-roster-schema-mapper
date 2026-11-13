import json

from app.output_schema.catalogue import load_manifest, transformation_rules
from app.output_schema.v2_amendments import (
    address_context_fields,
    amendment_fields,
    canonical_record,
)
from app.semantic.hybrid import bm25_index, bm25_rank


def test_v2_additions_are_complete_scalar_pairs_with_explicit_types():
    fields = amendment_fields()
    records = [canonical_record(field) for field in fields]
    assert len(records) == len({r["canonical_id"] for r in records}) == 9
    assert len({r["default_lob_target_id"] for r in records}) == 9
    assert all(r["field_type"] == "scalar" and not r["vector_target_template"] for r in records)
    assert all(r["canonical_id"].startswith("medicaid.v2.") for r in records)
    assert all(r["valid_lob_target_ids"] == [r["default_lob_target_id"]] for r in records)
    by_name = {r["canonical_name"]: r for r in records}
    assert by_name["DIRECTORY_PRINT_INDICATOR"]["data_type"] == "boolean"
    assert by_name["AGE_RESTRICTIONS"]["data_type"] == "string"
    assert by_name["BILLING_ZIP_CODE"]["data_type"] == "string"
    assert by_name["BILLING_COUNTY_CODE"]["data_type"] == "string"


def test_billing_aliases_do_not_use_generic_service_address_labels():
    records = [canonical_record(field) for field in amendment_fields()]
    index = bm25_index(records)
    for record in records:
        for alias in record["aliases"]:
            assert bm25_rank(alias, index)[0]["canonical_id"] == record["canonical_id"]
    assert all(
        "billing" in alias.lower() or "bill to" in alias.lower()
        for r in records
        if r["canonical_name"].startswith("BILLING_")
        for alias in r["aliases"]
    )


def test_new_transformation_rules_preserve_age_ranges_and_yes_no_values():
    for field in amendment_fields():
        rules = transformation_rules(
            {"standardized_col_name": field["canonical_name"], "data_type": field["data_type"]}
        )
        assert rules["trim"]
        if field["data_type"] == "string":
            assert rules["preserve_identifier"] and rules["boolean_values"] is None
        else:
            assert rules["boolean_values"]["y"] is True
            assert rules["boolean_values"]["no"] is False
        json.dumps(rules)


def test_frozen_v1_names_and_output_targets_remain_unchanged():
    pairs = {r["standardized_col_name"]: r["lob_target"] for r in load_manifest()}
    assert len(pairs) == 33
    assert pairs["PROVIDER_ENTITY_TYPE"] == "ProviderType"
    assert pairs["PROVIDER_TAX_ID"] == "TaxID"
    assert not ({r["canonical_name"] for r in amendment_fields()} & pairs.keys())


def test_service_address_context_has_precise_practice_line_2_alias():
    fields = address_context_fields()
    assert len(fields) == 7
    assert "Practice Address 2" in fields["provider_address_line_2"]["aliases"]
    assert all("billing" in f["definition"].lower() for f in fields.values())
    assert all("billing" not in a.lower() for f in fields.values() for a in f["aliases"])

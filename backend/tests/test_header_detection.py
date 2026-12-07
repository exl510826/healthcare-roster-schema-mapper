"""Header-ranking regressions. These tests never open SQL or call a model."""

import csv
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import ingestion
from app.db.catalogue import header_detection_labels
from app.extraction.header_labels import HEALTHCARE_LABELS
from app.extraction.header_row import detect_header_row, label_match
from app.ingestion_config import load_ingestion_settings
from app.parsing.excel import read_excel_rows


@pytest.mark.parametrize(
    "label",
    [
        "NPI", "Rendering NPI", "Medicaid Id", "MEDICAID_ID", "Medicare-ID", "SSN",
        "Tax Identification Number", "PTAN", "NCPDP ID", "Medicare Beneficiary Identifier",
        "Language 1", "Language3", "Language_42", "Language 100000",
        "Primary Specialty", "Secondary Specialty", "Addl Specialty", "Additional Specialty 7",
    ],
)
def test_complete_healthcare_labels_and_occurrences(label):
    assert label_match(label, HEALTHCARE_LABELS)[0]


@pytest.mark.parametrize(
    "text",
    [
        "Instructions: include the provider NPI below",
        "Medicaid Provider Roster", "Please include NPI and Medicaid ID",
        "English", "Cardiology", "0123456789", "NPIblah", '=HYPERLINK("NPI")',
    ],
)
def test_keyword_substrings_values_and_formulas_are_not_labels(text):
    assert not label_match(text, HEALTHCARE_LABELS)[0]


def test_actual_mixed_scalar_vector_sample_now_selects_row_one():
    sample = (
        Path(__file__).resolve().parents[2]
        / "docs/examples/vector-fields/MEDICAID_TX_RMIXVEC01_ExampleClinic_20261020T100000.csv"
    )
    with sample.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    before = deepcopy(rows)
    result = detect_header_row(rows, 25)
    assert result["suggested_header_row"] == 0
    assert result["detection_status"] == "confident"
    best = result["candidate_scores"][0]
    assert best["score"] == 0.9083
    assert "12 of 12 filled cells match known column labels." in best["reasons"]
    assert "4 numbered column labels recognized." in best["reasons"]
    assert "3 following rows look like records." in best["reasons"]
    assert rows == before  # Slot 42 and identifier leading zeroes are never rewritten.


@pytest.mark.parametrize(
    "rows,expected",
    [
        ([["NPI", "First Name"], ["0123456789", "Asha"], ["0234567890", "Ravi"]], 0),
        ([["Medicaid roster"], [], ["Instructions: supply NPI, SSN and Medicaid ID"],
          ["NPI", "Medicaid ID", "SSN"], ["0123456789", "000123", "000-00-0000"]], 3),
        ([["NPI"], [], ["NPI", "First Name", "Language 1", "Language 2"],
          ["0123456789", "Asha", "English", "Hindi"]], 2),
        ([["Name", "Address", "Address", "", "DOB"],
          ["Asha", "Road A", "Suite 1", "", "1980-01-01"],
          ["Ravi", "Road B", "Suite 2", "", "1981-01-01"]], 0),
        ([["First Name", "Last Name", "Specialty", "Language 1"],
          ["Asha", "Example", "Cardiology", "English"],
          ["Ravi", "Sample", "Pediatrics", "Hindi"]], 0),
        ([["NPI", "Email", "Phone", "DOB"], ["0123456789", "demo@example.test",
          "(555) 010-1234", "1980-01-01"]], 0),
        ([["NPI", "DOB"], [], ["0123456789", "1980-01-01"]], 0),
        ([["Medicaid ID", "NPI", "SSN"], ["000123", "0123456789", "000-00-0000"]], 0),
    ],
)
def test_clear_scenarios(rows, expected):
    result = detect_header_row(rows, 25)
    assert result["suggested_header_row"] == expected
    assert result["detection_status"] == "confident"


@pytest.mark.parametrize(
    "rows",
    [
        [["One", "Two"], ["Three", "Four"]],
        [[123, 456], [789, 101]],
        [["NPI", "First Name"], ["NPI", "First Name"]],
        [["NPI", "First Name"]],
        [["NPI"]],
        [["Unfamiliar Label A", "Unfamiliar Label B"], ["Asha", "Ravi"]],
        [["Medicaid NPI SSN Medicare ID instructions for the provider roster"]],
    ],
)
def test_insufficient_or_competing_evidence_stays_ambiguous(rows):
    result = detect_header_row(rows, 25)
    assert result["detection_status"] == "ambiguous"


def test_custom_catalogue_aliases_help_without_becoming_required():
    rows = [["Roster Link Key", "Panel Label"], ["000123", "Alpha"], ["000456", "Beta"]]
    assert detect_header_row(rows, 25)["detection_status"] == "ambiguous"
    result = detect_header_row(rows, 25, ["Roster Link Key", "Panel Label"])
    assert result["suggested_header_row"] == 0
    assert result["detection_status"] == "confident"


@pytest.mark.parametrize(
    "filename,expected,status",
    [
        ("normal_headers.xlsx", 0, "confident"),
        ("header_on_row_4.xlsx", 3, "confident"),
        ("duplicate_headers.xlsx", 0, "confident"),
        ("blank_headers.xlsx", 0, "ambiguous"),
    ],
)
def test_real_excel_fixtures_preserve_header_and_review_paths(filename, expected, status):
    path = Path(__file__).parent / "fixtures" / filename
    rows, _ = read_excel_rows(path, "Roster", 30, 512)
    result = detect_header_row(rows, 25)
    assert result["suggested_header_row"] == expected
    assert result["detection_status"] == status


def test_each_cell_gets_only_one_label_vote_even_with_repeated_aliases():
    rows = [["Medicaid ID", "Language42"], ["000123", "English"]]
    assert detect_header_row(rows, 25) == detect_header_row(
        rows, 25, ["Medicaid ID", "MEDICAID_ID", "Medicaid-ID", "Language", "Language"]
    )


def descriptive_rows():
    headers = json.loads(
        (Path(__file__).parent / "fixtures/descriptive_headers.json").read_text(encoding="utf-8")
    )
    record = [
        "0000000001", "DemoFirst", "DemoLast", "TEST-MCD-001", "Test Road", "Test City",
        "TX", "00001", "207Q00000X", "2020-01-01", "2027-01-01", "Yes",
        "demo@example.test", "TEST-BATCH", "(555) 010-0101", "1980-01-01",
    ]
    return [["Synthetic descriptive roster"], ["Instructions: provide NPI and Medicaid ID below"],
            [], headers, record, record, record]


def test_actual_descriptive_header_text_wins_without_copying_source_records():
    rows = descriptive_rows()
    original = deepcopy(rows)
    result = detect_header_row(rows, 25)
    assert result["suggested_header_row"] == 3
    assert result["detection_status"] == "confident"
    best = result["candidate_scores"][0]
    assert best["score"] >= 0.90
    assert "14 long field descriptions recognized as labels." in best["reasons"]
    assert "15 of 16 filled cells match known column labels." in best["reasons"]
    assert rows == original
    assert "\n" in rows[3][15]
    assert rows[4][0] == "0000000001"


@pytest.mark.parametrize(
    "description",
    [
        "National Provider Identifier (NPI) assigned to the rendering healthcare practitioner "
        "or provider organization within the enrollment roster",
        "Legal First Name of the Individual Healthcare Practitioner Currently Enrolled "
        "in the State Medicaid Program",
        "Two-Letter State or Jurisdiction Abbreviation Associated with the Provider's "
        "Primary Medicaid Service Location",
        "Individual Rendering Provider's Date of Birth\n"
        "(only when legitimately required for enrollment under applicable privacy controls)",
    ],
)
def test_long_field_names_are_label_evidence(description):
    from app.extraction.header_row import row_signals

    signal = row_signals([description], HEALTHCARE_LABELS)
    assert signal["known"] == signal["descriptive"] == 1
    assert signal["narrative"] == 0


@pytest.mark.parametrize(
    "instruction",
    [
        "Instructions: provide National Provider Identifier and Medicaid ID for all rows below",
        "Please include First Name, Last Name, NPI and SSN in the following enrollment records",
        "NPI must be provided for every provider record in the Medicaid enrollment file",
        "Medicaid ID should be provided for every provider record in the following roster",
        "This file contains NPI and provider first name details "
        "for the Medicaid enrollment program",
    ],
)
def test_long_instructions_remain_negative_evidence(instruction):
    from app.extraction.header_row import row_signals

    signal = row_signals([instruction], HEALTHCARE_LABELS)
    assert signal["known"] == signal["descriptive"] == 0
    assert signal["narrative"] == 1


def test_full_width_instructions_do_not_win_over_long_descriptive_headers():
    rows = descriptive_rows()
    rows[1] = [
        "NPI must be provided for every provider record in the Medicaid enrollment file"
    ] * 16
    result = detect_header_row(rows, 25)
    assert result["suggested_header_row"] == 3
    assert result["detection_status"] == "confident"


def test_exact_long_catalogue_aliases_are_not_rejected_for_length():
    alias = "The local reference label " + "custom " * 12
    assert label_match(alias, {alias.strip().lower()})[0]


def test_bounds_versions_determinism_and_no_source_values_in_evidence():
    rows = [["NPI", "First Name"], ["0123456789", "PRIVATE_EXAMPLE"]] * 20
    first = detect_header_row(rows, 2)
    assert first == detect_header_row(rows, 2)
    assert all(c["row_index"] < 2 and 0 <= c["score"] <= 1 for c in first["candidate_scores"])
    assert first["scoring_version"] == "header-evidence-v3"
    assert first["label_version"] == "us-healthcare-labels-v2"
    assert "PRIVATE_EXAMPLE" not in str(first)
    assert detect_header_row(rows, 0)["detection_status"] == "no_candidate"
    assert detect_header_row([[None, ""], []], 25)["detection_status"] == "no_candidate"


def test_label_lookup_only_reads_active_definitions_and_aliases():
    connection = MagicMock()
    connection.execute.return_value.fetchall.return_value = [("NPI",), ("Roster Link Key",)]
    assert header_detection_labels(connection) == ["NPI", "Roster Link Key"]
    sql = connection.execute.call_args.args[0]
    assert sql.startswith("SELECT ") and "a.active=1 AND c.active=1" in sql
    connection.commit.assert_not_called()


@pytest.mark.parametrize("confirmed", [False, True])
def test_preview_exposes_evidence_and_preserves_saved_confirmation(monkeypatch, confirmed):
    from app.services import sheet_workflow

    file_id = "10000000-0000-0000-0000-000000000001"
    sheet_id = "20000000-0000-0000-0000-000000000001"
    file = {"sheets": [{"source_sheet_id": sheet_id, "current_extraction_revision": 1,
                        "selected_header_row": 1 if confirmed else None}]}
    monkeypatch.setattr(ingestion, "get_source_file", lambda *_: file)
    monkeypatch.setattr(ingestion, "read_rows", lambda *_: (
        [["Roster Link Key", "Panel Label"], ["000123", "Alpha"]], False
    ))
    monkeypatch.setattr(sheet_workflow, "state_for", lambda *_: {
        "confirmed_revision": 1 if confirmed else None, "rejected": False
    })
    lookup = MagicMock(return_value=["Roster Link Key", "Panel Label"])
    monkeypatch.setattr(ingestion, "header_detection_labels", lookup)
    app = FastAPI()
    app.include_router(
        ingestion.create_ingestion_router(MagicMock(), load_ingestion_settings({}), MagicMock())
    )
    with TestClient(app) as client:
        response = client.get(f"/api/files/{file_id}/sheets/{sheet_id}/preview")
    assert response.status_code == 200
    result = response.json()
    if confirmed:
        assert result["suggested_header_row"] == 1
        assert result["suggestion_source"] == "confirmed_header"
        assert result["candidate_scores"] == []
        lookup.assert_not_called()
    else:
        assert result["suggested_header_row"] == 0
        assert result["candidate_scores"][0]["reasons"]
        assert result["candidate_scores"][0]["components"]["known_labels"] == 0.3
        lookup.assert_called_once()

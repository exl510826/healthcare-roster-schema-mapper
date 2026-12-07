import json
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from app.file_splitter.planning import parse_pdi_name, pdi_rules, plan_workbook
from app.file_splitter.workbooks import plan_upload, store_split_output
from app.ingestion_config import load_ingestion_settings
from app.main import create_app
from app.parsing.files import store_upload, stored_path

PDI_NAME = "MDCD_CO_DLG_17_SyntheticClinic_ALL_123456_20261207.xlsx"


@pytest.fixture
def workbook_path(tmp_path):
    book = Workbook()
    for name in ("ADDS", "Add Facility", "TERMS", "ACT One", "ACT Two", "Hidden"):
        sheet = book.create_sheet(name)
        sheet.append(["NPI", "First Name", "Last Name", "City", "State", "ZIP", "Phone", "Type"])
        sheet.append(["0123456789", "Sample", "Example", "Test City", "CO", "01234", None, "=1+1"])
        sheet["A1"].font = Font(bold=True, color="005596")
        sheet["A2"].number_format = "@"
        sheet.column_dimensions["A"].width = 24
        sheet.row_dimensions[2].height = 19
        sheet.merge_cells("A4:B4")
        sheet.freeze_panes = "B2"
    book["Hidden"].sheet_state = "veryHidden"
    book.create_sheet("Instructions").append(["Review the roster"])
    book.create_sheet("Empty")
    book.active.title = "CONTROL"
    book.active.append(["Synthetic control"])
    path = tmp_path / PDI_NAME
    book.save(path)
    book.close()
    return path


@pytest.fixture
def settings(tmp_path):
    return load_ingestion_settings({"UPLOAD_STORAGE_DIR": str(tmp_path / "uploads")})


def test_pdi_grouping_and_reopened_workbook(workbook_path, settings, tmp_path):
    config = tmp_path / "splitter.json"
    config.write_text(
        json.dumps(
            {
                "MDCD_CO_DLG_17": {
                    "department": "Testing",
                    "sheets": [
                        {
                            "sheet_names": "ACT One, ACT Two",
                            "change_type": "ACT",
                            "entity_type": "INDIVIDUAL",
                        }
                    ],
                }
            }
        ),
        encoding="utf-8",
    )
    settings["splitter_config"] = config
    with workbook_path.open("rb") as stream:
        source = store_upload(stream, PDI_NAME, settings)
    plan, pdi, department = plan_upload(source, settings, keep_workbook=True)
    assert department == "Testing"
    assert pdi["context"]["lob"] == "MEDICAID"
    assert [entry["change_type"] for entry in plan["outputs"]] == ["ADD", "TERM", "ACT", "ACT"]
    assert len({entry["filename"] for entry in plan["outputs"]}) == 4
    assert plan["control_sheets"] == ["CONTROL"]
    assert {row["sheet_name"] for row in plan["skipped_sheets"]} == {
        "CONTROL",
        "Hidden",
        "Instructions",
        "Empty",
    }
    output = plan["outputs"][0]
    assert output["sheet_names"] == ["ADDS", "Add Facility"]
    assert output["entity_type"] == "FACILITY"
    child = store_split_output(source, output, plan["control_sheets"], settings)
    saved = load_workbook(stored_path(settings["storage_dir"], child["stored_filename"]))
    try:
        assert saved.sheetnames == ["CONTROL", "ADDS", "Add Facility"]
        data = saved["ADDS"]
        assert data["A2"].value == "0123456789"
        assert data["H2"].value == "=1+1"
        assert data["A1"].font.bold
        assert data["A1"].font.color.rgb == "00005596"
        assert data["A2"].number_format == "@"
        assert data.column_dimensions["A"].width == 24
        assert data.row_dimensions[2].height == 19
        assert "A4:B4" in data.merged_cells
        assert data.freeze_panes == "B2"
    finally:
        saved.close()


def test_non_all_workbook_and_validation():
    name = PDI_NAME.replace("ALL", "TERMS")
    pdi = parse_pdi_name(name)
    aliases, _ = pdi_rules(None, pdi["context"]["roster_id"])
    plan = plan_workbook(name, [("Control Sheet", True, 0), ("Terms", True, 8)], pdi, aliases)
    assert plan["status"] == "passed_through"
    assert plan["outputs"][0]["filename"] == name
    with pytest.raises(ValueError, match="VAL-CTRL-001"):
        plan_workbook(name, [("Terms", True, 8)], pdi, aliases)
    with pytest.raises(ValueError, match="VAL-DS-001"):
        plan_workbook(name, [("Control", True, 0), ("Terms", True, 7)], pdi, aliases)
    with pytest.raises(ValueError, match="VAL-03"):
        parse_pdi_name(name.replace("20261207", "20261301"))
    with pytest.raises(ValueError, match="VAL-FNAME-001"):
        parse_pdi_name(name.replace("123456", "badcase"))


def test_api_reports_specific_missing_control_error(workbook_path, settings):
    book = load_workbook(workbook_path)
    del book["CONTROL"]
    book.save(workbook_path)
    book.close()
    client = TestClient(create_app(connection_factory=object, ingestion_settings=settings))
    response = client.post(
        "/api/files",
        data={"splitter_mode": "auto"},
        files={"file": (PDI_NAME, workbook_path.read_bytes())},
    )
    assert response.status_code == 422
    assert response.json()["detail"].startswith("VAL-CTRL-001")
    assert list(settings["storage_dir"].iterdir()) == []


def test_api_does_not_publish_or_retain_files_when_sql_fails(workbook_path, settings, monkeypatch):
    effects = []

    @contextmanager
    def connection():
        yield object()

    def fail_second_insert(_connection, _metadata, *, commit):
        effects.append(commit)
        if len(effects) == 2:
            raise ValueError("Simulated failure saving the second child")

    monkeypatch.setattr("app.file_splitter.service.insert_source_file", fail_second_insert)
    client = TestClient(create_app(connection_factory=connection, ingestion_settings=settings))
    response = client.post(
        "/api/files",
        data={"splitter_mode": "auto"},
        files={"file": ("ordinary.xlsx", workbook_path.read_bytes())},
    )
    assert response.status_code == 422
    assert effects == [False, False]
    assert list(Path(settings["storage_dir"]).iterdir()) == []

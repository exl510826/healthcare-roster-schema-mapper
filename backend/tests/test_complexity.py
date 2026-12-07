import json
from datetime import date

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from app.complexity.layout import column_names, describe_layout, digest_columns, empty_sheet
from app.complexity.routing import choose_route, load_rules
from app.complexity.service import prepare_output
from app.ingestion_config import load_ingestion_settings
from app.parsing.files import store_upload, stored_path


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([["", None], [1, True]], True),
        ([["NPI", "Name"]], True),
        ([["NPI", "Name"], [" no\u00a0data "]], True),
        ([["NPI", "Name"], ["no data"], ["record"]], False),
        ([["Title"], [None], ["NPI", "Name"], ["001", "Example"]], False),
        ([["NPI", "Name"]] + [[None]] * 2000 + [["001", "Example"]], True),
    ],
)
def test_empty_sheet_rules(rows, expected):
    assert empty_sheet(iter(rows), ["no data"]) is expected


def test_layout_hash_and_version_transitions():
    assert column_names([" a\n b ", None, "c", None]) == ["a b", "", "c"]
    first = describe_layout({"Roster": ["A", "B"]})
    assert first["header_version"] == 1 and first["header_version_status"] == "NEW"
    identical = describe_layout({"Two": ["A", "B"], "One": ["A", "B"]}, (1, first["hash_key"]))
    assert identical["multiple_sheets_columns_identical_same_order"]
    assert identical["header_version_status"] == "EXISTING"
    legacy_hash = digest_columns(["One:A", "One:B", "Two:A", "Two:B"])
    assert (
        describe_layout({"One": ["A", "B"], "Two": ["A", "B"]}, (2, legacy_hash))["hash_key"]
        == legacy_hash
    )
    reversed_order = describe_layout({"One": ["A", "B"], "Two": ["B", "A"]}, (2, legacy_hash))
    assert reversed_order["multiple_sheets_columns_same_different_order"]
    assert reversed_order["header_version"] == 3
    subsets = describe_layout({"One": ["A", "B"], "Two": ["B"]})
    assert subsets["multiple_sheets_all_subsets_of_largest"]


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "scripts"
    folder.mkdir()
    settings = {
        **load_ingestion_settings({"UPLOAD_STORAGE_DIR": str(tmp_path / "uploads")}),
        "complexity_scripts_dir": folder,
    }
    workbook = Workbook()
    workbook.active.title = "Roster"
    workbook.active.append(["NPI", "First Name"])
    workbook.active.append(["0123456789", "Synthetic"])
    workbook.active["A1"].font = Font(family=34)
    workbook.create_sheet("CONTROL").append(["Keep"])
    workbook.create_sheet("Ignore this").append(["Ignore"])
    workbook.create_sheet("No Records").append(["NPI", "First Name"])
    file = tmp_path / "synthetic.xlsx"
    workbook.save(file)
    with file.open("rb") as stream:
        stored = store_upload(stream, file.name, settings)
    return stored, settings


ITEM = {"sheet_names": ["Roster", "Ignore this", "No Records"], "change_type": "ADD"}
CONTEXT = {
    "roster_id": "MDCD_CO_DLG_17",
    "roster_name": "Synthetic Clinic",
    "date": date(2026, 12, 7).isoformat(),
    "version": 1,
    "control_sheets": ["CONTROL"],
}


def test_simple_removes_empty_and_keyword_sheets_preserving_vendor_style(source):
    stored, settings = source
    config = {**load_rules(None), "avoid_sheet_keywords": ["ignore", "control"]}
    run = prepare_output(stored, ITEM, CONTEXT, config, settings, [])
    assert run["result"]["state"] == "ready"
    assert set(run["layouts"]) == {"Roster"}
    assert {row["sheet_name"] for row in run["result"]["removed_sheets"]} == {
        "Ignore this",
        "No Records",
    }
    prepared = stored_path(settings["storage_dir"], run["file"]["stored_filename"])
    book = load_workbook(prepared)
    try:
        assert book.sheetnames == ["Roster", "CONTROL"]
        assert book["Roster"]["A1"].font.family == 34
        assert book["Roster"]["A2"].value == "0123456789"
    finally:
        book.close()


def test_medium_and_invalid_routing(source, tmp_path):
    stored, settings = source
    config_path = tmp_path / "rules.json"
    config_path.write_text(json.dumps({"routes": {CONTEXT["roster_id"]: {"ADD": " medium "}}}))
    config = load_rules(config_path)
    held = prepare_output(stored, ITEM, CONTEXT, config, settings, [])
    assert held["result"]["state"] == "held"
    assert held["file"]["sheets"] == []
    with pytest.raises(ValueError, match="No complexity route"):
        choose_route(config, "other", "ADD")
    config_path.write_text('{"routes":{"AB":{"ADD":"MEDIUM","ADD":"SIMPLE"}}}')
    with pytest.raises(ValueError, match="duplicate keys"):
        load_rules(config_path)
    config_path.write_text(json.dumps({"routes": {CONTEXT["roster_id"]: {"ADD": "Unexpected"}}}))
    failed = prepare_output(stored, ITEM, CONTEXT, load_rules(config_path), settings, [])
    assert failed["result"]["state"] == "failed"
    assert "Unknown complexity" in failed["result"]["message"]


def test_complex_script_contract_sibling_and_failure(source):
    stored, settings = source
    script = settings["complexity_scripts_dir"] / "synthetic.py"
    script.write_text(
        """
import json
import shutil
import sys
from pathlib import Path

source, config, roster, date, version, destination = sys.argv[1:]
assert roster == "Synthetic Clinic"
assert (date, version) == ("2026-12-07", "1")
assert json.loads(Path(config).read_text()) == {"test": True}
shutil.copyfile(source, destination)
""",
        encoding="utf-8",
    )
    route = {"complexity": "COMPLEX", "script": script.name, "script_config": {"test": True}}
    config = {
        **load_rules(None),
        "avoid_sheet_keywords": ["ignore"],
        "routes": {CONTEXT["roster_id"]: {"ADD": route}},
    }
    ready = prepare_output(stored, ITEM, CONTEXT, config, settings, [])
    assert ready["result"]["state"] == "ready"
    assert ready["transformed"] is not None
    assert stored_path(settings["storage_dir"], ready["transformed"]).is_file()
    script.write_text("raise SystemExit(23)\n", encoding="utf-8")
    failed = prepare_output(stored, ITEM, CONTEXT, config, settings, [])
    assert failed["result"]["state"] == "failed"
    assert "exit 23" in failed["result"]["message"]
    assert failed["file"]["stored_filename"] == stored["stored_filename"]
    assert failed["file"]["sheets"] == []
    assert not list(settings["storage_dir"].glob("complexity-*"))

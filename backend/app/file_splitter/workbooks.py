from contextlib import contextmanager
from tempfile import TemporaryFile
from zipfile import ZipFile

from app.file_splitter.planning import parse_pdi_name, pdi_rules, plan_workbook, sheet_key
from app.parsing.excel import open_workbook
from app.parsing.files import store_upload, stored_path

MAX_SPLIT_WORK_BYTES = 256 * 1024 * 1024
MAX_SPLIT_WORKBOOK_BYTES = 64 * 1024 * 1024


def sheet_facts(workbook, settings, minimum):
    for sheet in workbook.worksheets:
        width = 0
        key = sheet_key(sheet.title)
        visible = sheet.sheet_state == "visible"
        if visible and "control" not in key and "instruction" not in key and key != "readme":
            for row in sheet.iter_rows(
                max_row=min(sheet.max_row or settings["max_rows"], settings["max_rows"]),
                max_col=min(sheet.max_column or settings["max_columns"], settings["max_columns"]),
                values_only=True,
            ):
                width = sum(value is not None and str(value).strip() != "" for value in row)
                if width >= minimum:
                    break
        yield sheet.title, visible, width


def plan_upload(source, settings, keep_workbook):
    filename = source["original_filename"]
    pdi = parse_pdi_name(filename)
    if source["file_type"] == "csv":
        return (
            {
                "status": "passed_through",
                "control_sheets": [],
                "skipped_sheets": [],
                "outputs": [
                    {
                        "filename": filename,
                        "sheet_names": ["CSV"],
                        "change_type": None,
                        "entity_type": None,
                    }
                ],
            },
            None,
            None,
        )
    path = stored_path(settings["storage_dir"], source["stored_filename"])
    aliases, department = (
        pdi_rules(settings.get("splitter_config"), pdi["context"]["roster_id"])
        if pdi
        else ({}, None)
    )
    with open_workbook(path) as workbook:
        facts = list(sheet_facts(workbook, settings, 8 if pdi else 1))
    plan = plan_workbook(filename, facts, pdi, aliases, keep_workbook=keep_workbook)
    if plan["status"] == "split":
        with ZipFile(path) as archive:
            size = sum(entry.file_size for entry in archive.infolist())
        if size > MAX_SPLIT_WORKBOOK_BYTES or size * len(plan["outputs"]) > MAX_SPLIT_WORK_BYTES:
            raise ValueError(
                "Workbook is too large to split with formatting. Divide it into smaller files."
            )
    return plan, pdi, department


@contextmanager
def split_stream(path, retain, data_sheets, *, data_only=False):
    # Keep the selected worksheets in the original workbook so styles, merged ranges,
    # dimensions, tables, validation and print settings remain associated with them.
    with TemporaryFile() as stream:
        with open_workbook(path, read_only=False, data_only=data_only) as workbook:
            for sheet in list(workbook.sheetnames):
                if sheet not in retain:
                    workbook.remove(workbook[sheet])
            workbook.active = workbook.sheetnames.index(data_sheets[0])
            workbook.save(stream)
        stream.seek(0)
        yield stream


def store_split_output(source, output, controls, settings):
    path = stored_path(settings["storage_dir"], source["stored_filename"])
    data_sheets = output["sheet_names"]
    with split_stream(path, set(data_sheets) | set(controls), data_sheets) as stream:
        return store_upload(stream, output["filename"], settings)

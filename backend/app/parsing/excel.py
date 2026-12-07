import posixpath
import re
from contextlib import contextmanager
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.styles.fonts import Font
from openpyxl.utils.exceptions import InvalidFileException

# Vendor workbooks can use font family values beyond openpyxl's default descriptor.
Font.family.max = 100


def validate_xlsx(path: Path, max_uncompressed_bytes: int) -> None:
    try:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if not {"[Content_Types].xml", "xl/workbook.xml"} <= names:
                raise ValueError("File is not a valid .xlsx workbook. Export it as Excel .xlsx.")
            if (
                len(entries) > 10000
                or sum(entry.file_size for entry in entries) > max_uncompressed_bytes
            ):
                raise ValueError(
                    "Expanded workbook exceeds the configured parsing limit. Split the workbook."
                )
            if any(entry.flag_bits & 1 for entry in entries):
                raise ValueError(
                    "Encrypted workbooks are unsupported. Upload an unencrypted .xlsx copy."
                )
            if any("vbaproject" in name.lower() for name in names):
                raise ValueError(
                    "Macro-enabled workbooks are unsupported. Save a macro-free .xlsx copy."
                )
            content_types = archive.read("[Content_Types].xml")
            if b"macroEnabled" in content_types:
                raise ValueError(
                    "Macro-enabled workbooks are unsupported. Save a macro-free .xlsx copy."
                )
    except BadZipFile:
        raise ValueError(
            "Workbook is corrupt or is not .xlsx content. Re-save it as .xlsx."
        ) from None


@contextmanager
def open_workbook(path: Path, *, read_only=True, data_only=False):
    workbook = None
    try:
        workbook = load_workbook(
            path, read_only=read_only, data_only=data_only, keep_links=False,
            rich_text=not read_only,
        )
        yield workbook
    except (
        BadZipFile,
        InvalidFileException,
        DefusedXmlException,
        KeyError,
        IndexError,
        TypeError,
        OverflowError,
        SyntaxError,
        ValueError,
    ) as error:
        if isinstance(error, ValueError) and str(error).startswith(("Sheet ", "Workbook ")):
            raise
        raise ValueError(
            "Workbook cannot be read. Re-save a valid, unencrypted .xlsx copy."
        ) from None
    finally:
        if workbook is not None:
            workbook.close()


def list_excel_sheets(path: Path) -> list[dict]:
    with open_workbook(path) as workbook:
        sheets = [
            {"sheet_name": sheet.title, "sheet_index": index}
            for index, sheet in enumerate(workbook.worksheets)
            if sheet.sheet_state == "visible"
        ]
        if not sheets:
            raise ValueError(
                "Workbook has no visible worksheets. Unhide a worksheet and upload again."
            )
        return sheets


def read_excel_rows(
    path: Path, sheet_name: str, limit: int, max_columns: int
) -> tuple[list[list], bool]:
    with open_workbook(path) as workbook:
        if sheet_name not in workbook.sheetnames:
            raise ValueError(
                "Sheet no longer exists in the stored workbook. Upload the workbook again."
            )
        sheet = workbook[sheet_name]
        width = sheet.max_column or bounded_sheet_width(path, sheet_name, limit + 1, max_columns)
        if width > max_columns:
            raise ValueError(f"Workbook exceeds the configured {max_columns}-column parsing limit.")
        # Explicit limits prevent manipulated worksheet dimensions creating huge ranges.
        rows = [
            list(row)
            for row in sheet.iter_rows(
                min_row=1,
                max_row=min(sheet.max_row or limit + 1, limit + 1),
                max_col=width,
                values_only=True,
            )
        ]
        # iter_rows with max_row pads short worksheets. Trim only trailing empty rows;
        # internal blank rows and their original positions remain intact.
        while rows and not any(value is not None for value in rows[-1]):
            rows.pop()
        truncated = len(rows) > limit
        return rows[:limit], truncated


def bounded_sheet_width(path, sheet_name, row_limit, max_columns):
    """Read physical coordinates before openpyxl allocates rows with missing dimensions."""
    with ZipFile(path) as archive:
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        sheet = next(
            item for item in workbook.findall(".//{*}sheet") if item.get("name") == sheet_name
        )
        relationship = next(value for key, value in sheet.attrib.items() if key.endswith("}id"))
        relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        target = next(
            item.get("Target") for item in relationships if item.get("Id") == relationship
        )
        member = posixpath.normpath(
            target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
        )
        width, position = 1, 0
        with archive.open(member) as stream:
            for event, element in ElementTree.iterparse(stream, events=("start", "end")):
                tag = element.tag.rsplit("}", 1)[-1]
                if event == "start" and tag == "row":
                    if int(element.get("r", "1")) > row_limit:
                        break
                    position = 0
                elif event == "start" and tag == "c":
                    coordinate = re.match(r"([A-Za-z]+)", element.get("r", ""))
                    if coordinate:
                        position = 0
                        for character in coordinate[1].upper():
                            position = position * 26 + ord(character) - 64
                            if position > max_columns:
                                raise ValueError(
                                    f"Workbook exceeds the configured {max_columns}-column "
                                    "parsing limit."
                                )
                    else:
                        position += 1
                    if position > max_columns:
                        raise ValueError(
                            f"Workbook exceeds the configured {max_columns}-column parsing limit."
                        )
                    width = max(width, position)
                if event == "end":
                    element.clear()
        return width

"""Generate small synthetic fixtures; never use real healthcare data."""

from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook

FIXTURES = Path(__file__).parent / "fixtures"


def save_workbook(name: str, rows: list[list]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Roster"
    for row in rows:
        sheet.append(row)
    workbook.save(FIXTURES / name)
    workbook.close()


def make_fixtures() -> None:
    FIXTURES.mkdir(exist_ok=True)
    save_workbook("normal_headers.xlsx", [["Name", "Age", "Active"], ["Synthetic One", 42, True]])
    save_workbook(
        "header_on_row_4.xlsx",
        [
            ["Synthetic roster"],
            [],
            ["Development only"],
            ["Name", "Age", "Active"],
            ["Synthetic One", 42, True],
        ],
    )
    save_workbook(
        "duplicate_headers.xlsx",
        [["Name", "Address", "Address"], ["Synthetic One", "Line 1", "Line 2"]],
    )
    save_workbook(
        "blank_headers.xlsx",
        [["Name", None, "DOB"], ["Synthetic One", "Context", date(1990, 1, 2)]],
    )
    save_workbook(
        "mixed_types.xlsx",
        [
            [
                "Text",
                "Integer",
                "Decimal",
                "Date",
                "Datetime",
                "Boolean",
                "Mixed",
                "Empty",
                "Formula",
            ],
            [
                "Synthetic",
                2,
                1.25,
                date(1990, 1, 2),
                datetime(2026, 1, 2, 10, 30),
                True,
                "text",
                None,
                "=1+1",
            ],
            [
                "Another",
                3,
                2.5,
                date(1991, 2, 3),
                datetime(2026, 2, 3, 11, 0),
                False,
                3,
                None,
                "=2+2",
            ],
        ],
    )
    workbook = Workbook()
    overview = workbook.active
    overview.title = "Overview"
    overview.append(["Synthetic development workbook"])
    sheet = workbook.create_sheet("Roster")
    sheet.append(["Synthetic roster"])
    sheet.append([])
    sheet.append(["Development only"])
    sheet.append([" Name ", "Address", "Address", None, "DOB"])
    for index in range(8):
        sheet.append(
            [
                f"Synthetic Person {index}",
                f"Address A{index}",
                f"Address B{index}",
                "x" * 150 if index == 0 else f"Context {index}",
                date(1990 + index, 1, 2),
            ]
        )
    empty = workbook.create_sheet("Empty")
    empty.append([])
    hidden = workbook.create_sheet("Hidden")
    hidden.sheet_state = "hidden"
    workbook.save(FIXTURES / "multiple_sheets.xlsx")
    workbook.close()
    (FIXTURES / "simple.csv").write_text(
        "Name,Age,Active\nSynthetic One,42,true\nSynthetic Two,37,false\n", encoding="utf-8"
    )
    (FIXTURES / "corrupt.xlsx").write_bytes(b"not an Excel workbook")
    (FIXTURES / "invalid_encoding.csv").write_bytes(b"Name\n\xff\xfe\n")
    (FIXTURES / "blank.csv").write_text("\n,,\n,,\n", encoding="utf-8")
    (FIXTURES / "one_column.csv").write_text(
        "Name\nSynthetic One\nSynthetic Two\n", encoding="utf-8"
    )


if __name__ == "__main__":
    make_fixtures()

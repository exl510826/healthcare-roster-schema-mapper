"""Synthetic transform for verifying that mapping uses prepared sheet identities."""

import sys

from openpyxl import load_workbook

source, _, _, _, _, output = sys.argv[1:]
book = load_workbook(source)
try:
    book["ADDS"].delete_rows(1)
    book["Add Facility"].title = "Facility after transform"
    book.save(output)
finally:
    book.close()

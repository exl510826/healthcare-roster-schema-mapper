"""Bounded CSV records; positional parsing preserves preambles and empty rows."""

import csv
import io
from itertools import islice
from pathlib import Path

import polars as pl


def csv_dialect(path: Path) -> csv.Dialect:
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            sample = stream.read(65536)
        if "\x00" in sample or any(ord(char) < 32 and char not in "\t\n\r" for char in sample):
            raise ValueError("CSV contains binary/control data. Export a plain UTF-8 CSV file.")
        try:
            return csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            return csv.excel
    except UnicodeDecodeError:
        raise ValueError(
            "CSV encoding is unreadable. Save the file as UTF-8 CSV and upload again."
        ) from None


def read_csv_rows(path: Path, limit: int, max_columns: int) -> tuple[list[list], bool]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            # Tokenize only a bounded prefix before using Polars. Its default rectangular
            # CSV assumptions can lose title/blank rows or reject a short preamble.
            rows = list(
                islice(csv.reader(stream, dialect=csv_dialect(path), strict=True), limit + 1)
            )
        truncated = len(rows) > limit
        rows = rows[:limit]
        width = max((len(row) for row in rows), default=0)
        if width > max_columns:
            raise ValueError(f"CSV exceeds the configured {max_columns}-column parsing limit.")
        if not width:
            return rows, truncated
        buffer = io.StringIO()
        csv.writer(buffer).writerows(row + [""] * (width - len(row)) for row in rows)
        frame = pl.read_csv(
            io.StringIO(buffer.getvalue()),
            has_header=False,
            infer_schema=False,
            try_parse_dates=False,
        ).fill_null("")
        return [list(row) for row in frame.iter_rows()], truncated
    except UnicodeDecodeError:
        raise ValueError(
            "CSV encoding is unreadable. Save the file as UTF-8 CSV and upload again."
        ) from None
    except (csv.Error, pl.exceptions.PolarsError):
        raise ValueError(
            "CSV is malformed or has an excessively large field. Re-export as UTF-8 CSV."
        ) from None


def validate_csv_encoding(path: Path) -> None:
    # Validate the entire file incrementally, without retaining source rows in memory.
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            while chunk := stream.read(65536):
                if "\x00" in chunk or any(
                    ord(char) < 32 and char not in "\t\n\r" for char in chunk
                ):
                    raise ValueError(
                        "CSV contains binary/control data. Export a plain UTF-8 CSV file."
                    )
    except UnicodeDecodeError:
        raise ValueError(
            "CSV encoding is unreadable. Save the file as UTF-8 CSV and upload again."
        ) from None

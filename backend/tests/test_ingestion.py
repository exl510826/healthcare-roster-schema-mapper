import hashlib
import io
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4
from zipfile import ZipFile

import pyodbc
import pytest
from fastapi.testclient import TestClient

from app.db.source_headers import replace_source_headers
from app.extraction.header_row import detect_header_row
from app.extraction.headers import extract_headers
from app.inference.data_types import infer_data_type
from app.ingestion_config import load_ingestion_settings
from app.main import create_app
from app.normalization.headers import normalize_header
from app.parsing.csv import read_csv_rows
from app.parsing.excel import list_excel_sheets, read_excel_rows
from app.parsing.files import read_rows, store_upload, stored_path, validate_filename

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def policy(tmp_path):
    return {**load_ingestion_settings({}), "storage_dir": tmp_path / "uploads"}


@pytest.mark.parametrize(
    "source,expected",
    [
        (" Member-DOB ", "member dob"),
        ("MBR_DOB", "mbr dob"),
        ("A/B\\C-D_E", "a b c d e"),
        ("  First\t Name?! ", "first name"),
        (None, ""),
        ("   ", ""),
        (123, "123"),
        ("État (Code)", "état code"),
    ],
)
def test_normalization_is_non_semantic(source, expected):
    assert normalize_header(source) == expected
    assert normalize_header(source) == normalize_header(source)


@pytest.mark.parametrize(
    "samples,expected",
    [
        (["A", "B"], "string"),
        ([1, "2"], "integer"),
        ([1, "1.5"], "decimal"),
        ([date(2000, 1, 1)], "date"),
        (["2000-01-01"], "date"),
        ([datetime(2026, 1, 1, 12, 0)], "datetime"),
        (["2026-01-01T12:30:00"], "datetime"),
        ([True, False], "boolean"),
        (["true", "false"], "boolean"),
        (["text", 1], "string"),
        ([], "unknown"),
        ([None, ""], "unknown"),
        (["00123", "00042"], "string"),
        (["01/02/2000"], "string"),
        (["2000-99-99"], "string"),
        (["2026-01-32T12:30:00"], "string"),
    ],
)
def test_primitive_inference(samples, expected):
    assert infer_data_type(samples) == expected


def test_header_extraction_preserves_structure_and_limits():
    sheet_id = str(uuid4())
    rows = [[" Name ", "Address", "Address", None, 123]]
    rows += [[f"Synthetic {index}", "x" * 150, "B", None, index] for index in range(8)]
    headers = extract_headers(rows, 0, sheet_id)
    assert [header["raw_header"] for header in headers] == [
        " Name ",
        "Address",
        "Address",
        "",
        "123",
    ]
    assert [header["column_index"] for header in headers] == list(range(5))
    assert [header["column_letter"] for header in headers] == ["A", "B", "C", "D", "E"]
    assert len({header["source_header_id"] for header in headers}) == 5
    assert headers[0]["neighbor_headers"] == {"left": None, "right": "Address"}
    assert headers[-1]["neighbor_headers"] == {"left": "", "right": None}
    assert len(headers[1]["sample_values"]) == 5
    assert len(headers[1]["sample_values"][0]) == 100
    assert headers[3]["sample_values"] == [] and headers[3]["inferred_data_type"] == "unknown"
    assert headers == extract_headers(rows, 0, sheet_id)


def test_samples_skip_nulls_and_column_letters_extend():
    rows = [[f"Col {index}" for index in range(28)], [None] * 28, [""] * 28, ["value"] * 28]
    headers = extract_headers(rows, 0, str(uuid4()), sample_count=2, sample_length=3)
    assert headers[-1]["column_letter"] == "AB"
    assert headers[0]["sample_values"] == ["val"]


@pytest.mark.parametrize("row", [-1, 1, 100])
def test_invalid_header_row(row):
    with pytest.raises(ValueError, match="outside"):
        extract_headers([["Header"]], row, str(uuid4()))


def test_blank_header_row_rejected():
    with pytest.raises(ValueError, match="blank"):
        extract_headers([[None, "  "]], 0, str(uuid4()))


def test_header_detection_obvious_preamble_and_bounds():
    rows = [
        ["Synthetic roster"],
        [],
        ["Development only"],
        ["Name", "Age", "Active"],
        ["Synthetic One", 42, True],
    ]
    result = detect_header_row(rows, 25)
    assert result["suggested_header_row"] == 3
    assert result["detection_status"] == "confident"
    assert result == detect_header_row(rows, 25)
    assert all(
        candidate["row_index"] < 2 for candidate in detect_header_row(rows, 2)["candidate_scores"]
    )


def test_ambiguous_and_absent_detection():
    assert (
        detect_header_row([["One", "Two"], ["Three", "Four"]], 25)["detection_status"]
        == "ambiguous"
    )
    assert detect_header_row([[None, ""], []], 25)["detection_status"] == "no_candidate"
    assert detect_header_row([], 25)["suggested_header_row"] is None
    assert detect_header_row([[123, 456], [789, 101]], 25)["detection_status"] == "ambiguous"


@pytest.mark.parametrize("name", ["normal_headers.xlsx", "simple.csv", "one_column.csv"])
def test_upload_validation_hash_and_safe_storage(policy, name):
    content = (FIXTURES / name).read_bytes()
    result = store_upload(io.BytesIO(content), name, policy)
    assert result["file_hash"] == hashlib.sha256(content).hexdigest()
    assert result["file_size_bytes"] == len(content)
    assert stored_path(policy["storage_dir"], result["stored_filename"]).read_bytes() == content
    assert name != result["stored_filename"]
    if name.endswith("csv"):
        assert [sheet["sheet_name"] for sheet in result["sheets"]] == ["CSV"]


@pytest.mark.parametrize(
    "name,content,match",
    [
        ("old.xls", b"old", "Unsupported"),
        ("empty.csv", b"", "empty"),
        ("corrupt.xlsx", b"not a zip", "corrupt"),
        ("binary.csv", b"Name\n\x00", "binary"),
        ("bad.csv", b"Name\n\xff\xfe", "UTF-8"),
        ("quoted.csv", b'Name\n"unclosed', "malformed"),
    ],
)
def test_invalid_uploads_are_rejected_and_cleaned(policy, name, content, match):
    with pytest.raises(ValueError, match=match):
        store_upload(io.BytesIO(content), name, policy)
    assert not list(policy["storage_dir"].glob("*"))


def test_oversize_upload_rejected_without_residue(policy):
    with pytest.raises(OverflowError):
        store_upload(io.BytesIO(b"Name\nSynthetic"), "large.csv", {**policy, "max_upload_bytes": 5})
    assert not list(policy["storage_dir"].glob("*"))


@pytest.mark.parametrize("name", ["../roster.csv", "C:\\roster.xlsx", "a\x00.csv"])
def test_original_filename_cannot_be_a_path(name):
    with pytest.raises(ValueError):
        validate_filename(name)


def test_stored_path_rejects_traversal(policy):
    with pytest.raises(ValueError):
        stored_path(policy["storage_dir"], "../../outside.csv")


def test_storage_failure_is_not_hidden(policy):
    policy["storage_dir"].write_text("not a directory")
    with pytest.raises(OSError):
        store_upload(io.BytesIO(b"Name\nSynthetic"), "simple.csv", policy)


def test_excel_sheet_listing_and_formula_is_not_evaluated():
    sheets = list_excel_sheets(FIXTURES / "multiple_sheets.xlsx")
    assert [sheet["sheet_name"] for sheet in sheets] == ["Overview", "Roster", "Empty"]
    rows, _ = read_excel_rows(FIXTURES / "mixed_types.xlsx", "Roster", 10, 512)
    assert rows[1][-1] == "=1+1"
    empty, _ = read_excel_rows(FIXTURES / "multiple_sheets.xlsx", "Empty", 10, 512)
    assert empty == []


def test_no_visible_workbook(policy):
    original = FIXTURES / "normal_headers.xlsx"
    buffer = io.BytesIO()
    with ZipFile(original) as source, ZipFile(buffer, "w") as target:
        for member in source.infolist():
            content = source.read(member.filename)
            if member.filename == "xl/workbook.xml":
                content = content.replace(b'state="visible"', b'state="hidden"')
            target.writestr(member, content)
    with pytest.raises(ValueError, match="no visible"):
        store_upload(io.BytesIO(buffer.getvalue()), "hidden.xlsx", policy)


def test_zip_expansion_limit_and_column_limit(policy):
    content = (FIXTURES / "normal_headers.xlsx").read_bytes()
    with pytest.raises(ValueError, match="Expanded"):
        store_upload(io.BytesIO(content), "normal.xlsx", {**policy, "max_uncompressed_bytes": 1})
    with pytest.raises(ValueError, match="column"):
        read_excel_rows(FIXTURES / "normal_headers.xlsx", "Roster", 10, 1)


def test_csv_preserves_preamble_blank_rows_quotes_and_ragged_width(tmp_path):
    path = tmp_path / "preamble.csv"
    path.write_text(
        'Synthetic roster\n\nName,Address,Address,,DOB\n"Person, One",A,B,x,1990-01-02\n'
    )
    rows, truncated = read_csv_rows(path, 10, 512)
    assert len(rows) == 4 and not truncated
    assert rows[1] == [""] * 5
    assert rows[2] == ["Name", "Address", "Address", "", "DOB"]
    assert rows[3][0] == "Person, One"
    assert read_csv_rows(path, 2, 512)[1]


def test_configuration_bounds_and_missing_local_file(policy):
    assert load_ingestion_settings({})["scan_rows"] == 25
    assert load_ingestion_settings({})["sample_count"] == 5
    for setting in ["MAX_UPLOAD_SIZE_MB", "HEADER_DETECTION_SCAN_ROWS", "SAMPLE_VALUES_PER_COLUMN"]:
        with pytest.raises(ValueError):
            load_ingestion_settings({setting: "0"})
    with pytest.raises(FileNotFoundError):
        read_rows({"stored_filename": f"{uuid4().hex}.csv", "file_type": "csv"}, {}, policy, 10)


def test_replacement_rolls_back_on_insert_failure():
    connection = MagicMock()

    def execute(sql, *args):
        if "INSERT INTO agent_mapper.source_headers" in sql:
            raise pyodbc.Error("23000", "Intentional failure")
        cursor = MagicMock()
        cursor.fetchone.return_value = (None, 0) if "current_extraction_revision" in sql else (0,)
        return cursor

    connection.execute.side_effect = execute
    file_id, sheet_id = str(uuid4()), str(uuid4())
    with pytest.raises(pyodbc.Error):
        replace_source_headers(
            connection,
            file_id,
            sheet_id,
            0,
            "confident",
            extract_headers([["Name"], ["Synthetic"]], 0, sheet_id),
        )
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_api_rejects_invalid_content_and_enforces_body_limit(policy):
    with TestClient(
        create_app(connection_factory=MagicMock(), ingestion_settings=policy)
    ) as client:
        assert client.post("/api/files", files={"file": ("bad.exe", b"bad")}).status_code == 422
        assert client.post("/api/files", files={"file": ("empty.csv", b"")}).status_code == 422
        assert client.get("/api/files/not-a-uuid").status_code == 422
        assert (
            client.post(
                "/api/files",
                content=b"",
                headers={"Content-Length": str(policy["max_upload_bytes"] + 65537)},
            ).status_code
            == 413
        )


def test_db_upload_failure_cleans_local_file(policy):
    from contextlib import contextmanager

    @contextmanager
    def broken_connection():
        raise pyodbc.Error("08001", "SENSITIVE_DRIVER_DETAILS")
        yield

    with TestClient(
        create_app(connection_factory=broken_connection, ingestion_settings=policy)
    ) as client:
        response = client.post("/api/files", files={"file": ("simple.csv", b"Name\nSynthetic")})
        assert response.status_code == 503
        assert "SENSITIVE_DRIVER_DETAILS" not in response.text
    assert not list(policy["storage_dir"].glob("*"))

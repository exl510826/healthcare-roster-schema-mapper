import hashlib
import logging
import re
from pathlib import Path
from uuid import UUID, uuid4

from app.ingestion_config import IngestionSettings
from app.normalization.headers import cell_text
from app.parsing.csv import read_csv_rows, validate_csv_encoding
from app.parsing.excel import list_excel_sheets, read_excel_rows, validate_xlsx


def validate_filename(filename: str) -> tuple[str, str]:
    if "/" in filename or "\\" in filename or filename in {".", ".."}:
        raise ValueError("Filename must not contain a path. Rename the file and upload again.")
    if not filename or len(filename) > 255 or any(ord(char) < 32 for char in filename):
        raise ValueError("Use a filename of 1–255 characters without control characters.")
    # Original name is display metadata only. Never use any part of it to build a path.
    extension = Path(filename.replace("\\", "/")).suffix.lower()
    if extension not in {".xlsx", ".csv"}:
        raise ValueError(
            "Unsupported file type. Choose an .xlsx or UTF-8 .csv file (.xls is unsupported)."
        )
    return filename, extension[1:]


def stored_path(storage_dir: Path, token: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:xlsx|csv)", token):
        raise ValueError("Invalid stored file reference. Upload the file again.")
    path = (storage_dir / token).resolve()
    if path.parent != storage_dir.resolve():
        raise ValueError("Stored file is outside the configured upload directory.")
    return path


def delete_stored_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        # Never log file contents or OS errors that might contain user-provided paths.
        logging.getLogger(__name__).error("Could not clean an unsuccessful local upload.")


def store_upload(stream, filename: str, settings: IngestionSettings) -> dict:
    original, file_type = validate_filename(filename)
    identifier = uuid4()
    token = f"{identifier.hex}.{file_type}"
    path = stored_path(settings["storage_dir"], token)
    digest = hashlib.sha256()
    size = 0
    try:
        settings["storage_dir"].mkdir(parents=True, exist_ok=True)
        with path.open("xb") as target:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > settings["max_upload_bytes"]:
                    raise OverflowError(
                        "File exceeds the configured upload size limit. Use a smaller file."
                    )
                digest.update(chunk)
                target.write(chunk)
        if size == 0:
            raise ValueError("File is empty. Choose a roster containing headers and data.")
        if file_type == "xlsx":
            validate_xlsx(path, settings["max_uncompressed_bytes"])
            sheets = list_excel_sheets(path)
        else:
            validate_csv_encoding(path)
            read_csv_rows(path, settings["scan_rows"], settings["max_columns"])
            sheets = [{"sheet_name": "CSV", "sheet_index": 0}]
    except Exception:
        delete_stored_file(path)
        raise
    return {
        "source_file_id": str(identifier),
        "original_filename": original,
        "stored_filename": token,
        "file_type": file_type,
        "file_hash": digest.hexdigest(),
        "file_size_bytes": size,
        "status": "uploaded",
        "sheets": [{**sheet, "source_sheet_id": str(uuid4())} for sheet in sheets],
    }


def read_rows(
    file: dict, sheet: dict, settings: IngestionSettings, limit: int
) -> tuple[list[list], bool]:
    path = stored_path(settings["storage_dir"], file["stored_filename"])
    if not path.is_file():
        raise FileNotFoundError("The stored upload is missing. Upload the roster again.")
    if file["file_type"] == "xlsx":
        return read_excel_rows(path, sheet["sheet_name"], limit, settings["max_columns"])
    return read_csv_rows(path, limit, settings["max_columns"])


def preview_rows(rows: list[list], center: int, max_columns: int) -> list[dict]:
    return [
        {
            "row_index": index,
            "values": [cell_text(value)[:500] for value in rows[index][:max_columns]],
        }
        for index in range(max(0, center - 3), min(len(rows), center + 6))
    ]


def validate_id(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError:
        raise ValueError("Invalid file or sheet identifier.") from None

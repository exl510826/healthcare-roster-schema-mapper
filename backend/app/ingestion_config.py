"""Local ingestion policy, separate from the existing database configuration."""

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from typing_extensions import NotRequired, TypedDict

from app.config import ENV_FILE

IngestionSettings = TypedDict(
    "IngestionSettings",
    {
        "storage_dir": Path,
        "max_upload_bytes": int,
        "scan_rows": int,
        "sample_count": int,
        "sample_length": int,
        "max_rows": int,
        "max_columns": int,
        "preview_columns": int,
        "max_uncompressed_bytes": int,
        "splitter_config": NotRequired[Path],
        "complexity_config": NotRequired[Path],
        "complexity_scripts_dir": NotRequired[Path],
        "complexity_timeout": NotRequired[int],
    },
)
BACKEND = Path(__file__).resolve().parents[1]


def load_ingestion_settings(environment: Mapping[str, str] | None = None) -> IngestionSettings:
    values = {**dotenv_values(ENV_FILE), **os.environ} if environment is None else environment

    def integer(name: str, default: int, maximum: int) -> int:
        try:
            result = int(values.get(name, str(default)))
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be an integer from 1 to {maximum}.") from None
        if not 1 <= result <= maximum:
            raise ValueError(f"{name} must be an integer from 1 to {maximum}.")
        return result

    storage = Path(values.get("UPLOAD_STORAGE_DIR", "data/uploads"))
    splitter = values.get("ROSTER_SPLITTER_CONFIG")
    complexity = values.get("ROSTER_COMPLEXITY_CONFIG")
    scripts = values.get("ROSTER_COMPLEXITY_SCRIPTS_DIR")
    return {
        "storage_dir": (storage if storage.is_absolute() else BACKEND / storage).resolve(),
        "max_upload_bytes": integer("MAX_UPLOAD_SIZE_MB", 50, 500) * 1024 * 1024,
        "scan_rows": integer("HEADER_DETECTION_SCAN_ROWS", 25, 1000),
        "sample_count": integer("SAMPLE_VALUES_PER_COLUMN", 5, 20),
        "sample_length": integer("MAX_SAMPLE_LENGTH", 100, 1000),
        "max_rows": integer("MAX_PARSE_ROWS", 10000, 100000),
        "max_columns": integer("MAX_PARSE_COLUMNS", 512, 16384),
        "preview_columns": integer("PREVIEW_MAX_COLUMNS", 30, 100),
        "max_uncompressed_bytes": integer("MAX_XLSX_UNCOMPRESSED_MB", 250, 1000) * 1024 * 1024,
        **({"splitter_config": (BACKEND / splitter).resolve()} if splitter else {}),
        **({"complexity_config": (BACKEND / complexity).resolve()} if complexity else {}),
        **({"complexity_scripts_dir": (BACKEND / scripts).resolve()} if scripts else {}),
        "complexity_timeout": integer("ROSTER_COMPLEXITY_TIMEOUT_SECONDS", 90, 300),
    }

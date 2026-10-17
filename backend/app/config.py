"""Explicit, environment-driven configuration without application classes."""

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from typing_extensions import TypedDict

Settings = TypedDict("Settings", {"server": str, "database": str, "driver": str, "timeout": int})
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def load_settings(environment: Mapping[str, str] | None = None) -> Settings:
    values = {**dotenv_values(ENV_FILE), **os.environ} if environment is None else environment
    names = ("DB_SERVER", "DB_NAME", "DB_DRIVER")
    missing = [name for name in names if not values.get(name, "").strip()]
    if missing:
        raise ValueError(f"Missing configuration: {', '.join(missing)}. Copy .env.example to .env.")
    if values.get("DB_TRUSTED_CONNECTION", "yes").lower() != "yes":
        raise ValueError("Phase 1 requires DB_TRUSTED_CONNECTION=yes (Windows Authentication).")
    try:
        timeout = int(values.get("DB_TIMEOUT_SECONDS", "5"))
    except (ValueError, TypeError):
        raise ValueError("DB_TIMEOUT_SECONDS must be an integer from 1 to 60.") from None
    if not 1 <= timeout <= 60:
        raise ValueError("DB_TIMEOUT_SECONDS must be an integer from 1 to 60.")
    return {
        "server": values["DB_SERVER"].strip(),
        "database": values["DB_NAME"].strip(),
        "driver": values["DB_DRIVER"].strip(),
        "timeout": timeout,
    }

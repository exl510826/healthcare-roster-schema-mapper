import math
import os

from dotenv import dotenv_values

from app.config import ENV_FILE


def load_overlap_threshold(environment=None):
    values = {**dotenv_values(ENV_FILE), **(os.environ if environment is None else environment)}
    try:
        threshold = float(values.get("TIER2_MIN_STRUCTURE_OVERLAP", "0.85"))
    except (ValueError, TypeError):
        raise ValueError("TIER2_MIN_STRUCTURE_OVERLAP must be a number between 0 and 1.") from None
    if not math.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("TIER2_MIN_STRUCTURE_OVERLAP must be between 0 and 1.")
    return threshold

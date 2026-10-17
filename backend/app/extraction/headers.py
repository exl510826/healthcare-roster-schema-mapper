from uuid import UUID, uuid5

from openpyxl.utils import get_column_letter

from app.inference.data_types import infer_data_type
from app.normalization.headers import cell_text, normalize_header


def extract_headers(
    rows: list[list],
    header_row: int,
    sheet_id: str,
    sample_count: int = 5,
    sample_length: int = 100,
) -> list[dict]:
    if not 0 <= header_row < len(rows):
        raise ValueError(
            "Header row is outside the available parsing window. Choose a previewed row."
        )
    width = max((len(row) for row in rows), default=0)
    raw = [
        cell_text(rows[header_row][index]) if index < len(rows[header_row]) else ""
        for index in range(width)
    ]
    if not any(value.strip() for value in raw):
        raise ValueError("The selected row is blank. Choose a row containing headers.")
    result = []
    for index, value in enumerate(raw):
        samples = []
        for row in rows[header_row + 1 :]:
            cell = row[index] if index < len(row) else None
            if cell_text(cell).strip():
                samples.append(cell)
                if len(samples) >= sample_count:
                    break
        result.append(
            {
                "source_header_id": str(uuid5(UUID(sheet_id), f"column:{index}")),
                "source_sheet_id": sheet_id,
                "column_index": index,
                "column_letter": get_column_letter(index + 1),
                "raw_header": value,
                "normalized_header": normalize_header(value),
                "inferred_data_type": infer_data_type(samples),
                "sample_values": [cell_text(sample)[:sample_length] for sample in samples],
                "neighbor_headers": {
                    "left": raw[index - 1] if index else None,
                    "right": raw[index + 1] if index + 1 < width else None,
                },
            }
        )
    return result

"""Read-only extraction facts and the shared current-workflow gate."""

from typing import Annotated
from uuid import UUID

from fastapi import HTTPException, Query


def project_extraction(file, sheets):
    selected = [sheet for sheet in sheets if sheet.get("is_selected")]
    sheet = selected[0] if len(selected) == 1 else {}
    revision = sheet.get("current_extraction_revision", 0)
    count = sheet.get("header_count", 0)
    valid = bool(
        file.get("status") == "parsed"
        and revision > 0
        and sheet.get("selected_header_row") is not None
        and count > 0
        and sheet.get("min_header_revision") == revision
        and sheet.get("max_header_revision") == revision
        and sheet.get("named_header_count", 0) > 0
        and not file.get("archived")
    )
    return {
        "state": "extracted" if valid else "pending",
        "sheet_id": str(sheet["source_sheet_id"]).lower() if sheet else None,
        "sheet_name": sheet.get("sheet_name"),
        "revision": revision,
        "header_row": sheet.get("selected_header_row"),
        "header_count": count,
        "mapping_enabled": valid,
        "reason": None
        if valid
        else (
            "This file is archived; use Mapping History."
            if file.get("archived")
            else "Verify this file in Header Detection."
            if file.get("status") == "error"
            else "Extract headers successfully before mapping."
        ),
    }


def require_current_extraction(
    connection, file_id, sheet_id, expected_revision=None, expected_header_row=None
):
    from app.db.source_files import get_source_file

    file = get_source_file(connection, str(file_id))
    if file is None or not any(
        sheet["source_sheet_id"] == str(sheet_id) for sheet in file["sheets"]
    ):
        raise HTTPException(404, "This file/sheet was not found. Reopen an uploaded file.")
    sheet = next(s for s in file["sheets"] if s["source_sheet_id"] == str(sheet_id))
    state = project_extraction(file, [{**sheet, "is_selected": True}])
    file = {**file, "extraction": state}
    if not state["mapping_enabled"]:
        raise HTTPException(
            409, "Extract headers successfully for the selected sheet before mapping."
        )
    if (
        expected_revision is not None
        and expected_revision != state["revision"]
        or expected_header_row is not None
        and expected_header_row != state["header_row"]
    ):
        raise HTTPException(
            409, "Extraction changed. Reopen Header Detection or the current mapping."
        )
    return file


def extraction_guard(connection_factory):
    def guard(
        file_id: UUID,
        sheet_id: UUID,
        expected_revision: Annotated[int | None, Query(ge=1)] = None,
        expected_header_row: Annotated[int | None, Query(ge=0)] = None,
    ):
        with connection_factory() as connection:
            return require_current_extraction(
                connection, file_id, sheet_id, expected_revision, expected_header_row
            )["extraction"]

    return guard

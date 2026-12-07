from datetime import UTC, datetime

from app.complexity.routing import choose_route
from app.complexity.workbooks import inspect_workbook, transform_workbook, write_cleaned
from app.parsing.files import delete_stored_file, stored_path


def prepare_output(stored, item, context, config, settings, generated):
    started = datetime.now(UTC).replace(tzinfo=None)
    original = stored["stored_filename"]
    result = {
        "state": "ready",
        "complexity": "SIMPLE",
        "removed_sheets": [],
        "message": None,
    }
    layouts, transformed = {}, None
    allowed = item["sheet_names"]
    location = settings["storage_dir"]
    prepared = stored
    try:
        if stored["file_type"] == "xlsx":
            route = choose_route(config, context.get("roster_id"), item["change_type"])
            result["complexity"] = route["complexity"]
            if route["complexity"] == "MEDIUM":
                result.update(
                    state="held", message="This MEDIUM workbook is held for manual review."
                )
            else:
                allowed_names = set(allowed)
                if route["complexity"] == "COMPLEX":
                    prepared = transform_workbook(
                        stored,
                        route,
                        {
                            **context,
                            "roster_name": route.get("roster_name") or context["roster_name"],
                        },
                        settings,
                    )
                    transformed = prepared["stored_filename"]
                    generated.append({"stored_filename": transformed})
                    allowed_names = None
                source = stored_path(location, prepared["stored_filename"])
                layouts, removed, controls = inspect_workbook(
                    source,
                    allowed_names,
                    config,
                    settings["max_columns"],
                    transformed=transformed is not None,
                )
                if transformed and not set(context["control_sheets"]) <= set(controls):
                    raise ValueError("The complexity transform must preserve the CONTROL sheets.")
                result["removed_sheets"] = removed
                if removed:
                    prepared = write_cleaned(
                        {**prepared, "original_filename": stored["original_filename"]},
                        layouts,
                        controls,
                        settings,
                    )
                    generated.append(prepared)
                allowed = list(layouts)
    except (ValueError, OverflowError) as error:
        if transformed:
            delete_stored_file(stored_path(location, transformed))
        result.update(state="failed", message=str(error), removed_sheets=[])
        prepared, transformed, layouts = stored, None, {}
    return {
        "file": {
            **prepared,
            "original_filename": stored["original_filename"],
            "source_file_id": stored["source_file_id"],
            "sheets": [
                sheet
                for sheet in prepared["sheets"]
                if result["state"] == "ready" and sheet["sheet_name"] in allowed
            ],
        },
        "result": result,
        "layouts": layouts,
        "started": started,
        "original": original,
        "transformed": transformed,
    }

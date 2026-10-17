import csv
import io
import json

FIELDS = (
    "source_header_id",
    "column_index",
    "raw_col",
    "normalized_header",
    "standardized_col_id",
    "standardized_col_name",
    "lob_target_id",
    "lob_target_name",
    "tier_used",
    "reasoning_summary",
    "status",
    "confidence",
)


def export_mapping_rows(workspace: dict) -> list[dict]:
    saved = {decision["source_header_id"]: decision for decision in workspace["decisions"]}
    return [
        {
            "source_header_id": header["source_header_id"],
            "column_index": header["column_index"],
            "raw_col": header["raw_header"],
            "normalized_header": header["normalized_header"],
            **(
                {
                    key: workspace[key]
                    for key in ("source_lob", "output_schema_id", "output_schema_version")
                }
                if workspace.get("output_schema_id")
                else {}
            ),
            **{key: saved[header["source_header_id"]][key] for key in FIELDS[4:]},
            **(
                {
                    "output_column_id": saved[header["source_header_id"]]["lob_target_id"],
                    "output_column_name": saved[header["source_header_id"]]["lob_target_name"],
                    "catalogue_version": saved[header["source_header_id"]].get(
                        "catalogue_version_id"
                    ),
                    "provenance": saved[header["source_header_id"]].get("provenance_json"),
                }
                if workspace.get("output_schema_id")
                else {}
            ),
            "standardized_col_name": (
                "NO_VALID_MAPPING"
                if saved[header["source_header_id"]]["status"] == "no_mapping"
                else saved[header["source_header_id"]]["standardized_col_name"]
            ),
        }
        for header in workspace["headers"]
        if header["source_header_id"] in saved
    ]


def csv_safe(value):
    if isinstance(value, str) and (
        value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
        or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


def render_mapping_export(rows: list[dict], format: str) -> str:
    if format == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2)
    if format != "csv":
        raise ValueError("Choose csv or json export format.")
    stream = io.StringIO(newline="")
    fields = (
        (
            *FIELDS,
            "source_lob",
            "output_schema_id",
            "output_schema_version",
            "output_column_id",
            "output_column_name",
            "catalogue_version",
            "provenance",
        )
        if any(row.get("output_schema_id") for row in rows)
        else FIELDS
    )
    writer = csv.DictWriter(stream, fieldnames=fields, quoting=csv.QUOTE_ALL)
    writer.writeheader()
    writer.writerows(
        {
            key: csv_safe(
                json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
            )
            for key, value in row.items()
        }
        for row in rows
    )
    return stream.getvalue()

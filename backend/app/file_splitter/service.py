import json
from datetime import UTC, datetime
from pathlib import PurePath

from fastapi import HTTPException

from app.complexity.routing import load_rules
from app.complexity.service import prepare_output
from app.complexity.store import save_run
from app.db.source_files import insert_source_file
from app.file_splitter.workbooks import plan_upload, store_split_output
from app.memory.filename_context import parse_source_filename
from app.parsing.files import delete_stored_file, stored_path


def run_splitter(
    factory,
    source,
    settings,
    *,
    keep_workbook=False,
    run_complexity=False,
    run_sheet_pipeline=False,
):
    generated = []
    try:
        plan, pdi, department = plan_upload(source, settings, keep_workbook)
        split_id = source["source_file_id"]
        context = pdi["context"] if pdi else parse_source_filename(source["original_filename"])
        split = plan["status"] == "split"
        if split:
            for output in plan["outputs"]:
                generated.append(
                    store_split_output(source, output, plan["control_sheets"], settings)
                )
        stored_outputs = generated if split else [source]
        complexity_context = {
            **context,
            "group_type": context["roster_id"].rsplit("_", 2)[1] if pdi else None,
            "roster_name": context.get("provider_name")
            or PurePath(source["original_filename"]).stem,
            "date": (context.get("source_datetime") or datetime.now(UTC)).date().isoformat(),
            "version": 1,
            "control_sheets": plan["control_sheets"],
        }
        runs = []
        if run_complexity:
            config = load_rules(settings.get("complexity_config"))
            runs = [
                prepare_output(stored, item, complexity_context, config, settings, generated)
                for stored, item in zip(list(stored_outputs), plan["outputs"], strict=True)
            ]
            stored_outputs = [run["file"] for run in runs]
        with factory() as connection:
            if runs:
                connection.execute("""
                    DECLARE @result int;
                    EXEC @result=sys.sp_getapplock @Resource='roster_complexity',
                        @LockMode='Exclusive', @LockOwner='Transaction', @LockTimeout=5000;
                    IF @result < 0 THROW 51000, 'Complexity storage lock unavailable.', 1;
                """)
            files = [
                insert_source_file(
                    connection,
                    {
                        **stored,
                        "output_schema_id": source.get("output_schema_id"),
                        "filename_context": context,
                        "sheets": [
                            sheet
                            for sheet in stored["sheets"]
                            if run_complexity or sheet["sheet_name"] in item["sheet_names"]
                        ],
                    },
                    commit=False,
                )
                for stored, item in zip(stored_outputs, plan["outputs"], strict=True)
            ]
            manifest = {
                **plan,
                "split_id": split_id,
                "original_filename": source["original_filename"],
                "department": department,
                "roster_id": context.get("roster_id"),
                "case_number": pdi["case_number"] if pdi else None,
                "outputs": [
                    {
                        **item,
                        "source_file_id": file["source_file_id"],
                        "parent_file_id": split_id if split else None,
                        "source_process": "file_splitter",
                        "is_split_child": split,
                    }
                    for item, file in zip(plan["outputs"], files, strict=True)
                ],
            }
            connection.execute(
                """INSERT INTO agent_mapper.roster_file_splits
                (split_id, original_filename, original_storage_token,
                 original_sha256, manifest_json)
                VALUES (?, ?, ?, ?, ?)""",
                split_id,
                source["original_filename"],
                source["stored_filename"],
                source["file_hash"],
                json.dumps(manifest),
            )
            for item, output, file, run in zip(plan["outputs"], manifest["outputs"], files, runs):
                output["complexity"] = save_run(
                    connection, split_id, file, item, run, complexity_context
                )
                output["ready_sheet_names"] = [sheet["sheet_name"] for sheet in file["sheets"]]
                if run_sheet_pipeline and run["result"]["state"] == "ready":
                    for sheet in file["sheets"]:
                        connection.execute(
                            "INSERT agent_mapper.split_sheet_pipeline(source_sheet_id,split_id) "
                            "VALUES (?,?)",
                            sheet["source_sheet_id"],
                            split_id,
                        )
                        manifest["sheet_pipeline"] = True
            if runs:
                connection.execute(
                    "UPDATE agent_mapper.roster_file_splits SET manifest_json=? WHERE split_id=?",
                    json.dumps(manifest),
                    split_id,
                )
            connection.commit()
        return {**files[0], "split": manifest}
    except Exception:
        for item in generated:
            delete_stored_file(stored_path(settings["storage_dir"], item["stored_filename"]))
        raise


def get_split_result(connection, split_id):
    row = connection.execute(
        "SELECT manifest_json FROM agent_mapper.roster_file_splits WHERE split_id=?",
        split_id,
    ).fetchone()
    if not row:
        raise HTTPException(404, "File splitter result was not found.")
    return json.loads(row[0])


def download_output(connection, split_id, file_id):
    manifest = get_split_result(connection, split_id)
    if not any(item["source_file_id"] == file_id for item in manifest["outputs"]):
        raise HTTPException(404, "This file is not an output of the selected split.")
    row = connection.execute(
        "SELECT COALESCE(c.split_storage_token, f.stored_filename), "
        "f.original_filename, f.file_type FROM agent_mapper.source_files f "
        "LEFT JOIN agent_mapper.roster_complexity_runs c "
        "ON c.source_file_id=f.source_file_id AND c.split_id=? "
        "WHERE f.source_file_id=? AND f.archived=0",
        split_id,
        file_id,
    ).fetchone()
    if not row:
        raise HTTPException(404, "File splitter output was not found.")
    return tuple(row)

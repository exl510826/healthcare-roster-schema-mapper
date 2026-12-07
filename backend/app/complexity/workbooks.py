import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from app.complexity.layout import column_names, empty_sheet
from app.file_splitter.planning import sheet_key
from app.file_splitter.workbooks import MAX_SPLIT_WORKBOOK_BYTES, split_stream
from app.parsing.excel import open_workbook
from app.parsing.files import store_upload, stored_path


def inspect_workbook(path, allowed, config, max_columns, *, transformed=False):
    layouts, removed, controls = {}, [], []
    with open_workbook(path, data_only=True) as workbook:
        for sheet in workbook.worksheets:
            name = sheet.title
            key = sheet_key(name)
            if "control" in key:
                controls.append(name)
                continue
            if sheet.sheet_state != "visible" or (allowed is not None and name not in allowed):
                reason = "Excluded by the splitter"
            elif any(keyword in key for keyword in config["avoid_sheet_keywords"]):
                reason = "Matched an excluded sheet name"
            else:
                width = min(sheet.max_column or 256, 256, max_columns)
                rows = sheet.iter_rows(max_col=width, max_row=1, values_only=True)
                first = column_names(next(rows, ()))
                rows.close()
                data = sheet.iter_rows(
                    max_col=width, max_row=min(sheet.max_row or 55000, 55000), values_only=True
                )
                try:
                    empty = empty_sheet(data, config["empty_row_phrases"])
                finally:
                    data.close()
                if not empty:
                    if transformed and not first:
                        raise ValueError("A transformed data sheet has no headers in row 1.")
                    layouts[name] = first
                    continue
                reason = "No roster records"
            removed.append({"sheet_name": name, "reason": reason})
        # A chart-only sheet cannot be forwarded as roster data.
        removed.extend(
            {"sheet_name": sheet.title, "reason": "Chart sheet"} for sheet in workbook.chartsheets
        )
    if not layouts:
        raise ValueError("No data sheets with roster records remain after complexity processing.")
    return layouts, removed, controls


def write_cleaned(stored, layouts, controls, settings):
    path = stored_path(settings["storage_dir"], stored["stored_filename"])
    with ZipFile(path) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_SPLIT_WORKBOOK_BYTES:
            raise ValueError("Workbook is too large to remove sheets. Upload a smaller workbook.")
    with split_stream(path, set(layouts) | set(controls), list(layouts), data_only=True) as stream:
        return store_upload(stream, stored["original_filename"], settings)


def transform_workbook(stored, route, context, settings):
    script_name, folder = route.get("script"), settings.get("complexity_scripts_dir")
    if (
        not folder
        or not isinstance(script_name, str)
        or Path(script_name).name != script_name
        or not script_name.lower().endswith(".py")
    ):
        raise ValueError("COMPLEX routing requires a locally configured Python script.")
    script = (folder / script_name).resolve()
    if script.parent != folder.resolve() or not script.is_file():
        raise ValueError("The configured complexity script was not found in the scripts directory.")
    storage = settings["storage_dir"]
    with TemporaryDirectory(prefix="complexity-", dir=storage) as directory:
        temp = Path(directory)
        source, output, config = temp / "input.xlsx", temp / "output.xlsx", temp / "config.json"
        shutil.copyfile(stored_path(storage, stored["stored_filename"]), source)
        config.write_text(json.dumps(route.get("script_config", {})), encoding="utf-8")
        args = [
            sys.executable,
            str(script),
            str(source),
            str(config),
            context["roster_name"],
            context["date"],
            str(context["version"]),
            str(output),
        ]
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "SYSTEMROOT",
                "WINDIR",
                "PATH",
                "TEMP",
                "TMP",
                "USERPROFILE",
                "HOME",
            }
        }
        try:
            finished = subprocess.run(
                args,
                cwd=temp,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=settings.get("complexity_timeout", 90),
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise ValueError("The configured complexity script exceeded its time limit.") from None
        except OSError:
            raise ValueError("The configured complexity script could not be started.") from None
        if finished.returncode or not output.is_file() or output.is_symlink():
            raise ValueError(
                "The configured complexity script did not produce a workbook "
                f"(exit {finished.returncode})."
            )
        sibling = stored["original_filename"][:-5] + "-T.xlsx"
        if len(sibling) > 255:
            raise ValueError("Shorten the filename before running the complexity transform.")
        with output.open("rb") as stream:
            return store_upload(stream, sibling, settings)

import json
import re
from datetime import datetime
from pathlib import PurePath

FILENAME = re.compile(
    r"([A-Z]+)_([A-Z]{2})_(DLG|NDLG)_(\d+)_([^_]+)_([A-Z]+)"
    r"(?:_([A-Z0-9]+))?_(\d+)_(\d{8}|\d{4}-\d{2}-\d{2})\.xlsx",
    re.IGNORECASE,
)
CHANGE_TYPES = {
    "ADD": ("ADD", "ADDS", "ADD TRANSACTIONS", "ADDS TRANSACTIONS"),
    "CHANGE": ("CHANGE", "CHANGES", "CHANGE TRANSACTIONS"),
    "TERM": ("TERM", "TERMS", "TERMINATION", "TERMINATIONS"),
    "FULL": ("FULL", "FULLS"),
    "RECRED": ("RECRED", "RECREDS"),
    "NEW": ("NEW", "NEWS"),
    "REAPPOINTMENT": ("REAPPOINTMENT", "REAPPOINTMENTS"),
    "ACT": ("ACT",),
}
MAX_OUTPUTS = 40
ENTITY_SUFFIXES = (("", "INDIVIDUAL"), ("Individual", "INDIVIDUAL"), ("Facility", "FACILITY"))


def sheet_key(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def parse_pdi_name(filename):
    match = FILENAME.fullmatch(filename)
    if not match:
        if re.match(r"^[^_]+_[^_]+_(DLG|NDLG)_", filename, re.I):
            raise ValueError(
                "VAL-FNAME-001: Use LOB_STATE_DLG-or-NDLG_ID_ROSTER_TYPE_CASE_YYYYMMDD.xlsx."
            )
        return None
    lob, state, kind, number, provider, transaction, qualifier, case, date = match.groups()
    transaction = transaction.upper()
    canonical = next(
        (key for key, variants in CHANGE_TYPES.items() if transaction in variants), transaction
    )
    if canonical not in {*CHANGE_TYPES, "ALL", "CONTROL"}:
        raise ValueError("VAL-02: Unsupported PDI transaction type.")
    try:
        timestamp = datetime.strptime(date.replace("-", ""), "%Y%m%d")
    except ValueError:
        raise ValueError("VAL-03: The roster date must be a valid calendar date.") from None
    roster_id = f"{lob}_{state}_{kind}_{number}".upper()
    if len(roster_id) > 80 or not provider.strip() or len(provider) > 80:
        raise ValueError("VAL-FNAME-001: The roster ID or provider name is invalid or too long.")
    return {
        "transaction": canonical,
        "prefix": filename[: match.start(6)],
        "suffix": filename[match.end(6) :],
        "case_number": case,
        "qualifier": qualifier,
        "context": {
            "lob": "MEDICAID" if lob.upper() == "MDCD" else lob.upper(),
            "state": state.upper(),
            "roster_id": roster_id,
            "provider_name": provider,
            "source_datetime": timestamp,
            "filename_parse_status": "parsed",
        },
    }


def pdi_rules(config_path, roster_id):
    aliases = {
        sheet_key(f"{variant} {suffix}"): (change, entity)
        for change, variants in CHANGE_TYPES.items()
        for variant in variants
        for suffix, entity in ENTITY_SUFFIXES
    }
    if config_path is None:
        return aliases, None
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict):
        raise ValueError("The splitter configuration must be a JSON object keyed by roster ID.")
    entry = config.get(roster_id)
    if not isinstance(entry, dict):
        raise ValueError("VAL-RST-002: The PDI roster is missing from the splitter configuration.")
    department = entry.get("department")
    if not isinstance(department, str) or not department.strip():
        raise ValueError("VAL-DEPT-001: The configured PDI roster needs a department.")
    configured = {}
    rules = entry.get("sheets", [])
    if not isinstance(rules, list):
        raise ValueError("VAL-CT-001: Set the configured sheets to a list of sheet rules.")
    for rule in rules:
        if not isinstance(rule, dict) or not all(
            isinstance(rule.get(key), str) and rule[key].strip()
            for key in ("change_type", "entity_type", "sheet_names")
        ):
            raise ValueError(
                "VAL-CT-001: Each sheet rule needs names, a change type and an entity."
            )
        change = rule["change_type"].strip().upper()
        entity = rule["entity_type"].strip().upper()
        if change not in CHANGE_TYPES or entity not in {"INDIVIDUAL", "FACILITY"}:
            raise ValueError("VAL-CT-001: Check configured change and entity types.")
        for name in re.split(r"[,;\n]", rule["sheet_names"]):
            key = sheet_key(name)
            if key and configured.setdefault(key, (change, entity)) != (change, entity):
                raise ValueError("VAL-CT-001: A configured sheet alias has conflicting rules.")
    return {**aliases, **configured}, department.strip()


def child_name(filename, pdi, change_type, sheets, index):
    if pdi:
        tag = change_type
        if change_type == "ACT":
            # Include the sequence to keep different sheet names that sanitize alike distinct.
            tag += f"_{sheet_key(sheets[0]).upper()[:22]}{index}"
        name = f"{pdi['prefix']}{tag}{pdi['suffix']}"
        if len(name) > 255:
            raise ValueError("VAL-FNAME-001: Shorten the PDI filename before splitting.")
        return name
    stem = PurePath(filename).stem[:195]
    tag = re.sub(r"[^\w-]+", "-", sheets[0]).strip("-")[:40] or "Sheet"
    return f"{stem}__{index:02d}-{tag}.xlsx"


def plan_workbook(filename, sheets, pdi, aliases, *, keep_workbook=False):
    """Plan the handoff from sheet facts without reading or writing the workbook."""
    skipped, controls, groups = [], [], {}
    for name, visible, width in sheets:
        key = sheet_key(name)
        if not visible:
            reason = "Hidden sheet"
        elif "control" in key:
            controls.append(name)
            reason = "Control sheet"
        elif "instruction" in key or key == "readme":
            reason = "Instruction sheet"
        elif width < (8 if pdi else 1):
            reason = "No row with at least 8 populated cells" if pdi else "Empty sheet"
        elif pdi and key not in aliases:
            reason = "Sheet has no configured or standard change type"
        else:
            change, entity = aliases.get(key, (None, None)) if pdi else (None, None)
            transaction = pdi["transaction"] if pdi else None
            if transaction not in {None, "ALL", change}:
                skipped.append({"sheet_name": name, "reason": "Different change type"})
                continue
            group = (
                (change, name if change == "ACT" else "")
                if transaction == "ALL"
                else (None, "" if pdi or keep_workbook else name)
            )
            groups.setdefault(group, []).append((name, change, entity))
            continue
        skipped.append({"sheet_name": name, "reason": reason})
    if pdi and not controls:
        raise ValueError("VAL-CTRL-001: Add a visible CONTROL sheet to this PDI workbook.")
    if not groups:
        raise ValueError("VAL-DS-001: No eligible visible data sheets were found.")
    if len(groups) > MAX_OUTPUTS:
        raise ValueError(f"Workbook would generate more than {MAX_OUTPUTS} output files.")

    split = pdi["transaction"] == "ALL" if pdi else len(groups) > 1
    outputs = []
    for index, entries in enumerate(groups.values(), 1):
        names = [entry[0] for entry in entries]
        _, change, entity = entries[0]
        outputs.append(
            {
                "filename": child_name(filename, pdi, change, names, index) if split else filename,
                "sheet_names": names,
                "change_type": change,
                "entity_type": "FACILITY" if any(e[2] == "FACILITY" for e in entries) else entity,
            }
        )
    return {
        "status": "split" if split else "passed_through",
        "control_sheets": controls,
        "skipped_sheets": skipped,
        "outputs": outputs,
    }

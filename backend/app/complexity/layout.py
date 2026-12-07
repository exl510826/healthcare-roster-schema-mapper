import hashlib
import json
from decimal import Decimal, InvalidOperation
from itertools import islice


def clean_cell(value):
    return "" if value is None else " ".join(str(value).split())


def column_names(row):
    names = [clean_cell(value) for value in row]
    while names and not names[-1]:
        names.pop()
    return names


def is_label(text):
    if not text or text.casefold() in {"true", "false"}:
        return False
    try:
        Decimal(text.replace(",", ""))
    except InvalidOperation:
        return True
    return False


def empty_sheet(rows, phrases):
    best_index, best_score, following = 0, 0, []
    gap = 0
    for index, row in enumerate(islice(rows, 5000)):
        values = column_names(row)
        score = sum(is_label(text) for text in values)
        if score > best_score:
            best_index, best_score, following, gap = index, score, [], 0
        elif best_score and any(values) and len(following) < 2 and gap < 2000:
            following.append([value for value in row if isinstance(value, str)])
            gap = 0
        elif not any(values):
            gap += 1
            if not best_score and index >= 200 and gap >= 2000:
                return True
    if not best_score:
        return True
    for row in islice(rows, max(0, 50000 - (4999 - best_index))):
        if len(following) == 2 or gap >= 2000:
            break
        if any(column_names(row)):
            following.append([value for value in row if isinstance(value, str)])
            gap = 0
        else:
            gap += 1
    return not following or (
        len(following) == 1
        and any(phrase in clean_cell(" ".join(following[0])).casefold() for phrase in phrases)
    )


def digest_columns(columns):
    return hashlib.md5("||".join(columns).encode(), usedforsecurity=False).hexdigest()


def describe_layout(sheets, previous=None):
    names = sorted(sheets)
    lists = [sheets[name] for name in names]
    first = lists[0]
    multiple = len(lists) > 1
    identical = multiple and all(columns == first for columns in lists)
    same_columns = multiple and not identical and all(set(row) == set(first) for row in lists)
    largest = set(max(lists, key=len))
    subsets = (
        multiple and not (identical or same_columns) and all(set(row) <= largest for row in lists)
    )
    combined = [f"{name}:{column}" for name in names for column in sheets[name]]
    combined_hash = digest_columns(combined)
    value = digest_columns(first) if identical or not multiple else combined_hash
    compatible = {value, combined_hash} if identical else {value}
    version, old_hash = previous or (0, None)
    existing = old_hash in compatible
    return {
        "sheet_count": len(lists),
        "multiple_sheets": multiple,
        "multiple_sheets_columns_identical_same_order": identical,
        "multiple_sheets_columns_same_different_order": same_columns,
        "multiple_sheets_all_subsets_of_largest": subsets,
        "column_count": sum(map(len, lists)),
        "column_names": combined if multiple else first,
        "hash_key": old_hash if existing else value,
        "header_version": version if existing else version + 1,
        "header_version_status": "EXISTING" if existing else "NEW",
    }


def scope_hash(context, change, filename):
    parts = [context.get(key) for key in ("state", "group_type", "roster_id")]
    parts += [change] if change and all(parts) else [filename.casefold()]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def header_document(layout, sheets, metadata):
    def fields(columns):
        return [
            {"column_position": index, "name": name, "normalized_name": name.upper()}
            for index, name in enumerate(columns, 1)
        ]

    coordinates = {"header_start_row": 1, "header_count": 1, "data_start_row": 2}
    body = {
        "header_info": {
            **metadata,
            **coordinates,
            **{key: layout[key] for key in ("header_version", "column_count", "hash_key")},
        }
    }
    if len(sheets) == 1:
        body["columns"] = fields(next(iter(sheets.values())))
    else:
        body["sheets"] = {name: {"columns": fields(columns)} for name, columns in sheets.items()}
    return body

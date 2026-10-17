import hashlib
import json
from collections import Counter


def stable_json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def build_structure_fingerprint(headers):
    ordered = [
        [header["column_index"], header["normalized_header"]]
        for header in sorted(headers, key=lambda item: item["column_index"])
    ]
    serialized = stable_json(ordered)
    multiset = dict(Counter(header for _, header in ordered if header))
    return {
        "exact_structure_hash": hashlib.sha256(serialized.encode()).hexdigest(),
        "ordered_headers_json": serialized,
        "header_multiset_json": stable_json(multiset),
        "header_count": len(ordered),
        "multiset": multiset,
    }


def calculate_multiset_overlap(current, historical):
    keys = current.keys() | historical.keys()
    union = sum(max(current.get(key, 0), historical.get(key, 0)) for key in keys)
    return (
        sum(min(current.get(key, 0), historical.get(key, 0)) for key in keys) / union
        if union
        else 0.0
    )

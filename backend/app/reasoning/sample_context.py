"""Small, masked examples for model input; never complete source rows."""

import re

SAMPLE_CONTEXT_VERSION = "v1-masked-3x64"


def sample_context(header):
    values = []
    for raw in header.get("sample_values") or []:
        if raw is None:
            continue
        value = re.sub(r"[\x00-\x1f\x7f]", " ", str(raw)).strip()[:256]
        value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[EMAIL]", value)
        value = re.sub(r"\b\d{3}[- ]\d{2}[- ]\d{4}\b", "[SSN]", value)
        # Preserve identifier length and edges, including leading zeroes.
        value = re.sub(r"\b\d{7,}\b", lambda m: m[0][:2] + "*" * (len(m[0]) - 4) + m[0][-2:], value)
        value = value[:64]
        if value and value not in values:
            values.append(value)
        if len(values) == 3:
            break
    return {"sample_values": values, "sample_context_version": SAMPLE_CONTEXT_VERSION}

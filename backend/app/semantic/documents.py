import hashlib


def build_canonical_document(record):
    """Allowlist excludes samples, negative keywords, examples and approved label pairs."""
    fields = [
        ("Canonical column", "canonical_name"),
        ("Domain", "domain"),
        ("Description", "description"),
        ("Business definition", "business_definition"),
        ("Data type", "data_type"),
    ]
    lines = [f"{label}: {record.get(key) or ''}" for label, key in fields]
    for label, key in (("Aliases", "aliases"), ("Abbreviations", "abbreviations")):
        lines.append(f"{label}: " + ", ".join(sorted(set(record.get(key, [])))))
    return "\n".join(lines)


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

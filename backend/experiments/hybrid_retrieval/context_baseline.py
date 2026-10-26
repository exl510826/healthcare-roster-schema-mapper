# Frozen v2-source-priority baseline used by the first experiment.
# Do not import the evolving production query builder for historical comparisons.
INSTRUCTION = (
    "Retrieve the canonical healthcare roster column that best represents "
    "the source column and its context."
)


def build_query_context(header, context):
    neighbors = header.get("neighbor_headers", {})
    fields = [
        ("Source header", header.get("raw_header")),
        ("Normalized header", header.get("normalized_header")),
        ("Inferred datatype", header.get("inferred_data_type")),
        ("Left neighbor", neighbors.get("left")),
        ("Right neighbor", neighbors.get("right")),
        *[
            (label, context.get(key))
            for label, key in (
                ("LOB", "lob"),
                ("State", "state"),
                ("Provider", "provider_name"),
                ("Roster ID", "roster_id"),
            )
        ],
    ]
    contextual = f"Instruct: {INSTRUCTION}\nQuery: " + "\n".join(
        f"{label}: {value if value is not None else ''}" for label, value in fields
    )
    # Filename and neighboring enrollment fields must not overwhelm the actual column.
    # This generic source emphasis retains the same local model and cosine Top-K path.
    primary = header.get("raw_header") or header.get("normalized_header") or ""
    return contextual + f"\nPrimary column concept: {primary}\nSource field to map: {primary}"

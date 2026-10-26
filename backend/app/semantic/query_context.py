from app.semantic.config import INSTRUCTION


def build_query_context(header, context=None):
    """Header only; decision models still receive their separate context and samples."""
    primary = header.get("raw_header") or header.get("normalized_header") or ""
    return f"Instruct: {INSTRUCTION}\nQuery: {primary}"

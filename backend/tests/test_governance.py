from datetime import datetime

from app.services.audit import mapping_event, mapping_snapshot
from app.validation.mapping import apply_status_transition


def test_snapshot_allowlist_excludes_sensitive_values():
    result = mapping_snapshot(
        {
            "source_header_id": "header",
            "status": "draft",
            "sample_values": ["PRIVATE"],
            "raw_header": "PRIVATE",
            "revision_number": 2,
        }
    )
    assert "PRIVATE" not in str(result)
    assert result["revision_number"] == 2 and "sample_values" not in result


def test_reviewed_no_mapping_and_reopen_classification():
    request = {
        "source_header_id": "header",
        "standardized_col_id": None,
        "lob_target_id": None,
        "status": "no_mapping",
    }
    now = datetime(2026, 10, 16, 12)
    final = apply_status_transition(request, None, now)
    assert final["reviewed_at"] == now and mapping_event(None, final) == "mapping_no_mapping"
    reopened = apply_status_transition(
        {
            **request,
            "standardized_col_id": "canonical",
            "lob_target_id": "lob",
            "status": "approved",
        },
        final,
        now,
    )
    assert reopened["status"] == "draft" and reopened["reviewed_at"] is None
    assert mapping_event(final, reopened) == "mapping_reopened"

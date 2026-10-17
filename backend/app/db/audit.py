import json
from uuid import uuid4

from fastapi.encoders import jsonable_encoder

from app.services.audit import mapping_snapshot


def append_event(
    connection,
    operation_id,
    entity_type,
    entity_id,
    event_type,
    before=None,
    after=None,
    metadata=None,
    catalogue_version_id=None,
    actor_type="user",
    actor_id="local_user",
):
    def encode(value):
        return json.dumps(jsonable_encoder(value), ensure_ascii=True, sort_keys=True)

    connection.execute(
        """INSERT INTO agent_mapper.audit_events
        (audit_event_id,operation_id,entity_type,entity_id,event_type,actor_type,actor_id,
         before_state_json,after_state_json,metadata_json,catalogue_version_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        str(uuid4()),
        operation_id,
        entity_type,
        str(entity_id),
        event_type,
        actor_type,
        actor_id,
        encode(before) if before is not None else None,
        encode(after) if after is not None else None,
        encode(metadata or {}),
        catalogue_version_id,
    )


def initialize_governance(connection):
    # Current state only; do not claim pre-Phase-5 creation or approval events.
    connection.execute("""UPDATE s SET current_extraction_revision=1
        FROM agent_mapper.source_sheets s WHERE EXISTS
        (SELECT 1 FROM agent_mapper.source_headers h WHERE h.source_sheet_id=s.source_sheet_id)""")
    cursor = connection.execute(
        "SELECT * FROM agent_mapper.mapping_decisions ORDER BY mapping_decision_id"
    )
    fields = [column[0] for column in cursor.description]
    records = [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]
    operation = str(uuid4())
    for record in records:
        for field in ("source_header_id", "catalogue_version_id"):
            record[field] = str(record[field]).lower()
        append_event(
            connection,
            operation,
            "mapping_decision",
            str(record["mapping_decision_id"]).lower(),
            "mapping_baseline",
            after=mapping_snapshot(record),
            metadata={"backfilled": True, "reason": "Phase 5 audit baseline"},
            catalogue_version_id=record["catalogue_version_id"],
            actor_type="system",
            actor_id=None,
        )

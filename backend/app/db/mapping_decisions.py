import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException

from app.db.audit import append_event
from app.db.catalogue import current_version, lock_catalogue
from app.db.queries import fetch_active_canonical_columns, fetch_active_lob_targets
from app.db.source_headers import get_source_headers
from app.services.audit import mapping_event, mapping_snapshot
from app.validation.mapping import apply_status_transition, validate_mapping_decision


def require_sheet(connection, file_id: str, sheet_id: str) -> dict:
    from app.services.extraction_state import require_current_extraction

    return require_current_extraction(connection, file_id, sheet_id)


def fetch_saved_decisions(connection, sheet_id: str) -> list[dict]:
    cursor = connection.execute(
        """
        SELECT d.mapping_decision_id, d.source_header_id, d.standardized_col_id, d.lob_target_id,
            d.tier_used, d.reasoning_summary, d.status, d.confidence, d.created_at, d.updated_at,
            d.reviewed_at, c.canonical_name AS standardized_col_name, l.lob_target_name,
            d.catalogue_version_id, v.version_number AS catalogue_version_number,
            d.revision_number, h.column_index AS source_column_index, d.provenance_json
        FROM agent_mapper.mapping_decisions d
        JOIN agent_mapper.source_headers h ON h.source_header_id=d.source_header_id
        LEFT JOIN agent_mapper.canonical_columns c ON c.canonical_id=d.standardized_col_id
        LEFT JOIN agent_mapper.lob_targets l ON l.lob_target_id=d.lob_target_id
        JOIN agent_mapper.catalogue_versions v ON v.catalogue_version_id=d.catalogue_version_id
        WHERE h.source_sheet_id=? AND h.active=1
        OPTION (LOOP JOIN)
    """,
        sheet_id,
    )
    fields = [column[0] for column in cursor.description]
    records = [
        {
            **dict(zip(fields, row, strict=True)),
            "mapping_decision_id": str(row[0]).lower(),
            "source_header_id": str(row[1]).lower(),
        }
        for row in cursor.fetchall()
    ]
    records.sort(key=lambda record: record["source_column_index"])
    snapshots = {}
    for record in records:
        record["provenance_json"] = (
            json.loads(record["provenance_json"]) if record["provenance_json"] else None
        )
        record.pop("source_column_index")
        record["catalogue_version_id"] = str(record["catalogue_version_id"]).lower()
        identifier = record["catalogue_version_id"]
        if identifier not in snapshots:
            snapshots[identifier] = json.loads(
                connection.execute(
                    "SELECT snapshot_json FROM agent_mapper.catalogue_versions "
                    "WHERE catalogue_version_id=?",
                    identifier,
                ).fetchone()[0]
            )
        state = snapshots[identifier]
        canonical = next(
            (
                item
                for item in state["canonical_columns"]
                if item["canonical_id"] == record["standardized_col_id"]
            ),
            None,
        )
        lob = next(
            (
                item
                for item in state["lob_targets"]
                if item["lob_target_id"] == record["lob_target_id"]
            ),
            None,
        )
        if canonical:
            record["standardized_col_name"] = canonical["canonical_name"]
        if lob:
            record["lob_target_name"] = lob["lob_target_name"]
    return records


def get_mapping_workspace(connection, file_id: str, sheet_id: str, expected_revision=None) -> dict:
    from app.db.lob_defaults import defaults_for_catalogue

    source = require_sheet(connection, file_id, sheet_id)
    revision = source["extraction"]["revision"]
    if expected_revision is not None and expected_revision != revision:
        raise HTTPException(409, "Extraction changed. Reopen the current mapping.")
    headers = get_source_headers(connection, sheet_id)
    if not headers or any(header["extraction_revision"] != revision for header in headers):
        raise HTTPException(409, "Extraction changed while loading. Reopen the current mapping.")
    defaults = defaults_for_catalogue(connection)
    from app.output_schema.catalogue import scope_catalogue

    columns, targets = scope_catalogue(
        connection,
        source.get("output_schema_id"),
        fetch_active_canonical_columns(connection),
        fetch_active_lob_targets(connection),
    )
    saved = fetch_saved_decisions(connection, sheet_id)
    for record in saved:
        record.update(
            source_lob=source.get("lob"),
            output_schema_id=source.get("output_schema_id"),
            output_schema_version=source.get("output_schema_version"),
        )
    return {
        "headers": headers,
        "extraction": source["extraction"],
        "decisions": saved,
        "source_lob": source.get("lob"),
        "output_schema_id": source.get("output_schema_id"),
        "output_schema_version": source.get("output_schema_version"),
        "canonical_columns": [
            {**column, **defaults.get(column["canonical_id"], {})} for column in columns
        ],
        "lob_targets": targets,
    }


def save_mapping_decisions(
    connection,
    file_id: str,
    sheet_id: str,
    requests: list[dict],
    semantic_result=None,
    reasoning_evidence=None,
    dry_run=False,
    approval_mode=None,
    expected_revision=None,
    commit=True,
    sheet_attestation=False,
    proposal_records=None,
    automatic_tier0=False,
    approver_id=None,
) -> dict:
    from app.db.memory import lock_memory, resolve_sheet, sync_mapping_memory
    from app.memory.config import load_overlap_threshold

    try:
        connection.execute("SET XACT_ABORT ON;")
        lock_catalogue(connection, "Shared")
        lock_memory(connection)
        version = current_version(connection)
        # Use the same file-level lock as re-extraction, keeping scope checks and writes atomic.
        connection.execute(
            "SELECT source_file_id FROM agent_mapper.source_files WITH (UPDLOCK, HOLDLOCK) "
            "WHERE source_file_id=?",
            file_id,
        ).fetchone()
        workspace = get_mapping_workspace(connection, file_id, sheet_id)
        if (
            not sheet_attestation
            and not dry_run
            and connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.sheet_mapping_runs WHERE source_sheet_id=?",
                sheet_id,
            ).fetchone()[0]
        ):
            raise HTTPException(409, "Use the sheet draft and Approve File Mapping for this sheet.")
        if (
            expected_revision is not None
            and workspace["extraction"]["revision"] != expected_revision
        ):
            raise HTTPException(409, "Extraction changed. Reopen the current mapping.")
        source = require_sheet(connection, file_id, sheet_id)
        if source.get("archived"):
            raise HTTPException(409, "Archived demo mappings are read-only.")
        if source.get("output_schema_id"):
            from app.output_schema.catalogue import schema_details

            if not schema_details(connection, source["output_schema_id"])["active"]:
                raise HTTPException(409, "The selected output schema is inactive.")
        headers = {header["source_header_id"] for header in workspace["headers"]}
        canonicals = {column["canonical_id"] for column in workspace["canonical_columns"]}
        lobs = {target["lob_target_id"] for target in workspace["lob_targets"]}
        previous = {decision["source_header_id"]: decision for decision in workspace["decisions"]}
        from app.db.lob_defaults import defaults_for_catalogue, validate_lob_selection

        defaults = defaults_for_catalogue(connection)
        validated = []
        operation_id = str(uuid4())
        for request in requests:
            request = dict(request)
            old = previous.get(str(request["source_header_id"]).lower())
            if request["standardized_col_id"] and not (
                old
                and old["standardized_col_id"] == request["standardized_col_id"]
                and old["lob_target_id"] == request["lob_target_id"]
            ):
                request["lob_target_id"], _ = validate_lob_selection(
                    defaults,
                    request["standardized_col_id"],
                    request["lob_target_id"],
                    request.get("lob_target_override", False)
                    or request.get("accept_memory", False),
                )
            if (old and request.get("revision_number") != old["revision_number"]) or (
                not old and request.get("revision_number", 0) != 0
            ):
                raise HTTPException(
                    409,
                    "This mapping changed elsewhere. Reload saved mappings "
                    "before saving again. Your local edits have not been saved.",
                )
            # Retain already-saved inactive references for review; never offer them as new choices.
            retained_c = (
                {old["standardized_col_id"]}
                if old and request["standardized_col_id"] == old["standardized_col_id"]
                else set()
            )
            retained_l = (
                {old["lob_target_id"]}
                if old and request["lob_target_id"] == old["lob_target_id"]
                else set()
            )
            validated.append(
                validate_mapping_decision(
                    request, headers, canonicals | retained_c, lobs | retained_l
                )
            )
        if len({decision["source_header_id"] for decision in validated}) != len(validated):
            raise ValueError(
                "A source header appears more than once in the save batch. Reload and try again."
            )
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        suggestions = {
            item["source_header_id"]: item
            for item in resolve_sheet(connection, file_id, sheet_id, load_overlap_threshold())[
                "suggestions"
            ]
        }
        from app.policy.service import evaluate_record, prepare_policy, validate_approval

        memory = {
            "suggestions": list(suggestions.values()),
            "context": require_sheet(connection, file_id, sheet_id),
        }
        prepared_policy = (
            None
            if automatic_tier0
            else prepare_policy(connection, workspace, validated, memory, sheet_id)
        )
        evaluations = []
        changed_ids = []
        for request in validated:
            old = previous.get(request["source_header_id"])
            record = apply_status_transition(request, old, now)
            if sheet_attestation:
                # The new persisted sheet draft already supplies the review revision boundary.
                record["status"] = request["status"]
                record["reviewed_at"] = now
            record["provenance_json"] = None
            ai_evidence = (reasoning_evidence or {}).get(request["source_header_id"])
            if ai_evidence:
                from app.reasoning.service import input_identity
                from app.semantic.config import load_semantic_settings
                from app.semantic.retrieval import prepare_retrieval

                current = prepare_retrieval(connection, file_id, sheet_id, load_semantic_settings())
                row = next(
                    (
                        item
                        for item in (semantic_result or {}).get("rows", [])
                        if item["source_header_id"] == request["source_header_id"]
                    ),
                    {},
                )
                header = next(
                    (
                        item
                        for item in current["headers"]
                        if item["source_header_id"] == request["source_header_id"]
                    ),
                    None,
                )
                if request.get("accept_ai") and (
                    not header
                    or not row.get("candidates")
                    or not current["index"]
                    or row.get("semantic_index_version_id")
                    != current["index"]["semantic_index_version_id"]
                    or request["source_header_id"] not in current["eligible"]
                    or input_identity(header, current["memory"]["context"], row)
                    != ai_evidence["input_hash"]
                ):
                    raise HTTPException(
                        409,
                        "AI evidence changed. Request a new recommendation "
                        "or choose a manual mapping.",
                    )
                recommendation = ai_evidence["result"]
                unchanged = request["standardized_col_id"] == recommendation["canonical_id"] and (
                    (
                        recommendation["decision"] == "no_valid_mapping"
                        and request["status"] in {"draft", "no_mapping"}
                    )
                    or (recommendation["decision"] == "map" and request["status"] != "no_mapping")
                )
                info = defaults.get(request["standardized_col_id"], {})
                override = bool(
                    request["standardized_col_id"]
                    and request["lob_target_id"] != info.get("default_lob_target_id")
                )
                if request.get("accept_ai") and not unchanged:
                    raise HTTPException(409, "AI acceptance does not match the recommendation.")
                accepted = unchanged and request.get("accept_ai") and not override
                record.update(
                    tier_used=("jev" if recommendation["recommendation_source"] == "jev" else "slm")
                    if accepted
                    else "manual",
                    reasoning_summary=recommendation["reasoning_summary"]
                    if accepted
                    else "User manually changed the AI recommendation.",
                    provenance_json={
                        **ai_evidence["provenance"],
                        "human_accepted": bool(accepted),
                        "recommendation_evidence": "current" if accepted else "historical",
                        "decision_kind": "mapping"
                        if request["standardized_col_id"]
                        else "no_mapping",
                    },
                )
                if recommendation["decision"] == "needs_review" and request.get("accept_ai"):
                    raise ValueError("A needs-review result cannot be accepted as an AI decision.")
            elif request.get("accept_memory"):
                suggestion = suggestions.get(request["source_header_id"], {})
                if (
                    suggestion.get("resolution") != "matched"
                    or suggestion.get("standardized_col_id") != request["standardized_col_id"]
                    or suggestion.get("lob_target_id") != request["lob_target_id"]
                    or (
                        suggestion.get("decision_kind") == "no_mapping"
                        and request["status"] not in {"draft", "no_mapping"}
                    )
                    or (
                        suggestion.get("decision_kind") != "no_mapping"
                        and request["status"] == "no_mapping"
                    )
                ):
                    raise HTTPException(
                        409,
                        "Memory evidence changed or does not match these selections. "
                        "Resolve memory again, or choose a manual mapping.",
                    )
                record.update(
                    tier_used=suggestion["tier"],
                    reasoning_summary=suggestion["reasoning_summary"],
                    provenance_json=suggestion["provenance"],
                )
            elif request.get("accept_semantic"):
                from app.semantic.config import load_semantic_settings
                from app.semantic.retrieval import prepare_retrieval

                current = prepare_retrieval(connection, file_id, sheet_id, load_semantic_settings())
                row = next(
                    (
                        row
                        for row in (semantic_result or {}).get("rows", [])
                        if row["source_header_id"] == request["source_header_id"]
                    ),
                    {},
                )
                candidate = next(
                    (
                        item
                        for item in row.get("candidates", [])
                        if item["canonical_id"] == request["standardized_col_id"]
                    ),
                    None,
                )
                if (
                    not candidate
                    or not current["index"]
                    or row.get("semantic_index_version_id")
                    != current["index"]["semantic_index_version_id"]
                    or request["source_header_id"] not in current["eligible"]
                ):
                    raise HTTPException(
                        409,
                        "Semantic evidence is unavailable or changed. Retrieve candidates "
                        "again, or select a manual mapping.",
                    )
                record.update(
                    tier_used="manual",
                    reasoning_summary="Manually selected from semantic Top-K candidates.",
                    provenance_json={
                        "source": "semantic_retrieval",
                        "selected_by": "user",
                        "semantic_index_version_id": row["semantic_index_version_id"],
                        "candidate_rank": candidate["rank"],
                        "similarity_score": candidate["similarity_score"],
                        "retrieval_evidence": candidate,
                    },
                )
            elif (
                old
                and (old.get("provenance_json") or {}).get("source") != "semantic_retrieval"
                and not any(
                    request.get(key) for key in ("accept_ai", "accept_semantic", "accept_memory")
                )
                and all(
                    request[key] == old[key] for key in ("standardized_col_id", "lob_target_id")
                )
            ):
                record.update(
                    tier_used=old["tier_used"],
                    reasoning_summary=old["reasoning_summary"]
                    if old["tier_used"] != "manual" or record["status"] == old["status"]
                    else record["reasoning_summary"],
                    provenance_json=old["provenance_json"],
                )
            elif (
                old
                and old["tier_used"] in {"jev", "slm"}
                and all(
                    request[key] == old[key] for key in ("standardized_col_id", "lob_target_id")
                )
            ):
                record.update(
                    tier_used=old["tier_used"],
                    reasoning_summary=old["reasoning_summary"],
                    provenance_json=old["provenance_json"],
                )
            elif (
                old
                and old.get("provenance_json", {})
                and (old["provenance_json"] or {}).get("original_recommendation")
            ):
                record.update(
                    reasoning_summary="User manually changed the AI recommendation.",
                    provenance_json={
                        **old["provenance_json"],
                        "human_accepted": False,
                        "recommendation_evidence": "historical",
                        "decision_kind": "mapping"
                        if request["standardized_col_id"]
                        else "no_mapping",
                    },
                )
            elif (
                old
                and (old.get("provenance_json") or {}).get("lob_selection")
                and not old["provenance_json"].get("source")
                and all(
                    request[key] == old[key] for key in ("standardized_col_id", "lob_target_id")
                )
            ):
                record["provenance_json"] = old["provenance_json"]
            elif old and old["tier_used"] != "manual":
                record["reasoning_summary"] = "User manually changed the memory suggestion."
            if request["standardized_col_id"]:
                info = defaults.get(request["standardized_col_id"], {})
                if (
                    request.get("lob_target_override")
                    and request["lob_target_id"] != info.get("default_lob_target_id")
                ) or ai_evidence:
                    record["provenance_json"] = {
                        **(record["provenance_json"] or {}),
                        "lob_selection": {
                            "default_lob_target_id": info.get("default_lob_target_id"),
                            "selected_lob_target_id": request["lob_target_id"],
                            "human_override": request["lob_target_id"]
                            != info.get("default_lob_target_id"),
                        },
                    }
            if ai_evidence and unchanged and override and not dry_run:
                from app.reasoning.provenance import digest
                from app.reasoning.staging import stage_discovery

                stage_discovery(
                    connection,
                    header,
                    current["memory"]["context"],
                    recommendation,
                    record["provenance_json"],
                    request["lob_target_id"],
                    digest(
                        {
                            "input": ai_evidence["input_hash"],
                            "human_lob_target": request["lob_target_id"],
                        }
                    ),
                )
            if proposal_records and request["source_header_id"] in proposal_records:
                proposal = proposal_records[request["source_header_id"]]
                if proposal["tier_used"].startswith("tier_"):
                    current_memory = suggestions.get(request["source_header_id"], {})
                    if current_memory.get("resolution") != "matched" or any(
                        current_memory.get(key) != proposal.get(key)
                        for key in ("standardized_col_id", "lob_target_id")
                    ):
                        raise HTTPException(
                            409, "Memory evidence changed. Re-run or review a manual decision."
                        )
                record.update(
                    tier_used=proposal["tier_used"],
                    reasoning_summary=proposal["reasoning_summary"],
                    provenance_json=proposal.get("provenance_json"),
                )
                if (
                    prepared_policy
                    and proposal.get("conflict_resolution")
                    and proposal["tier_used"] == "manual"
                ):
                    prepared_policy["memory"][request["source_header_id"]] = {
                        "resolution": "reviewer_resolved"
                    }
                    record["provenance_json"] = {
                        **(record["provenance_json"] or {}),
                        "memory_conflict_resolution": proposal["conflict_resolution"],
                    }
            if automatic_tier0:
                evidence = suggestions.get(request["source_header_id"], {})
                kind = "no_mapping" if request["status"] == "no_mapping" else "mapping"
                if (
                    not sheet_attestation
                    or record["tier_used"] != "tier_0"
                    or request["status"] not in {"approved", "no_mapping"}
                    or evidence.get("resolution") != "matched"
                    or evidence.get("tier") != "tier_0"
                    or evidence.get("decision_kind") != kind
                    or any(
                        evidence.get(key) != record[key]
                        for key in ("standardized_col_id", "lob_target_id")
                    )
                ):
                    raise HTTPException(409, "Automatic approval requires exact Tier 0 decisions.")
                # A repeat run must not replace a previous human attestation.
                if old and all(
                    old[key] == record[key]
                    for key in ("status", "standardized_col_id", "lob_target_id")
                ):
                    continue
                record["provenance_json"] = {
                    **(record["provenance_json"] or {}),
                    "approval_mode": "automatic_tier_0",
                }
                governance = {"guardrails": []}
            else:
                governance = evaluate_record(
                    connection, record, request, prepared_policy, version, old
                )
                evaluations.append({"source_header_id": record["source_header_id"], **governance})
                if dry_run:
                    continue
                validate_approval(
                    record,
                    governance,
                    not sheet_attestation
                    and (
                        approval_mode == "bulk"
                        or sum(item["status"] in {"approved", "no_mapping"} for item in requests)
                        > 1
                    ),
                )
                record["provenance_json"] = {
                    **(record["provenance_json"] or {}),
                    "governance": governance,
                }
            if workspace.get("output_schema_id"):
                record["provenance_json"]["output_schema"] = {
                    "id": workspace["output_schema_id"],
                    "version": workspace["output_schema_version"],
                    "source_lob": workspace["source_lob"],
                }
            semantic_provenance_changed = (
                old
                and (
                    request.get("accept_semantic")
                    or ai_evidence
                    or request.get("lob_target_override")
                    or (old.get("provenance_json") or {}).get("source") == "semantic_retrieval"
                )
                and {
                    key: value
                    for key, value in (record["provenance_json"] or {}).items()
                    if key != "governance"
                }
                != {
                    key: value
                    for key, value in (old.get("provenance_json") or {}).items()
                    if key != "governance"
                }
            )
            if (
                old
                and not request.get("rule_overrides")
                and not semantic_provenance_changed
                and all(
                    record[key] == old[key]
                    for key in ("standardized_col_id", "lob_target_id", "status")
                )
            ):
                continue
            if old:
                connection.execute(
                    """
                    UPDATE agent_mapper.mapping_decisions
                    SET standardized_col_id=?, lob_target_id=?, status=?, tier_used=?,
                        confidence=NULL, reasoning_summary=?, reviewed_at=?,
                        updated_at=SYSUTCDATETIME(), catalogue_version_id=?
                        , provenance_json=?, revision_number=revision_number+1
                        WHERE source_header_id=?
                """,
                    record["standardized_col_id"],
                    record["lob_target_id"],
                    record["status"],
                    record["tier_used"],
                    record["reasoning_summary"],
                    record["reviewed_at"],
                    version["catalogue_version_id"],
                    json.dumps(record["provenance_json"], sort_keys=True)
                    if record["provenance_json"]
                    else None,
                    record["source_header_id"],
                )
            else:
                identifier = str(uuid4())
                connection.execute(
                    """
                    INSERT INTO agent_mapper.mapping_decisions
                        (mapping_decision_id, source_header_id, standardized_col_id, lob_target_id,
                         tier_used, reasoning_summary, status, confidence,
                         reviewed_at, catalogue_version_id,provenance_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
                """,
                    identifier,
                    record["source_header_id"],
                    record["standardized_col_id"],
                    record["lob_target_id"],
                    record["tier_used"],
                    record["reasoning_summary"],
                    record["status"],
                    record["reviewed_at"],
                    version["catalogue_version_id"],
                    json.dumps(record["provenance_json"], sort_keys=True)
                    if record["provenance_json"]
                    else None,
                )
            governed = {
                **record,
                "catalogue_version_id": version["catalogue_version_id"],
                "revision_number": old["revision_number"] + 1 if old else 1,
            }
            append_event(
                connection,
                operation_id,
                "mapping_decision",
                old["mapping_decision_id"] if old else identifier,
                mapping_event(old, governed),
                mapping_snapshot(old) if old else None,
                mapping_snapshot(governed),
                {
                    "bulk_operation": len(requests) > 1,
                    "selected_count": len(requests),
                    **({"approval_mode": "automatic_tier_0"} if automatic_tier0 else {}),
                },
                version["catalogue_version_id"],
                actor_type="system" if automatic_tier0 else "user",
                actor_id=approver_id or "local_user",
            )
            for rule in governance["guardrails"]:
                if rule.get("override_reason"):
                    append_event(
                        connection,
                        operation_id,
                        "mapping_decision",
                        old["mapping_decision_id"] if old else identifier,
                        "mapping_rule_overridden",
                        metadata={
                            "rule_id": rule["rule_id"],
                            "original_result": "review",
                            "override_result": "pass",
                            "override_reason": rule["override_reason"],
                            "policy_version_id": governance["policy_version_id"],
                            "mapping_revision_number": governed["revision_number"],
                        },
                        catalogue_version_id=version["catalogue_version_id"],
                    )
            changed_ids.append(old["mapping_decision_id"] if old else identifier)
        if dry_run:
            connection.rollback()
            return {"evaluations": evaluations}
        if changed_ids:
            sync_mapping_memory(connection, changed_ids)
        result = get_mapping_workspace(connection, file_id, sheet_id)
        if commit:
            connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise

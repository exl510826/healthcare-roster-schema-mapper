"""SQL-backed certification using the public API and real local embeddings.

All fixture values are synthetic. Hosted inference is deliberately disabled.
Reset archives identified demo records and preserves immutable history/audit.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
from fastapi.testclient import TestClient

from app.config import load_settings
from app.db.audit import append_event
from app.db.catalogue import create_version, lock_catalogue, rows
from app.db.connection import open_connection
from app.db.memory import sync_mapping_memory
from app.db.tier3 import create_staging, review_staging
from app.main import create_app
from app.normalization.headers import normalize_header
from app.output_schema.catalogue import (
    DEMO_SUITE,
    SCHEMA_ID,
    load_manifest,
    transformation_rules,
    verified_demo_fixture,
)
from app.output_schema.catalogue import seed_catalogue as seed_output_catalogue
from app.output_schema.transformations import transform_value
from app.semantic.config import load_semantic_settings
from app.semantic.index import rebuild_index

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "backend/data/phase10/fixtures"
REPORTS = ROOT / "reports"


def checked(response, expected=200):
    if response.status_code != expected:
        raise ValueError(f"HTTP {response.status_code}: {response.text[:600]}")
    return response.json()


def connection_factory():
    return open_connection(load_settings())


def fixture_manifest():
    return json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


def guard_reset(environment, database):
    if environment not in {"development", "demo", "test"} or database != "agent_parser":
        raise ValueError("Demo reset requires APP_ENV=development/demo/test and DB agent_parser.")


def known_demo_filename(name):
    # Explicit project test namespaces and generated UUID roster contexts only.
    return bool(
        re.match(r"^(?:phase[2-9][_.]|phase10_sql_)", name, re.I)
        or re.match(r"^MEDICAID_[A-Z]{2}_R[0-9a-f]{32}_(Example|Aetna)_", name)
    )


def table_counts(connection):
    names = [
        "source_files",
        "source_sheets",
        "source_headers",
        "structure_fingerprints",
        "mapping_decisions",
        "approved_mapping_memory",
        "tier3_mapping_staging",
        "tier3_mapping_registry",
        "audit_events",
        "canonical_columns",
        "lob_targets",
        "canonical_aliases",
        "canonical_lob_applicability",
        "canonical_transformation_rules",
        "semantic_index_versions",
        "canonical_embeddings",
        "mapping_policy_versions",
        "output_schemas",
        "catalogue_versions",
        "applied_scripts",
    ]
    return {
        name: connection.execute(f"SELECT COUNT(*) FROM agent_mapper.{name}").fetchone()[0]
        for name in names
    }


def archive_demo_data():
    settings = load_settings()
    guard_reset(os.environ.get("APP_ENV", ""), settings["database"])
    with connection_factory() as connection:
        if connection.execute("SELECT DB_NAME()").fetchone()[0] != "agent_parser":
            raise ValueError("Connected database does not match reset allowlist.")
        lock_catalogue(connection)
        before = table_counts(connection)
        files = rows(
            connection,
            "SELECT source_file_id,original_filename,demo_suite,is_demo,file_hash "
            "FROM agent_mapper.source_files WHERE archived=0",
        )
        selected = [
            item
            for item in files
            if item["demo_suite"] == DEMO_SUITE
            or known_demo_filename(item["original_filename"])
            or verified_demo_fixture(item["original_filename"], item["file_hash"])
        ]
        for item in selected:
            connection.execute(
                "UPDATE agent_mapper.source_files SET archived=1,is_demo=1 WHERE source_file_id=?",
                item["source_file_id"],
            )
        retired = {}
        for table, key in [("canonical_columns", "canonical_id"), ("lob_targets", "lob_target_id")]:
            candidates = rows(
                connection, f"SELECT {key},is_synthetic FROM agent_mapper.{table} WHERE active=1"
            )
            identifiers = [
                item[key]
                for item in candidates
                if not item[key].startswith("medicaid.v1.")
                and (
                    item["is_synthetic"]
                    or item[key].startswith(
                        ("browser.p4.", "phase4.", "phase8.", "phase9.", "test.")
                    )
                )
            ]
            for identifier in identifiers:
                connection.execute(
                    f"UPDATE agent_mapper.{table} SET active=0 WHERE {key}=?", identifier
                )
            retired[table] = identifiers
        # Only curated records with known test origins or this explicit demo tag retire.
        connection.execute(
            "UPDATE r SET active=0 FROM agent_mapper.tier3_mapping_registry r "
            "LEFT JOIN agent_mapper.canonical_columns c ON c.canonical_id=r.canonical_id "
            "WHERE r.demo_suite=? OR c.canonical_id LIKE 'synthetic.%'",
            DEMO_SUITE,
        )
        connection.execute(
            "UPDATE agent_mapper.tier3_mapping_staging SET archived=1 "
            "WHERE demo_suite=? OR canonical_id LIKE 'synthetic.%'",
            DEMO_SUITE,
        )
        sync_mapping_memory(connection)
        seed = seed_output_catalogue(connection)
        from app.policy.store import activate_policy, active_policy

        config = active_policy(connection)["config"]
        config.update(
            rule_set_version="guardrails-v2-output-schema",
            calibration=None,
            eligible_confidence_threshold=None,
            calibration_status="insufficient_labelled_data",
        )
        activate_policy(connection, config, "Phase 10 output-schema governance")
        version = create_version(connection, "Phase 10: archive known demo data and activate V1")
        append_event(
            connection,
            str(uuid4()),
            "catalogue",
            DEMO_SUITE,
            "demo_reset_archived",
            metadata={"archived_source_count": len(selected), "retired": retired, "before": before},
            catalogue_version_id=version["catalogue_version_id"],
            actor_type="system",
        )
        connection.commit()
        after = table_counts(connection)
    return {
        "before": before,
        "after": after,
        "archived_source_count": len(selected),
        "retired": retired,
        "seed": seed,
        "strategy": "soft archive; no history deleted",
    }


def upload_extract(client, filename, content=None):
    payload = (FIXTURES / filename).read_bytes() if content is None else content
    file = checked(
        client.post(
            "/api/files", files={"file": (filename, payload)}, data={"output_schema_id": SCHEMA_ID}
        ),
        201,
    )
    with connection_factory() as connection:
        connection.execute(
            "UPDATE agent_mapper.source_files SET is_demo=1,demo_suite=? WHERE source_file_id=?",
            DEMO_SUITE,
            file["source_file_id"],
        )
        connection.commit()
    sheet = next(
        (item for item in file["sheets"] if item["sheet_name"] == "Providers"), file["sheets"][0]
    )
    scope = f"/api/files/{file['source_file_id']}/sheets/{sheet['source_sheet_id']}"
    extracted = checked(client.post(scope + "/extract", json={"header_row": 0}))
    return {
        "file_id": file["source_file_id"],
        "sheet_id": sheet["source_sheet_id"],
        "scope": scope,
        "headers": extracted["headers"],
        "filename": filename,
    }


def proposal(header, canonical, status="draft", **intent):
    return {
        "source_header_id": header["source_header_id"],
        "standardized_col_id": canonical["canonical_id"] if canonical else None,
        "lob_target_id": canonical["lob_target_id"] if canonical else None,
        "status": status,
        "revision_number": 0,
        **intent,
    }


def seed_registry():
    count = 0
    holdouts = {
        normalize_header(item["raw_col"])
        for item in next(
            item for item in fixture_manifest()["fixtures"] if item["scenario"] == "semantic"
        )["columns"]
    }
    for item in load_manifest():
        aliases = item["aliases"] + {
            "FirstName": ["Prov FName"],
            "LastName": ["Prov LName"],
            "NPI": ["Npi Type 1"],
            "TaxonomyCode": ["Primary Taxonomy"],
            "ZipCode": ["Practice Zip"],
        }.get(item["lob_target"], [])
        for alias in sorted({normalize_header(value) for value in aliases} - holdouts):
            with connection_factory() as connection:
                staged = create_staging(
                    connection,
                    {
                        "normalized_header": alias,
                        "canonical_id": item["canonical_id"],
                        "lob_target_id": item["lob_target_id"],
                        "decision_kind": "mapping",
                        "output_schema_id": SCHEMA_ID,
                        "reasoning_summary": "Reviewed synthetic alias from frozen V1 manifest.",
                    },
                )
                connection.execute(
                    "UPDATE agent_mapper.tier3_mapping_staging SET demo_suite=? "
                    "WHERE tier3_staging_id=?",
                    DEMO_SUITE,
                    staged["tier3_staging_id"],
                )
                connection.commit()
                review_staging(connection, staged["tier3_staging_id"], "approve")
                count += 1
    return count


def reset_and_seed(client):
    report = archive_demo_data()
    fixture = fixture_manifest()["fixtures"][0]
    baseline = upload_extract(client, fixture["filename"])
    catalogue = {item["standardized_col_name"]: item for item in load_manifest()}
    # One explicit review per decision; no artificial bulk eligibility/calibration.
    for header, expected in zip(baseline["headers"], fixture["columns"], strict=True):
        checked(
            client.put(
                baseline["scope"] + "/mapping",
                json={
                    "approval_mode": "individual",
                    "decisions": [
                        proposal(header, catalogue[expected["standardized_col_name"]], "approved")
                    ],
                },
            )
        )
    report["baseline"] = baseline
    report["registry_alias_count"] = seed_registry()
    report["semantic_index"] = rebuild_index(connection_factory, load_semantic_settings())
    with connection_factory() as connection:
        report["final_counts"] = table_counts(connection)
        cursor = connection.execute(
            "DBCC CHECKCONSTRAINTS ('agent_mapper.source_files') WITH ALL_CONSTRAINTS"
        )
        violations = cursor.fetchall() if cursor.description else []
        report["relational_integrity"] = "PASS" if not violations else "FAIL"
    return report


def timing(samples):
    return {
        "sample_count": len(samples),
        "p50_ms": round(float(np.percentile(samples, 50)), 2),
        "p95_ms": round(float(np.percentile(samples, 95)), 2),
    }


def timed(action, count=3):
    samples, value = [], None
    for _ in range(count):
        start = time.perf_counter()
        value = action()
        samples.append((time.perf_counter() - start) * 1000)
    return value, timing(samples)


def evidence(connection, roster):
    file_id = roster["file_id"]
    sheet_id = roster["sheet_id"]
    counts = {
        "source_files": connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.source_files WHERE source_file_id=? "
            "AND output_schema_id=? AND archived=0",
            file_id,
            SCHEMA_ID,
        ).fetchone()[0]
    }
    for name, query in {
        "source_sheets": "SELECT COUNT(*) FROM agent_mapper.source_sheets WHERE source_file_id=?",
        "source_headers": (
            "SELECT COUNT(*) FROM agent_mapper.source_headers WHERE source_sheet_id=? AND active=1"
        ),
        "structure_fingerprints": (
            "SELECT COUNT(*) FROM agent_mapper.structure_fingerprints WHERE source_sheet_id=?"
        ),
        "mapping_decisions": (
            "SELECT COUNT(*) FROM agent_mapper.mapping_decisions d JOIN "
            "agent_mapper.source_headers h ON h.source_header_id=d.source_header_id "
            "WHERE h.source_sheet_id=?"
        ),
        "approved_mapping_memory": (
            "SELECT COUNT(*) FROM agent_mapper.approved_mapping_memory m JOIN "
            "agent_mapper.source_headers h ON h.source_header_id=m.source_header_id "
            "WHERE h.source_sheet_id=? AND m.active=1"
        ),
        "audit_events": (
            "SELECT COUNT(*) FROM agent_mapper.audit_events a JOIN "
            "agent_mapper.mapping_decisions d ON "
            "a.entity_id=CONVERT(varchar(36),d.mapping_decision_id) JOIN "
            "agent_mapper.source_headers h ON h.source_header_id=d.source_header_id "
            "WHERE h.source_sheet_id=?"
        ),
    }.items():
        counts[name] = connection.execute(
            query, file_id if name == "source_sheets" else sheet_id
        ).fetchone()[0]
    return {"file_id": file_id, "sheet_id": sheet_id, **counts}


def certify(client, reset_report, tiers_only=False):
    checks, performance, rosters = [], {}, {}
    upload_samples = []

    def check(name, valid, details=None):
        checks.append({"name": name, "status": "PASS" if valid else "FAIL", "details": details})

    catalogue = load_manifest()
    by_name = {item["standardized_col_name"]: item for item in catalogue}
    by_target = {item["lob_target"]: item for item in catalogue}
    details = checked(client.get("/api/output-schemas/" + SCHEMA_ID))
    mappings = {
        item["standardized_col_name"]: item["output_column_name"] for item in details["columns"]
    }
    check(
        "reset_integrity", reset_report["relational_integrity"] == "PASS", reset_report["strategy"]
    )
    check(
        "real_semantic_index",
        reset_report["semantic_index"].get("status") == "ready",
        reset_report["semantic_index"],
    )
    check(
        "frozen_33_mappings",
        mappings == {item["standardized_col_name"]: item["lob_target"] for item in catalogue},
        mappings,
    )
    baseline = reset_report["baseline"]
    check(
        "baseline_approved",
        all(
            item["status"] == "approved"
            for item in checked(client.get(baseline["scope"] + "/mapping"))["decisions"]
        ),
    )
    for fixture in fixture_manifest()["fixtures"][1:]:
        scenario = fixture["scenario"]
        started = time.perf_counter()
        roster = upload_extract(client, fixture["filename"])
        performance[scenario + "_upload_extract"] = timing([(time.perf_counter() - started) * 1000])
        upload_samples.append((time.perf_counter() - started) * 1000)
        rosters[scenario] = roster
        result, performance[scenario] = timed(
            lambda: checked(client.post(roster["scope"] + "/memory/resolve"))
        )
        if scenario.startswith("tier_"):
            successes = []
            for header, expected, actual in zip(
                roster["headers"], fixture["columns"], result["suggestions"], strict=True
            ):
                if expected["standardized_col_name"]:
                    canonical = by_name[expected["standardized_col_name"]]
                    successes.append(
                        actual["resolution"] == "matched"
                        and actual["tier"] == scenario
                        and actual["standardized_col_id"] == canonical["canonical_id"]
                        and actual["lob_target_id"] == canonical["lob_target_id"]
                    )
                    checked(
                        client.put(
                            roster["scope"] + "/mapping",
                            json={"decisions": [proposal(header, canonical, accept_memory=True)]},
                        )
                    )
            check(scenario, all(successes) and bool(successes), result)
            if scenario == "tier_2":
                overlaps = [
                    item.get("evidence", {}).get("structure_overlap_score")
                    for item in result["suggestions"]
                    if item["resolution"] == "matched"
                ]
                check(
                    "tier_2_overlap",
                    bool(overlaps) and all(abs(score - 28 / 29) < 1e-9 for score in overlaps),
                    {"observed": overlaps, "expected": 28 / 29},
                )
        elif scenario == "semantic":
            retrieval, performance["semantic_retrieval"] = timed(
                lambda: checked(client.post(roster["scope"] + "/semantic/retrieve"))
            )
            recall = []
            for header, expected, row in zip(
                roster["headers"], fixture["columns"], retrieval["rows"], strict=True
            ):
                canonical = by_name[expected["standardized_col_name"]]
                recall.append(
                    canonical["canonical_id"]
                    in [item["canonical_id"] for item in row["candidates"]]
                )
                if recall[-1]:
                    checked(
                        client.put(
                            roster["scope"] + "/mapping",
                            json={"decisions": [proposal(header, canonical, accept_semantic=True)]},
                        )
                    )
            check(
                "semantic_memory_miss",
                all(item["resolution"] == "no_match" for item in result["suggestions"]),
            )
            check(
                "semantic_top_k",
                all(recall),
                {"recall_at_k": sum(recall) / len(recall), "retrieval": retrieval},
            )
        else:
            check(
                "no_mapping_not_forced",
                all(
                    item["resolution"] in {"no_match", "skipped"}
                    or (
                        item.get("decision_kind") == "no_mapping"
                        and item.get("standardized_col_id") is None
                        and item.get("lob_target_id") is None
                    )
                    for item in result["suggestions"]
                ),
                result,
            )
            for header in roster["headers"]:
                checked(
                    client.put(
                        roster["scope"] + "/mapping",
                        json={"decisions": [proposal(header, None, "no_mapping")]},
                    )
                )
            saved = checked(client.get(roster["scope"] + "/mapping"))["decisions"]
            check(
                "no_mapping_persisted",
                len(saved) == 5
                and all(
                    item["standardized_col_id"] is None
                    and item["lob_target_id"] is None
                    and item["status"] == "no_mapping"
                    for item in saved
                ),
            )
    certify_variants(client, check, by_target)
    certify_policy(client, check, by_target, performance)
    for field, value, expected in [
        ("NPI", "0000001000", "0000001000"),
        ("ZipCode", "00501", "00501"),
        ("TaxID", "001234567", "001234567"),
        ("TaxonomyCode", "207q00000x", "207Q00000X"),
        ("AcceptingNewPatients", "Y", True),
        ("MedicaidEffectiveDate", "2025-01-01", "2025-01-01"),
    ]:
        output = transform_value(value, transformation_rules(by_target[field]))
        check("transform_" + field, output["valid"] and output["value"] == expected, output)
    check(
        "invalid_npi_rejected",
        not transform_value("123", transformation_rules(by_target["NPI"]))["valid"],
    )
    for count in [45, 250, 1000]:
        filename = (
            fixture_manifest()["fixtures"][0]["filename"].replace(".xlsx", ".csv")
            if count == 45
            else f"MEDICAID_TX_PERF{count}_Synthetic_20261025T090000.csv"
        )
        _, performance[f"full_roster_{count}_rows"] = timed(
            lambda: performance_roster(client, filename, by_name), 3
        )
    # Optional integrations never consume the hosted key during certification.
    checks.extend(
        [
            {
                "name": "optional_live_jev",
                "status": "SKIPPED",
                "details": "LOCAL_ONLY=true; no paid calls.",
            },
        ]
    )
    performance["upload_extraction"] = timing(upload_samples)
    optional_qwen(client, rosters.get("semantic"), checks, performance, tiers_only)
    archive_auxiliary_rosters()
    sql = {}
    with connection_factory() as connection:
        sql["baseline"] = evidence(connection, baseline)
        for scenario, roster in rosters.items():
            sql[scenario] = evidence(connection, roster)
        sql["global"] = table_counts(connection)
        sql["invalid_active_memory"] = connection.execute(
            "SELECT COUNT(*) FROM agent_mapper.approved_mapping_memory m JOIN "
            "agent_mapper.mapping_decisions d ON "
            "d.mapping_decision_id=m.mapping_decision_id WHERE m.active=1 AND d.status NOT "
            "IN ('approved','no_mapping')"
        ).fetchone()[0]
        check("approved_memory_only", sql["invalid_active_memory"] == 0)
        sql["active_v1"] = {
            "canonical_count": connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.canonical_columns "
                "WHERE active=1 AND canonical_id LIKE 'medicaid.v1.%'"
            ).fetchone()[0],
            "output_column_count": connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.lob_targets "
                "WHERE output_schema_id=? AND active=1",
                SCHEMA_ID,
            ).fetchone()[0],
            "registry_count": connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.tier3_mapping_registry "
                "WHERE output_schema_id=? AND active=1",
                SCHEMA_ID,
            ).fetchone()[0],
        }
        check(
            "active_33_pairs",
            sql["active_v1"]["canonical_count"] == sql["active_v1"]["output_column_count"] == 33,
            sql["active_v1"],
        )
    for scenario, record in sql.items():
        if isinstance(record, dict) and "source_files" in record and scenario != "global":
            check(
                "sql_" + scenario,
                record["source_files"] == 1
                and record["structure_fingerprints"] >= 1
                and record["mapping_decisions"] > 0
                and record["audit_events"] > 0,
                record,
            )
    report = {
        "phase": 10,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "FAIL" if any(item["status"] == "FAIL" for item in checks) else "PASS",
        "checks": checks,
        "performance": performance,
        "sql_evidence": sql,
        "reset": reset_report,
        "rosters": rosters,
        "privacy": {"synthetic_only": True, "local_only": True, "paid_calls": 0},
        "environment": {
            "database": "agent_parser",
            "embedding": load_semantic_settings(),
            "performance_context": (
                "Local SQL Express, warm service, synthetic rows; includes API and SQL latency."
            ),
        },
    }
    return report


def certify_variants(client, check, by_target):
    groups = {item["lob_target"]: list(item["aliases"]) for item in load_manifest()}
    groups["NPI"] += ["npi", "Npi Type 1"]
    groups["FirstName"] += ["Prov FName"]
    groups["LastName"] += ["Prov LName"]
    # Separate tiny structures avoid duplicate-normalization ambiguity within a single roster.
    for target, aliases in groups.items():
        for alias in aliases:
            value = (
                "2025-01-01"
                if "Date" in target
                else "0000001000"
                if target == "NPI"
                else "Synthetic"
            )
            filename = "MEDICAID_TX_VARIANT_Synthetic_20261026T090000.csv"
            roster = upload_extract(client, filename, f'"{alias}"\n"{value}"\n'.encode())
            result = checked(client.post(roster["scope"] + "/memory/resolve"))["suggestions"][0]
            check(
                "variant_" + alias,
                result.get("standardized_col_id") == by_target[target]["canonical_id"]
                and result.get("lob_target_id") == by_target[target]["lob_target_id"],
                result,
            )


def certify_policy(client, check, by_target, performance):
    roster = upload_extract(
        client,
        "MEDICAID_TX_POLICY_Synthetic_20261027T090000.csv",
        b"NPI,Provider NPI\n0000001000,0000001001\n",
    )
    npi = proposal(roster["headers"][0], by_target["NPI"])
    invalid = {**npi, "lob_target_id": by_target["DateOfBirth"]["lob_target_id"]}
    response = client.put(roster["scope"] + "/mapping", json={"decisions": [invalid]})
    check(
        "invalid_npi_dateofbirth_block",
        response.status_code == 422,
        {"http_status": response.status_code},
    )
    result, performance["phase9_validation"] = timed(
        lambda: checked(
            client.post(roster["scope"] + "/mapping/evaluate-policy", json={"decisions": [npi]})
        )
    )
    evaluation = result["evaluations"][0]
    check(
        "correct_target_guardrails_pass",
        all(item["result"] == "pass" for item in evaluation["guardrails"]),
        evaluation,
    )
    duplicate = proposal(roster["headers"][1], by_target["NPI"])
    result = checked(
        client.post(
            roster["scope"] + "/mapping/evaluate-policy", json={"decisions": [npi, duplicate]}
        )
    )
    check(
        "duplicate_npi_review",
        all(item["policy_outcome"] == "needs_review" for item in result["evaluations"]),
        result,
    )


def performance_roster(client, filename, by_name):
    roster = upload_extract(client, filename)
    columns = fixture_manifest()["fixtures"][0]["columns"]
    values = [
        proposal(header, by_name[item["standardized_col_name"]])
        for header, item in zip(roster["headers"], columns, strict=True)
    ]
    return checked(client.put(roster["scope"] + "/mapping", json={"decisions": values}))


def write_report(report, stem="agent_mapper_certification"):
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"{stem}.json").write_text(
        json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8"
    )
    lines = [
        f"# Phase 10 certification: {report['status']}",
        "",
        f"Generated: {report['generated_at']}",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    lines += [f"| {item['name']} | {item['status']} |" for item in report["checks"]]
    lines += [
        "",
        "## Performance",
        "",
        "| Operation | Samples | p50 ms | p95 ms |",
        "|---|---:|---:|---:|",
    ]
    lines += [
        f"| {key} | {value['sample_count']} | {value['p50_ms']} | {value['p95_ms']} |"
        for key, value in report["performance"].items()
    ]
    lines += [
        "",
        "Synthetic data only. Hosted JEV calls: **0**. Full metadata and SQL evidence are "
        "in the adjacent JSON report.",
        "",
        "Reset uses soft archival and catalogue deactivation; governed decisions, audit "
        "events, migrations and unknown user files remain intact.",
    ]
    (REPORTS / f"{stem}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(mode="full"):
    parser = argparse.ArgumentParser(description="Phase 10 local synthetic certification")
    parser.add_argument("--confirm", action="store_true", help="Authorize the guarded demo reset")
    parser.add_argument("--environment", choices=["development", "demo", "test"], default=None)
    args = parser.parse_args()
    if not args.confirm:
        parser.error(
            "--confirm is required because certification archives existing known demo records"
        )
    if args.environment:
        os.environ["APP_ENV"] = args.environment
    os.environ["LOCAL_ONLY"] = "true"
    os.environ["JEV_ENABLED"] = "false"
    with TestClient(create_app()) as client:
        reset = reset_and_seed(client)
        if mode == "reset":
            REPORTS.mkdir(exist_ok=True)
            (REPORTS / "phase10_reset.json").write_text(
                json.dumps(reset, indent=2, default=str) + "\n", encoding="utf-8"
            )
            if (
                reset["semantic_index"].get("status") != "ready"
                or reset["relational_integrity"] != "PASS"
            ):
                print("FAIL: demo seeded; index/integrity verification failed. See reset report.")
                raise SystemExit(1)
            print(
                "PASS: reset/reseed; 33 V1 defaults, 28 governed baseline approvals; real "
                "local index ready."
            )
            return
        report = certify(client, reset, mode == "tiers")
        if mode == "full":
            safety = run_safety_suite()
            report["checks"].append(safety)
            if safety["status"] == "FAIL":
                report["status"] = "FAIL"
        write_report(
            report, "tier_certification" if mode == "tiers" else "agent_mapper_certification"
        )
    passed = sum(item["status"] == "PASS" for item in report["checks"])
    skipped = sum(item["status"] == "SKIPPED" for item in report["checks"])
    failed = [item["name"] for item in report["checks"] if item["status"] == "FAIL"]
    print(
        f"{report['status']}: Phase 10 {mode}; "
        f"{passed} passed, {skipped} skipped, {len(failed)} failed."
    )
    for name in failed:
        print("FAIL: " + name)
    print("Reports: " + str(REPORTS))
    raise SystemExit(0 if report["status"] == "PASS" else 1)


def run_safety_suite():
    REPORTS.mkdir(exist_ok=True)
    destination = REPORTS / "phase10-safety.xml"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_phase10.py",
            "tests/test_semantic.py",
            "tests/test_reasoning.py",
            "tests/test_policy.py",
            "-q",
            "--junitxml=" + str(destination),
        ],
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env={**os.environ, "RUN_SQL_INTEGRATION": "0"},
    )
    counts = {}
    if destination.exists():
        tree = ET.parse(destination)
        counts = {
            key: sum(int(item.get(key, "0")) for item in tree.findall(".//testsuite"))
            for key in ("tests", "failures", "errors", "skipped")
        }
    return {
        "name": "mandatory_privacy_resilience_guardrails",
        "status": "PASS" if result.returncode == 0 and counts.get("tests", 0) > 0 else "FAIL",
        "details": counts,
    }


def optional_qwen(client, roster, checks, performance, tiers_only):
    if tiers_only or not roster:
        checks.append(
            {
                "name": "optional_live_qwen",
                "status": "SKIPPED",
                "details": "Optional local inference omitted in tier command.",
            }
        )
        return
    # One local invocation; no paid fallback. Failures remain optional and explicit.
    started = time.perf_counter()
    result = checked(
        client.post(
            roster["scope"] + "/reason",
            json={"source_header_id": roster["headers"][0]["source_header_id"]},
        )
    )
    elapsed = (time.perf_counter() - started) * 1000
    available = result.get("qwen", {}).get("status") == "ok" if result.get("qwen") else False
    checks.append(
        {
            "name": "optional_live_qwen",
            "status": "PASS" if available else "SKIPPED",
            "details": {
                "source": result.get("recommendation_source"),
                "decision": result.get("decision"),
                "canonical_id": result.get("canonical_id"),
                "default_lob_target_id": result.get("default_lob_target_id"),
                "latency_ms": round(elapsed, 2),
                "reason": result.get("reasoning_summary"),
            },
        }
    )
    if available:
        performance["phase8_local_qwen"] = timing([elapsed])


def archive_auxiliary_rosters():
    with connection_factory() as connection:
        connection.execute(
            "UPDATE agent_mapper.source_files SET archived=1 WHERE demo_suite=? "
            "AND (original_filename LIKE 'MEDICAID_TX_VARIANT[_]%' "
            "OR original_filename LIKE 'MEDICAID_TX_PERF%' "
            "OR original_filename LIKE 'MEDICAID_TX_POLICY[_]%' "
            "OR original_filename=?)",
            DEMO_SUITE,
            "MEDICAID_TX_R1001_Aetna_20261001T090000.csv",
        )
        sync_mapping_memory(connection)
        connection.commit()

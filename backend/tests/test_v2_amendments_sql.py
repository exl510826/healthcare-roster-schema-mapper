"""Migration and workflow tests may write only to the named isolated database."""

import io
import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import load_settings
from app.db.catalogue import get_record, snapshot
from app.db.connection import open_connection
from app.db.lob_defaults import defaults_for_catalogue
from app.db.migrate import BACKEND, apply_scripts
from app.output_schema.catalogue import schema_details
from app.output_schema.v2_amendments import amendment_fields
from app.output_schema.vectors import SCHEMA_ID
from tests.test_cr002_sql import approve, confirm, extract, start

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_V2_AMENDMENTS_SQL") != "1", reason="Isolated V2 SQL suite only"
)


def v1_snapshot(connection):
    return {
        k: [
            r
            for r in v
            if str(r.get("canonical_id", "")).startswith("medicaid.v1.")
            or str(r.get("lob_target_id", "")).startswith("medicaid.v1.")
            or r.get("output_schema_id") == "MEDICAID_PROVIDER_DEMOGRAPHICS_V1"
        ]
        for k, v in snapshot(connection, include_instances=True).items()
    }


def test_migration_preserves_v1_and_history_and_replays_without_changes():
    assert load_settings()["database"] == "agent_parser_cr001_test"
    with open_connection(load_settings()) as c:
        protected = [
            "source_files",
            "source_headers",
            "mapping_decisions",
            "approved_mapping_memory",
            "tier3_mapping_registry",
            "sheet_mapping_runs",
        ]
        before = {
            t: sorted(map(repr, c.execute("SELECT * FROM agent_mapper.[" + t + "]")))
            for t in protected
        }
        v1 = v1_snapshot(c)
        apply_scripts(c, BACKEND / "migrations", "migration")
        assert v1_snapshot(c) == v1
        assert all(
            before[t] == sorted(map(repr, c.execute("SELECT * FROM agent_mapper.[" + t + "]")))
            for t in protected
        )
        assert apply_scripts(c, BACKEND / "migrations", "migration") == []
        tax = get_record(c, "medicaid.v2.TaxID", "lob")
        assert tax["lob_target_name"] == "TIN"
        provider = get_record(c, "medicaid.v2.provider_entity_type")
        assert provider["canonical_name"] == "PROVIDER_TYPE"
        assert "Provider Entity Type" in provider["aliases"]
        defaults = defaults_for_catalogue(c)
        details = schema_details(c, SCHEMA_ID)
        assert len(details["columns"]) == 43
        ordinals = [r["ordinal_position"] for r in details["columns"]]
        assert len(set(ordinals)) == len(ordinals)
        for field in amendment_fields():
            key = "medicaid.v2." + field["canonical_name"].lower()
            assert defaults[key]["default_lob_target_id"] == "medicaid.v2." + field["target"]
            assert defaults[key]["lob_default_warning"] is None
            assert get_record(c, key)["field_type"] == "scalar"
            rule = c.execute(
                "SELECT rules_json FROM agent_mapper.canonical_transformation_rules "
                "WHERE canonical_id=?",
                key,
            ).fetchone()
            assert json.loads(rule[0])["data_type"] == field["data_type"]


def test_v2_mapping_approval_exports_and_memory_use_new_names(monkeypatch):
    assert load_settings()["database"] == "agent_parser_cr001_test"
    monkeypatch.setenv("LOCAL_ONLY", "true")
    from tests.cr001_browser import create_browser_app

    fields = amendment_fields()
    # Keep this manual-approval fixture independent of exact Tier 0 memory from earlier runs.
    token = uuid4().hex[:9]
    headers = [f"Tax ID {token}", "Provider Type"] + [f["aliases"][0] for f in fields]
    keys = ["medicaid.v2.provider_tax_id", "medicaid.v2.provider_entity_type"] + [
        "medicaid.v2." + f["canonical_name"].lower() for f in fields
    ]
    expected = ["TIN", "ProviderType"] + [f["target"] for f in fields]
    line = [
        "001234567",
        "Individual",
        "true",
        "0-18",
        "Billing",
        "PO Box 100",
        "Suite 2",
        "Dallas",
        "TX",
        "07801-1234",
        "001",
    ]
    content = (",".join(headers) + "\n" + ",".join(line) + "\n").encode()
    with TestClient(create_browser_app()) as api:
        name = f"MEDICAID_TX_R{token}_V2Amendments_20261027T180000.csv"
        uploaded = api.post(
            "/api/files", files={"file": (name, content)}, data={"output_schema_id": SCHEMA_ID}
        )
        assert uploaded.status_code == 201, uploaded.text
        file = uploaded.json()
        root = f"/api/files/{file['source_file_id']}/sheets/{file['sheets'][0]['source_sheet_id']}"
        extract(api, root)
        confirm(api, root)
        run = start(api, root)
        assert run["status"] == "draft"
        edits = [
            {
                "source_header_id": r["source_header_id"],
                "standardized_col_id": key,
                "no_mapping": False,
                "conflict_resolution": "Reviewed isolated V2 test",
            }
            for r, key in zip(run["rows"], keys, strict=True)
        ]
        saved = api.put(
            f"/api/sheet-runs/{run['run_id']}",
            json={"edit_version": run["edit_version"], "edits": edits},
        )
        assert saved.status_code == 200, saved.text
        assert [r["lob_target_id"] for r in saved.json()["rows"]] == [
            "medicaid.v2.TaxID",
            "medicaid.v2.ProviderType",
        ] + ["medicaid.v2." + f["target"] for f in fields]
        result = approve(api, saved.json())
        assert result.status_code == 200, result.text
        exported = api.get(f"/api/sheet-runs/{run['run_id']}/export?format=json").json()
        assert [d["lob_target_name"] for d in exported["decisions"]] == expected
        assert exported["decisions"][1]["standardized_col_name"] == "PROVIDER_TYPE"
        book = load_workbook(
            io.BytesIO(api.get(f"/api/sheet-runs/{run['run_id']}/export?format=xlsx").content)
        )
        assert [r[4] for r in list(book.active.values)[1:]] == expected
        book.close()
        with open_connection(load_settings()) as c:
            count = c.execute(
                "SELECT COUNT(*) FROM agent_mapper.approved_mapping_memory m "
                "JOIN agent_mapper.source_headers h ON h.source_header_id=m.source_header_id "
                "WHERE h.source_sheet_id=? AND m.active=1",
                run["source_sheet_id"],
            ).fetchone()[0]
            assert count == len(keys)
            assert (
                c.execute(
                    "SELECT COUNT(*) FROM agent_mapper.source_headers "
                    "WHERE source_sheet_id=? AND sample_values_json LIKE '%07801-1234%'",
                    run["source_sheet_id"],
                ).fetchone()[0]
                == 1
            )

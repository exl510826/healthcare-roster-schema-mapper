import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pyodbc
import pytest
from fastapi.testclient import TestClient

from app.api.catalogue import editable
from app.config import load_settings
from app.db import catalogue as db
from app.db.connection import open_connection
from app.main import create_app
from app.services.catalogue import serialize_snapshot

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


def new_column(identifier, **changes):
    return {
        "canonical_id": identifier,
        "canonical_name": "PHASE4_TEST",
        "domain": "Test",
        "data_type": "string",
        **changes,
    }


def check(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def version(client):
    return check(client.get("/api/catalogue/version"))


@pytest.fixture
def api():
    with TestClient(create_app()) as client:
        previous_columns = {
            item["canonical_id"] for item in check(client.get("/api/canonical-columns?active=all"))
        }
        previous_lobs = {
            item["lob_target_id"] for item in check(client.get("/api/lob-targets?active=all"))
        }
        try:
            yield client
        finally:
            for item in check(client.get("/api/canonical-columns?active=all")):
                if item["canonical_id"] not in previous_columns and item["active"]:
                    check(
                        client.post(
                            "/api/canonical-columns/" + item["canonical_id"] + "/deactivate"
                        )
                    )
            for item in check(client.get("/api/lob-targets?active=all")):
                if item["lob_target_id"] not in previous_lobs and item["active"]:
                    check(client.post("/api/lob-targets/" + item["lob_target_id"] + "/deactivate"))


def test_baseline_constraints_immutability_and_preserved_decisions(api):
    history = check(api.get("/api/catalogue/versions"))
    baseline = next(item for item in history if item["version_number"] == 1)
    detail = check(api.get("/api/catalogue/versions/" + baseline["catalogue_version_id"]))
    assert serialize_snapshot(json.loads(detail["snapshot_json"]))[1] == detail["snapshot_hash"]
    # A fresh all-migrations install can have an empty immutable version 1.
    # Seed availability belongs to the current catalogue, not that old snapshot.
    assert any(
        item["canonical_id"] == "synthetic.member_id"
        for item in check(api.get("/api/canonical-columns?active=all"))
    )
    with open_connection(load_settings()) as connection:
        assert (
            connection.execute(
                "SELECT COUNT(*) FROM agent_mapper.mapping_decisions WHERE "
                "catalogue_version_id IS NULL"
            ).fetchone()[0]
            == 0
        )
        for sql, args in [
            (
                "UPDATE agent_mapper.catalogue_versions SET change_summary=? WHERE "
                "catalogue_version_id=?",
                ("FORGED", baseline["catalogue_version_id"]),
            ),
            (
                "DELETE FROM agent_mapper.catalogue_versions WHERE catalogue_version_id=?",
                (baseline["catalogue_version_id"],),
            ),
            (
                "INSERT INTO "
                "agent_mapper.canonical_lob_applicability(canonical_id,lob_target_id) VALUES (?,?)",
                ("missing", "synthetic.demographics"),
            ),
            (
                "INSERT INTO agent_mapper.canonical_lob_applicability "
                "(canonical_id,lob_target_id) VALUES (?,?)",
                ("synthetic.member_id", "missing"),
            ),
            (
                "INSERT INTO agent_mapper.canonical_aliases "
                "(alias_id,canonical_id,alias_text,normalized_alias,alias_type) VALUES (?,?,?,?,?)",
                (str(uuid4()), "missing", "Test", "test", "alias"),
            ),
        ]:
            with pytest.raises(pyodbc.Error):
                connection.execute(sql, *args)
            connection.rollback()


def test_canonical_alias_applicability_lob_lifecycle_and_versions(api):
    identifier = "test.p4." + uuid4().hex
    target = "test.p4.lob." + uuid4().hex
    start = version(api)["version_number"]
    lob = {
        "lob_target_id": target,
        "lob_target_name": "Test LOB",
        "lob": "Test",
        "entity": "Synthetic",
        "state": "Test",
        "active": True,
    }
    result = check(api.post("/api/lob-targets", json=lob), 201)
    assert result["version"]["version_number"] == start + 1
    body = new_column(
        identifier,
        aliases=["test_birth_date"],
        abbreviations=["TDOB"],
        negative_keywords=["termination"],
        example_values=["2000-01-01"],
        valid_lob_target_ids=[target],
    )
    result = check(api.post("/api/canonical-columns", json=body), 201)
    assert result["version"]["version_number"] == start + 2
    assert identifier in [
        item["canonical_id"]
        for item in check(
            api.get("/api/canonical-columns", params={"active": "all", "q": "test birth date"})
        )
    ]
    assert any(
        item["canonical_id"] == identifier
        for item in check(
            api.get(
                "/api/canonical-columns",
                params={
                    "active": "all",
                    "q": "TDOB",
                    "domain": "Test",
                    "data_type": "string",
                    "lob": target,
                },
            )
        )
    )
    with open_connection(load_settings()) as connection:
        record = db.get_record(connection, identifier)
        payload = editable(record)
        for sql, args in [
            (
                "INSERT INTO "
                "agent_mapper.canonical_aliases "
                "(alias_id,canonical_id,alias_text,normalized_alias,alias_type) VALUES (?,?,?,?,?)",
                (str(uuid4()), identifier, "duplicate", "test birth date", "alias"),
            ),
            (
                "INSERT INTO "
                "agent_mapper.canonical_lob_applicability(canonical_id,lob_target_id) VALUES (?,?)",
                (identifier, target),
            ),
        ]:
            with pytest.raises(pyodbc.Error):
                connection.execute(sql, *args)
            connection.rollback()
    same = check(api.put("/api/canonical-columns/" + identifier, json=payload))
    assert same["version"]["version_number"] == start + 2
    payload["business_definition"] = "Synthetic definition"
    assert (
        check(api.put("/api/canonical-columns/" + identifier, json=payload))["version"][
            "version_number"
        ]
        == start + 3
    )
    alias = next(item for item in payload["alias_records"] if item["alias_type"] == "alias")
    alias["active"] = False
    assert (
        check(api.put("/api/canonical-columns/" + identifier, json=payload))["version"][
            "version_number"
        ]
        == start + 4
    )
    assert not any(
        item["canonical_id"] == identifier
        for item in check(
            api.get("/api/canonical-columns", params={"active": "all", "q": "test birth date"})
        )
    )
    alias["active"] = True
    alias["alias_text"] = "test_birth_date_edited"
    assert (
        check(api.put("/api/canonical-columns/" + identifier, json=payload))["version"][
            "version_number"
        ]
        == start + 5
    )
    payload["valid_lob_target_ids"] = []
    assert (
        check(api.put("/api/canonical-columns/" + identifier, json=payload))["version"][
            "version_number"
        ]
        == start + 6
    )
    assert check(api.get("/api/canonical-columns/" + identifier))["valid_lob_target_ids"] == []
    assert (
        api.put(
            "/api/canonical-columns/" + identifier, json={**payload, "canonical_id": "changed"}
        ).status_code
        == 422
    )
    assert api.post("/api/canonical-columns", json=body).status_code == 409
    check(api.post("/api/canonical-columns/" + identifier + "/deactivate"))
    assert not check(api.get("/api/canonical-columns", params={"q": identifier}))
    assert not check(api.get("/api/canonical-columns/" + identifier))["active"]
    check(api.post("/api/canonical-columns/" + identifier + "/activate"))
    lob["lob_target_name"] = "Changed test target"
    check(api.put("/api/lob-targets/" + target, json=lob))
    assert (
        api.put("/api/lob-targets/" + target, json={**lob, "lob_target_id": "changed"}).status_code
        == 422
    )
    for action in ["deactivate", "activate", "deactivate"]:
        check(api.post("/api/lob-targets/" + target + "/" + action))
    check(api.post("/api/canonical-columns/" + identifier + "/deactivate"))


def test_imports_all_or_nothing_upsert_exports_and_failed_snapshot(api, monkeypatch):
    a, b = "test.p4." + uuid4().hex, "test.p4." + uuid4().hex
    start = version(api)["version_number"]

    def upload(records, format="json"):
        content = json.dumps(records) if format == "json" else records
        return api.post(
            "/api/catalogue/import?format=" + format,
            files={"file": ("catalogue." + format, content.encode())},
        )

    bad = upload([new_column(a), new_column(b, valid_lob_target_ids=["missing"])])
    assert bad.status_code == 422 and bad.json()["detail"][0]["row"] == 2
    assert api.get("/api/canonical-columns/" + a).status_code == 404
    assert version(api)["version_number"] == start
    result = check(upload([new_column(a, aliases=["P4 test alias"]), new_column(b)]))
    assert result["version"]["version_number"] == start + 1
    assert (
        check(upload([new_column(a, aliases=["P4 test alias"]), new_column(b)]))["version"][
            "version_number"
        ]
        == start + 1
    )
    csv = (
        "canonical_id,canonical_name,domain,data_type,aliases,active\n"
        + a
        + ",UPDATED,Test,string,Alpha|Beta,false\n"
    )
    assert check(upload(csv, "csv"))["version"]["version_number"] == start + 2
    assert check(api.get("/api/canonical-columns/" + b))["active"]
    assert upload([new_column(a), new_column(a)]).status_code == 422
    assert upload([new_column(a), new_column(b, data_type="bad")]).status_code == 422
    exported = check(api.get("/api/catalogue/export?format=json"))
    assert exported["version_number"] == start + 2 and exported["snapshot_hash"]
    row = next(item for item in exported["canonical_columns"] if item["canonical_id"] == a)
    assert row["aliases"] == ["Alpha", "Beta"] and not row["active"]
    assert "alias_records" in row and "valid_lob_target_ids" in row
    assert check(upload(exported))["version"]["version_number"] == start + 2
    assert api.get("/api/catalogue/export?format=csv").status_code == 200
    for format in ("json", "csv"):
        assert api.get("/api/catalogue/export?format=" + format + "&kind=lob").status_code == 200
    original = db.create_version

    def fail(*args):
        raise pyodbc.Error("42000", "Synthetic version failure")

    monkeypatch.setattr(db, "create_version", fail)
    assert upload([new_column(a, canonical_name="SHOULD_ROLL_BACK")]).status_code == 503
    assert check(api.get("/api/canonical-columns/" + a))["canonical_name"] == "UPDATED"
    assert version(api)["version_number"] == start + 2
    monkeypatch.setattr(db, "create_version", original)
    check(api.post("/api/canonical-columns/" + b + "/deactivate"))


def test_import_links_new_output_target_and_rolls_back_on_failure(api):
    schemas = check(api.get("/api/output-schemas"))
    if not schemas:
        pytest.skip("Requires a configured output format.")
    schema = max(schemas, key=lambda item: item["version"])
    suffix = uuid4().hex
    identifier = "test.catalogue." + suffix
    target = identifier + ".target"
    start = version(api)["version_number"]

    def upload(default):
        payload = {
            "canonical_columns": [new_column(identifier, default_lob_target_id=default)],
            "lob_targets": [
                {
                    "lob_target_id": target,
                    "lob_target_name": f"ExampleDirectoryCode_{suffix}",
                    "lob": schema["source_lob"],
                }
            ],
        }
        return api.post(
            "/api/catalogue/import",
            params={"format": "json", "output_schema_id": schema["output_schema_id"]},
            files={"file": ("catalogue.json", json.dumps(payload).encode())},
        )

    assert upload("missing.target").status_code == 422
    assert api.get("/api/lob-targets/" + target).status_code == 404
    assert api.get("/api/canonical-columns/" + identifier).status_code == 404
    assert version(api)["version_number"] == start

    imported = check(upload(target))
    assert imported["version"]["version_number"] == start + 1
    assert imported["records"][0]["valid_lob_target_ids"] == [target]
    assert imported["records"][0]["default_lob_target_id"] == target
    assert imported["lob_targets"][0]["output_schema_id"] == schema["output_schema_id"]
    assert check(upload(target))["version"]["version_number"] == start + 1


def test_create_standard_column_with_new_target_is_atomic(api):
    schemas = check(api.get("/api/output-schemas"))
    if not schemas:
        pytest.skip("Requires a configured output format.")
    schema = max(schemas, key=lambda item: item["version"])
    suffix = uuid4().hex
    identifier = f"test.paired.{suffix}"
    target = f"{identifier}.target"
    start = version(api)["version_number"]
    lob = {
        "lob_target_id": target,
        "lob_target_name": f"TestOutput_{suffix}",
        "lob": schema["source_lob"],
    }

    def create(canonical_id, target_input):
        return api.post(
            "/api/canonical-columns",
            params={"output_schema_id": schema["output_schema_id"]},
            json=new_column(canonical_id, lob_target=target_input),
        )

    result = check(create(identifier, lob), 201)
    assert result["version"]["version_number"] == start + 1
    assert result["records"][0]["default_lob_target_id"] == target
    assert result["records"][0]["valid_lob_target_ids"] == [target]
    assert result["lob_targets"][0]["output_schema_id"] == schema["output_schema_id"]

    replacement = {**lob, "lob_target_id": f"{identifier}.other"}
    assert create(f"{identifier}.other", replacement).status_code == 409
    assert (
        create(f"{identifier}.other", {**lob, "lob_target_name": "ShouldNotOverwrite"}).status_code
        == 409
    )
    assert (
        create(identifier, {**replacement, "lob_target_name": f"OtherOutput_{suffix}"}).status_code
        == 409
    )
    assert api.get(f"/api/lob-targets/{identifier}.other").status_code == 404
    assert check(api.get(f"/api/lob-targets/{target}"))["lob_target_name"] == lob["lob_target_name"]
    assert version(api)["version_number"] == start + 1


def test_import_medicare_enrollment_catalogue_into_medicare_scope(api):
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "medicare-enrollment-catalogue.json").read_bytes()
    )
    suffix = uuid4().hex[:12]
    for canonical in payload["canonical_columns"]:
        canonical["canonical_id"] += "." + suffix
        canonical["default_lob_target_id"] += "." + suffix
        canonical["valid_lob_target_ids"] = [canonical["default_lob_target_id"]]
    for target in payload["lob_targets"]:
        target["lob_target_id"] += "." + suffix

    schema_id = "MEDICARE_ENROLLMENT_TEST_" + suffix
    with open_connection(load_settings()) as connection:
        db.lock_catalogue(connection)
        active_ids = [
            row[0]
            for row in connection.execute(
                "SELECT output_schema_id FROM agent_mapper.output_schemas WHERE active=1"
            ).fetchall()
        ]
        connection.execute("UPDATE agent_mapper.output_schemas SET active=0 WHERE active=1")
        connection.execute(
            "INSERT INTO agent_mapper.output_schemas "
            "(output_schema_id,source_lob,schema_name,version,active) VALUES (?,?,?,1,1)",
            schema_id,
            "MEDICARE",
            "Medicare Enrollment test " + suffix,
        )
        connection.commit()

    try:
        start = version(api)["version_number"]

        def upload():
            return api.post(
                "/api/catalogue/import",
                params={"format": "json", "output_schema_id": schema_id},
                files={
                    "file": ("medicare-enrollment-catalogue.json", json.dumps(payload).encode())
                },
            )

        result = check(upload())
        assert result["version"]["version_number"] == start + 1
        assert check(upload())["version"]["version_number"] == start + 1

        columns = check(api.get("/api/canonical-columns", params={"output_schema_id": schema_id}))
        targets = check(api.get("/api/lob-targets", params={"output_schema_id": schema_id}))
        target_names = {target["lob_target_id"]: target["lob_target_name"] for target in targets}
        assert len(columns) == len(targets) == 2
        assert {
            column["canonical_name"]: target_names[column["default_lob_target_id"]]
            for column in columns
        } == {
            "MEDICARE_PTAN": "PTAN",
            "MEDICARE_PECOS_PAC_ID": "PECOS_ASCT_CNTL_ID",
        }
        assert all(column["domain"] == "Medicare Enrollment" for column in columns)
        assert all(target["lob"] == "MEDICARE" for target in targets)
    finally:
        with open_connection(load_settings()) as connection:
            db.lock_catalogue(connection)
            connection.execute(
                "UPDATE agent_mapper.output_schemas SET active=0 WHERE output_schema_id=?",
                schema_id,
            )
            for active_id in active_ids:
                connection.execute(
                    "UPDATE agent_mapper.output_schemas SET active=1 WHERE output_schema_id=?",
                    active_id,
                )
            connection.commit()


def test_mapping_version_history_names_and_inactive_references(api):
    identifier = "test.p4." + uuid4().hex
    target = "test.p4." + uuid4().hex
    check(
        api.post(
            "/api/lob-targets",
            json={"lob_target_id": target, "lob_target_name": "HISTORICAL LOB", "lob": "Test"},
        ),
        201,
    )
    check(
        api.post(
            "/api/canonical-columns", json=new_column(identifier, canonical_name="HISTORICAL NAME")
        ),
        201,
    )
    old_version = version(api)
    upload = check(
        api.post(
            "/api/files",
            files={"file": ("phase4_synthetic.csv", b"Name,Other\nSynthetic,Example\n")},
        ),
        201,
    )
    sheet = upload["sheets"][0]
    scope = "/api/files/" + upload["source_file_id"] + "/sheets/" + sheet["source_sheet_id"]
    headers = check(api.post(scope + "/extract", json={"header_row": 0}))["headers"]

    def save(status="draft"):
        prior = check(api.get(scope + "/mapping"))["decisions"]
        revision = prior[0]["revision_number"] if prior else 0
        return check(
            api.put(
                scope + "/mapping",
                json={
                    "decisions": [
                        {
                            "source_header_id": headers[0]["source_header_id"],
                            "standardized_col_id": identifier,
                            "lob_target_id": target,
                            "lob_target_override": True,
                            "status": status,
                            "revision_number": revision,
                        }
                    ]
                },
            )
        )["decisions"][0]

    saved = save()
    assert saved["catalogue_version_id"] == old_version["catalogue_version_id"]
    check(
        api.put(
            "/api/canonical-columns/" + identifier,
            json=new_column(identifier, canonical_name="NEW NAME"),
        )
    )
    check(
        api.put(
            "/api/lob-targets/" + target,
            json={"lob_target_id": target, "lob_target_name": "NEW LOB", "lob": "Test"},
        )
    )
    check(api.post("/api/canonical-columns/" + identifier + "/deactivate"))
    check(api.post("/api/lob-targets/" + target + "/deactivate"))
    workspace = check(api.get(scope + "/mapping"))
    assert not any(item["canonical_id"] == identifier for item in workspace["canonical_columns"])
    assert not any(item["lob_target_id"] == target for item in workspace["lob_targets"])
    previous = workspace["decisions"][0]
    assert previous["catalogue_version_id"] == old_version["catalogue_version_id"]
    assert (
        previous["standardized_col_name"] == "HISTORICAL NAME"
        and previous["lob_target_name"] == "HISTORICAL LOB"
    )
    assert (
        check(api.get(scope + "/mapping/export?format=json"))[0]["standardized_col_name"]
        == "HISTORICAL NAME"
    )
    assert save()["catalogue_version_id"] == old_version["catalogue_version_id"]  # unchanged save
    with pytest.raises(AssertionError, match="Approval blocked"):
        save("approved")
    assert (
        check(api.get(scope + "/mapping"))["decisions"][0]["catalogue_version_id"]
        == old_version["catalogue_version_id"]
    )
    assert (
        api.put(
            scope + "/mapping",
            json={
                "decisions": [
                    {
                        "source_header_id": headers[1]["source_header_id"],
                        "standardized_col_id": identifier,
                        "lob_target_id": target,
                        "status": "draft",
                    }
                ]
            },
        ).status_code
        == 422
    )


def test_concurrent_changes_have_separate_complete_versions(api):
    identifiers = ["test.p4." + uuid4().hex for _ in range(2)]
    start = version(api)["version_number"]

    def create(identifier):
        with TestClient(create_app()) as client:
            return check(client.post("/api/canonical-columns", json=new_column(identifier)), 201)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, identifiers))
    assert sorted(result["version"]["version_number"] for result in results) == [
        start + 1,
        start + 2,
    ]
    for identifier in identifiers:
        check(api.post("/api/canonical-columns/" + identifier + "/deactivate"))

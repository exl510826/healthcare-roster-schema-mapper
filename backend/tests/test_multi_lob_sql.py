import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.ingestion_config import load_ingestion_settings
from app.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_SQL_INTEGRATION") != "1", reason="Opt-in SQL tests"),
]


def result(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def test_each_lob_uses_only_its_selected_publication(tmp_path, monkeypatch):
    assert load_settings()["database"] == "agent_parser_cr001_test"
    monkeypatch.setenv("LOCAL_ONLY", "true")
    suffix = uuid4().hex[:8]
    medicare = f"MEDICARE-{suffix.upper()}"
    dental = f"DENTAL-{suffix.upper()}"

    def embed(texts, config):
        return [[1.0] + [0.0] * (config["dimension"] - 1) for _ in texts]

    def qwen(_messages, candidates, _settings):
        assert len(candidates) == 1
        return {
            "decision": "map",
            "canonical_id": candidates[0]["canonical_id"],
            "confidence": 0.95,
            "reasoning_summary": "Test selection from the scoped catalogue.",
        }

    settings = {**load_ingestion_settings(), "storage_dir": tmp_path}
    with TestClient(
        create_app(ingestion_settings=settings, semantic_embed=embed, qwen_invoke=qwen)
    ) as client:

        def formats():
            return {item["output_schema_id"] for item in result(client.get("/api/output-schemas"))}

        def create(lob):
            return result(
                client.post(
                    "/api/output-schemas",
                    json={
                        "source_lob": lob.lower(),
                        "schema_name": f"{lob} Provider Roster",
                    },
                ),
                201,
            )["output_schema_id"]

        def add_field(schema, lob, name, target):
            canonical = f"{schema.lower()}.provider_code"
            target_id = f"{canonical}.target"
            result(
                client.post(
                    "/api/canonical-columns",
                    params={"output_schema_id": schema},
                    json={
                        "canonical_id": canonical,
                        "canonical_name": name,
                        "domain": "Identifiers",
                        "data_type": "string",
                        "aliases": ["Enrollment Code"],
                        "lob_target": {
                            "lob_target_id": target_id,
                            "lob_target_name": target,
                            "lob": lob,
                        },
                    },
                ),
                201,
            )
            return canonical, target_id

        def upload(schema, lob):
            return client.post(
                "/api/files",
                data={"output_schema_id": schema},
                files={
                    "file": (
                        f"{lob}_TX_R001_Example_20261206T120000.csv",
                        b"Enrollment Code\n000123\n",
                    ),
                },
            )

        original_formats = formats()
        assert any(value.startswith("MEDICAID_") for value in original_formats)
        med_schema = create(medicare)
        dental_schema = create(dental)
        assert formats() == original_formats
        assert upload(med_schema, medicare).status_code == 422
        assert (
            client.post(
                "/api/output-schemas", json={"source_lob": medicare, "schema_name": "Duplicate"}
            ).status_code
            == 409
        )
        med_field, med_target = add_field(med_schema, medicare, "MEDICARE_PTAN", "PTAN")
        dental_field, dental_target = add_field(
            dental_schema, dental, "DENTAL_PROVIDER_CODE", "DentalCode"
        )
        assert formats() == original_formats | {med_schema, dental_schema}
        assert upload(med_schema, dental).status_code == 422
        assert result(client.post("/api/semantic/rebuild"))["status"] == "ready"

        uploaded_paths = {}
        for schema, lob, field, target in [
            (med_schema, medicare, med_field, med_target),
            (dental_schema, dental, dental_field, dental_target),
        ]:
            uploaded = result(upload(schema, lob), 201)
            assert (uploaded["output_schema_id"], uploaded["source_lob"]) == (schema, lob)
            sheet = uploaded["sheets"][0]["source_sheet_id"]
            base = f"/api/files/{uploaded['source_file_id']}/sheets/{sheet}"
            uploaded_paths[schema] = base
            result(client.post(f"{base}/extract", json={"header_row": 0, "expected_revision": 0}))
            card = result(client.get(f"{base}/workflow"))
            result(
                client.post(
                    f"{base}/workflow/confirm",
                    json={
                        "expected_revision": card["revision"],
                        "state_version": card["state_version"],
                        "header_row": 0,
                    },
                )
            )
            workspace = result(client.get(f"{base}/mapping"))
            assert [row["canonical_id"] for row in workspace["canonical_columns"]] == [field]
            assert [row["lob_target_id"] for row in workspace["lob_targets"]] == [target]
            retrieval = result(client.post(f"{base}/semantic/retrieve"))["rows"][0]
            assert [candidate["canonical_id"] for candidate in retrieval["candidates"]] == [field]
            started = result(
                client.post(f"{base}/workflow/runs", json={"expected_revision": card["revision"]})
            )
            run = result(client.get(f"/api/sheet-runs/{started['run_id']}"))
            assert run["status"] == "draft", run
            assert (run["rows"][0]["standardized_col_id"], run["rows"][0]["lob_target_id"]) == (
                field,
                target,
            )

        next_format = result(
            client.post(
                "/api/output-schemas/import",
                data={"source_lob": medicare},
                files={
                    "file": (
                        "v2.csv",
                        b"standardized_col_name,lob_target,data_type,domain\nMEDICARE_PTAN,PTAN2,string,Identifiers\n",
                    ),
                },
            ),
            201,
        )["output_schema_id"]
        result(client.post(f"/api/output-schemas/{next_format}/activate"))
        assert formats() == original_formats | {next_format, dental_schema}
        historical = result(client.get(f"{uploaded_paths[med_schema]}/mapping"))
        assert [row["canonical_id"] for row in historical["canonical_columns"]] == [med_field]

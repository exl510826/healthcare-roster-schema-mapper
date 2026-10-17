"""Explicit synthetic Phase 9 browser fixture; never loaded by normal startup.

The calibration algorithm is real; its labelled examples are synthetic test data.
No paid JEV requests, model downloads, or model reasoning are performed.
"""

import hashlib
import os
from contextlib import asynccontextmanager
from uuid import uuid4

import numpy as np

from app.config import load_settings
from app.db.connection import open_connection
from app.main import create_app
from app.policy.calibration import fit_calibration
from app.policy.rules import default_config
from app.policy.store import activate_policy, active_policy
from app.semantic.config import load_semantic_settings
from app.semantic.index import rebuild_index


def connect():
    return open_connection(load_settings())


def embed(texts, settings):
    return [
        np.random.default_rng(int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)).normal(
            size=settings["dimension"]
        )
        for text in texts
    ]


def create_browser_app():

    os.environ["LOCAL_ONLY"] = "false"  # Explicit test factory; bounded provider fixtures.
    os.environ["EMBEDDING_MODEL_REVISION"] = "synthetic-phase9-browser-" + uuid4().hex
    with connect() as connection:
        original = active_policy(connection)["config"]
        connection.commit()
    proposal = {
        "tier_used": "jev",
        "provenance_json": {"jev_model": "phase9-fixture-v1", "jev_probability": 0.99},
    }
    training = [
        {"group": "train-" + str(index), "proposal": proposal, "correct": True}
        for index in range(500)
    ]
    validation = [
        {"group": "validation-" + str(index), "proposal": proposal, "correct": True}
        for index in range(500)
    ]
    fitted = fit_calibration(training, validation, 0.01)
    assert fitted["status"] == "validated"
    config = {
        **default_config(),
        "calibration": fitted["calibration"],
        "eligible_confidence_threshold": fitted["threshold"],
        "calibration_status": "validated",
    }

    def activate(name):
        with connect() as connection:
            identifier = activate_policy(connection, config, name)
            connection.commit()
            return identifier

    @asynccontextmanager
    async def lifespan(_app):
        activate("SYNTHETIC browser calibration; never production evidence")
        rebuild_index(connect, load_semantic_settings(), embed)
        try:
            yield
        finally:
            with connect() as connection:
                activate_policy(connection, original, "Restored policy after Phase 9 browser tests")
                connection.commit()

    def jev(payload, candidates, settings):
        chosen = next(
            (item for item in candidates if item["canonical_id"] == "synthetic.member_id"),
            next(item for item in candidates if item["data_type"] == "string"),
        )
        return {
            "status": "ok",
            "decision": "map",
            "canonical_id": chosen["canonical_id"],
            "probability": 0.99,
            "runner_up_probability": 0.005,
            "raw_choice": chosen["canonical_id"],
            "model": "phase9-fixture-v1",
        }

    app = create_app(semantic_embed=embed, jev_invoke=jev)
    app.router.lifespan_context = lifespan

    @app.post("/api/__phase9/policy-switch")
    def switch_policy():
        return {"policy_version_id": activate("SYNTHETIC browser policy B " + uuid4().hex)}

    @app.post("/api/__phase9/restore")
    def restore_policy():
        with connect() as connection:
            identifier = activate_policy(
                connection, original, "Restored policy after browser tests"
            )
            connection.commit()
            return {"policy_version_id": identifier}

    return app

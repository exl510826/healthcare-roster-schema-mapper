import json
from copy import deepcopy
from uuid import uuid4

from app.db.audit import append_event
from app.policy.rules import default_config


def lock_policy(connection, mode="Shared"):
    connection.execute(
        """DECLARE @r int;
        EXEC @r=sys.sp_getapplock @Resource=N'agent_mapper_policy', @LockMode=?,
        @LockOwner='Transaction', @LockTimeout=10000;
        IF @r<0 THROW 51010, 'Mapping policy is busy. Retry.', 1;""",
        mode,
    )


def active_policy(connection):
    row = connection.execute("""SELECT policy_version_id,policy_name,policy_config_json,created_at
        FROM agent_mapper.mapping_policy_versions WHERE active=1""").fetchone()
    if not row:
        raise ValueError("No active mapping policy. Run the Phase 9 migration.")
    return {
        "policy_version_id": str(row[0]).lower(),
        "policy_name": row[1],
        "config": json.loads(row[2]),
        "created_at": row[3],
    }


def validate_config(config):
    required = set(default_config())
    if set(config) != required:
        raise ValueError("Policy configuration keys must match the versioned schema.")
    if set(config["datatype_matrix"]) != set(default_config()["datatype_matrix"]):
        raise ValueError("A complete datatype matrix is required.")
    if not set(config["datatype_matrix"].values()) <= {"pass", "review", "block"}:
        raise ValueError("Invalid datatype severity.")
    if not set(config["overrideable_rules"]) <= {
        "duplicate_canonical",
        "negative_keywords",
        "lob_alternative",
    }:
        raise ValueError("Hard rules cannot be made overrideable.")
    if config["negative_keyword_severity"] not in {"review", "block"} or config[
        "allowed_alternative_severity"
    ] not in {"pass", "review"}:
        raise ValueError("Invalid keyword/alternative policy severity.")
    if (
        not isinstance(config["maximum_false_mapping_rate"], (int, float))
        or not 0 <= config["maximum_false_mapping_rate"] <= 1
    ):
        raise ValueError("Invalid false-mapping target.")
    if config["eligible_confidence_threshold"] is not None:
        calibration = config["calibration"] or {}
        if (
            config["calibration_status"] != "validated"
            or not calibration.get("partitions")
            or not calibration.get("dataset_hash")
        ):
            raise ValueError("An eligibility threshold requires validated calibration evidence.")
        if not 0 <= config["eligible_confidence_threshold"] <= 1:
            raise ValueError("Invalid eligibility threshold.")
    for restrictions in config["context_rules"].values():
        if not set(restrictions) <= {"lob", "state", "entity", "provider_name", "roster_id"}:
            raise ValueError("Unsupported context rule field.")
        if any(
            not isinstance(values, list) or any(not isinstance(value, str) for value in values)
            for values in restrictions.values()
        ):
            raise ValueError("Context rule values must be string lists.")


def activate_policy(connection, config=None, name="Mapping governance v1"):
    config = deepcopy(config if config is not None else default_config())
    validate_config(config)
    lock_policy(connection, "Exclusive")
    identifier, operation = str(uuid4()), str(uuid4())
    connection.execute("UPDATE agent_mapper.mapping_policy_versions SET active=0 WHERE active=1")
    calibration = config["calibration"] or {}
    connection.execute(
        """INSERT INTO agent_mapper.mapping_policy_versions
        (policy_version_id,policy_name,rule_set_version,datatype_matrix_version,
        negative_keyword_policy_version,confidence_calibration_version,confidence_thresholds_json,
        calibration_dataset_hash,policy_config_json) VALUES (?,?,?,?,?,?,?,?,?)""",
        identifier,
        name,
        config["rule_set_version"],
        config["datatype_matrix_version"],
        config["negative_keyword_policy_version"],
        calibration.get("method"),
        json.dumps(
            {
                "eligible": config["eligible_confidence_threshold"],
                "maximum_false_mapping_rate": config["maximum_false_mapping_rate"],
            }
        ),
        calibration.get("dataset_hash"),
        json.dumps(config, sort_keys=True),
    )
    append_event(
        connection,
        operation,
        "mapping_policy",
        identifier,
        "mapping_policy_activated",
        after={"policy_version_id": identifier, "config": config},
    )
    return identifier


def public_policy(policy):
    config = policy["config"]
    return {
        "policy_version_id": policy["policy_version_id"],
        "policy_name": policy["policy_name"],
        **{
            key: config[key]
            for key in (
                "rule_set_version",
                "datatype_matrix_version",
                "negative_keyword_policy_version",
                "eligible_confidence_threshold",
                "maximum_false_mapping_rate",
                "calibration_status",
                "overrideable_rules",
            )
        },
        "confidence_calibration_version": (config["calibration"] or {}).get("method"),
        "calibration_dataset_hash": (config["calibration"] or {}).get("dataset_hash"),
    }

import argparse
import json
import os

from app.config import load_settings
from app.db.connection import open_connection
from app.policy.evaluation import evaluate_policy, reviewed_cases
from app.policy.store import activate_policy, active_policy


def main():
    parser = argparse.ArgumentParser(
        description="Offline mapping governance evaluation; no AI calls."
    )
    parser.add_argument("command", choices=["evaluate-mapping-policy"])
    parser.add_argument(
        "--activate",
        action="store_true",
        help="Activate a NEW policy only if held-out calibration validates the target.",
    )
    args = parser.parse_args()
    with open_connection(load_settings()) as connection:
        policy = active_policy(connection)
        cases, excluded = reviewed_cases(connection)
        report = evaluate_policy(cases, policy["config"])
        report["excluded_final_only_labels"] = excluded
        config = report.pop("candidate_config")
        requested = os.environ.get("POLICY_ELIGIBLE_CONFIDENCE_THRESHOLD")
        if requested is not None:
            try:
                requested = float(requested)
            except ValueError:
                raise SystemExit("Policy threshold must be numeric.") from None
            supported = any(
                item["threshold"] == requested and item["validated"]
                for item in report["threshold_tradeoffs"]
            )
            if not supported:
                raise SystemExit("Requested policy threshold lacks validated trade-off evidence.")
            config["eligible_confidence_threshold"] = requested
            report["selected_threshold"] = requested
        if args.activate:
            if report["calibration_status"] != "validated":
                report["activation"] = "refused_insufficient_validation"
            else:
                report["activated_policy_version_id"] = activate_policy(
                    connection, config, "Validated mapping governance"
                )
                connection.commit()
        print(json.dumps(report, indent=2, allow_nan=False))
        return 1 if args.activate and report.get("activation") else 0


if __name__ == "__main__":
    raise SystemExit(main())

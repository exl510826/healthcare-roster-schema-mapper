import argparse
import json

from app.config import load_settings
from app.db.connection import open_connection
from app.reasoning.config import load_reasoning_settings
from app.reasoning.evaluation import evaluate_phase8
from app.reasoning.readiness import check_readiness
from app.semantic.config import load_semantic_settings


def main():
    parser = argparse.ArgumentParser(
        description="Phase 8 explicit readiness and bounded evaluation."
    )
    parser.add_argument("command", choices=("check-phase8-readiness", "evaluate-phase8-decisions"))
    parser.add_argument(
        "--limit", type=int, default=5, help="Newest reviewed labels; max 25 to bound paid calls."
    )
    parser.add_argument(
        "--probe-models", action="store_true", help="Run local embedding and Qwen probes."
    )
    parser.add_argument(
        "--check-jev", action="store_true", help="One small paid synthetic JEV probe."
    )
    args = parser.parse_args()
    if not 1 <= args.limit <= 25:
        parser.error("--limit must be between 1 and 25")
    db, semantic, settings = load_settings(), load_semantic_settings(), load_reasoning_settings()

    def connect():
        return open_connection(db)

    try:
        result = (
            check_readiness(connect, semantic, settings, args.probe_models, args.check_jev)
            if args.command == "check-phase8-readiness"
            else evaluate_phase8(connect, semantic, settings, args.limit)
        )
    except Exception:
        print(
            json.dumps(
                {
                    "status": "unavailable",
                    "message": "Phase 8 operation failed. "
                    "Check SQL, current semantic index and local model configuration.",
                }
            )
        )
        raise SystemExit(1) from None
    print(json.dumps(result, sort_keys=True))
    if result.get("status") == "not_ready":
        raise SystemExit(1)


if __name__ == "__main__":
    main()

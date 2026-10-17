import argparse
import json

from fastapi.encoders import jsonable_encoder

from app.config import load_settings
from app.db.connection import open_connection
from app.semantic.config import load_semantic_settings
from app.semantic.evaluation import evaluate_retrieval
from app.semantic.index import rebuild_index


def main():
    parser = argparse.ArgumentParser(description="Local semantic index and retrieval evaluation.")
    parser.add_argument(
        "command", choices=["rebuild-semantic-index", "evaluate-semantic-retrieval"]
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Evaluate this many newest approved labels (default: all).",
    )
    args = parser.parse_args()
    if args.limit is not None and not 1 <= args.limit <= 10000:
        parser.error("--limit must be between 1 and 10000")
    settings = load_settings()

    def connection_factory():
        return open_connection(settings)

    result = (
        rebuild_index(connection_factory, load_semantic_settings())
        if args.command == "rebuild-semantic-index"
        else evaluate_retrieval(connection_factory, load_semantic_settings(), limit=args.limit)
    )
    print(json.dumps(jsonable_encoder(result), sort_keys=True))
    if result.get("status") in {"failed", "stale"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

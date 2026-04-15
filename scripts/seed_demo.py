from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from deltaeval.demo import reset_demo_database_if_safe, seed_demo as _seed_demo


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Seed a local DeltaEval SQLite database with product-demo data.")
    parser.add_argument("--db-path", default=".testdata/deltaeval_api.db", help="SQLite database path to seed.")
    parser.add_argument("--reset-demo", action="store_true", help="Remove the database only when it contains demo runs exclusively.")
    args = parser.parse_args(argv)

    db_path = Path(args.db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if args.reset_demo:
        reset_demo_database_if_safe(db_path)

    summary = seed_demo(db_path)
    print(json.dumps(summary, indent=2, sort_keys=True))


def seed_demo(db_path: str | Path) -> dict[str, Any]:
    return _seed_demo(db_path)


def _reset_demo_database_if_safe(db_path: Path) -> None:
    reset_demo_database_if_safe(db_path)


if __name__ == "__main__":
    main()

"""Minimal local worker for processing DeltaEval run jobs."""

from __future__ import annotations

import argparse
import json
import time

from deltaeval.api.settings import load_api_settings
from deltaeval.sdk import DeltaEval


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Process DeltaEval run jobs.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="Process one queued job and exit.")
    mode.add_argument("--loop", action="store_true", help="Continuously process queued jobs.")
    parser.add_argument("--sleep-seconds", type=float, default=2.0, help="Sleep interval when no queued job is available.")
    parser.add_argument("--max-iterations", type=int, default=None, help="Optional loop limit for tests and controlled runs.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_api_settings()
    framework = DeltaEval.create_sqlite(settings.db_path)
    framework.app.llm_judge_settings = settings.llm_judge
    iterations = 0
    while True:
        framework.app.recover_stale_run_jobs(actor="worker")
        result = framework.process_next_run_job()
        print(json.dumps(_serialize_worker_result(result), sort_keys=True))
        iterations += 1
        if args.once:
            return 0
        if args.max_iterations is not None and iterations >= args.max_iterations:
            return 0
        if not result.get("processed"):
            time.sleep(args.sleep_seconds)


def _serialize_worker_result(result: dict) -> dict:
    payload = dict(result)
    for key in ("job", "run", "scorecard"):
        value = payload.get(key)
        if hasattr(value, "to_dict"):
            payload[key] = value.to_dict()
    return payload


if __name__ == "__main__":
    raise SystemExit(main())

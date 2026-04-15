from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any

import httpx

from deltaeval.api.asgi import create_asgi_app
from deltaeval.api.security import ApiKeyPrincipal
from deltaeval.api.settings import ApiSettings
from deltaeval.demo import DEMO_DATASET, DEMO_DATASETS, DEMO_EVALUATORS, reset_demo_database_if_safe


VIEWER_KEY = "local-viewer"
ADMIN_KEY = "local-admin"


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate that the product demo covers every control-room section.")
    parser.add_argument("--db-path", default=".testdata/demo_walkthrough.db", help="SQLite database path to seed and validate.")
    parser.add_argument("--reset-demo", action="store_true", help="Reset the demo database if it contains only demo runs.")
    args = parser.parse_args()
    asyncio.run(validate_demo(Path(args.db_path), reset_demo=args.reset_demo))


async def validate_demo(db_path: Path, *, reset_demo: bool = False) -> None:
    checks: list[tuple[str, str]] = []
    if reset_demo and db_path.exists():
        reset_demo_database_if_safe(db_path)
    app = create_asgi_app(
        ApiSettings(
            db_path=str(db_path),
            auth_enabled=True,
            api_keys={
                VIEWER_KEY: ApiKeyPrincipal(actor="demo-viewer", roles=("viewer",)),
                ADMIN_KEY: ApiKeyPrincipal(actor="demo-admin", roles=("admin",)),
            },
            bootstrap_mutations_enabled=True,
            demo_mutations_enabled=True,
        )
    )
    headers = {"Authorization": f"Bearer {VIEWER_KEY}"}
    admin_headers = {"Authorization": f"Bearer {ADMIN_KEY}"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await _expect_status(client.get("/health"), 200, "health")
        await _expect_status(client.get("/ready"), 200, "ready")
        demo_status = await _json(client.get("/demo/status"))
        _assert(demo_status["demo_mutations_enabled"] is True, "demo status must expose enabled UI demo seeding")
        _assert(demo_status["auth_enabled"] is True, "demo status must expose auth mode")
        await _expect_status(client.get("/v1/runs"), 401, "auth boundary")
        await _expect_status(client.post("/demo/seed", headers=headers, json={}), 403, "viewer cannot seed demo")
        seeded = await _json(client.post("/demo/seed", headers=admin_headers, json={}))
        _assert(seeded["seeded"] is True, "admin demo seed must succeed")
        summary = seeded["summary"]
        checks.append(("auth", "health/ready work, unauthenticated /v1 reads return 401"))
        checks.append(("seed", "admin can seed demo from the API; viewer cannot seed demo"))

        datasets_payload = await _json(client.get("/v1/datasets", headers=headers))
        _assert(datasets_payload["page"]["total"] >= len(DEMO_DATASETS), "demo must expose all example datasets")
        dataset_names = {item["name"] for item in datasets_payload["items"]}
        for dataset_name in DEMO_DATASETS:
            _assert(dataset_name in dataset_names, f"datasets must include {dataset_name}")
        await _expect_minimum(await _json(client.get("/runtime-presets", headers=headers)), 2, "runtime presets")
        await _expect_minimum(await _json(client.get("/evaluators", headers=headers)), len(DEMO_EVALUATORS), "evaluators")
        checks.append(("registry", "five example datasets, runtime presets, and evaluators are visible"))
        await _expect_page_contains(client, "/v1/runs", headers, "runs", "id", summary["candidate_run_id"])
        await _expect_page_contains(client, "/v1/run-jobs", headers, "run jobs", "id", summary["run_job_id"])
        await _expect_page_contains(client, "/v1/comparisons", headers, "comparisons", "id", summary["comparison_id"])
        await _expect_page_contains(client, "/v1/release-control", headers, "release control", "run_id", summary["candidate_run_id"])
        await _expect_page_contains(client, "/v1/release-decisions", headers, "release decisions", "id", summary["release_decision_id"])
        await _expect_minimum((await _json(client.get("/v1/failures", headers=headers)))["items"], 1, "failure clusters")
        checks.append(("control-room", "runs, jobs, comparisons, failures, release control, and decisions are populated"))

        run_id = summary["candidate_run_id"]
        await _expect_status(client.get(f"/v1/runs/{run_id}", headers=headers), 200, "run detail")
        await _expect_status(client.get(f"/v1/runs/{run_id}/scorecard", headers=headers), 200, "scorecard")
        await _expect_trace_tree(client, f"/v1/runs/{run_id}/traces", headers, "trace tree")
        await _expect_page_minimum(client, f"/v1/runs/{run_id}/spans", headers, 1, "spans")
        await _expect_page_minimum(client, f"/v1/runs/{run_id}/retrieval-hits", headers, 1, "retrieval hits")
        await _expect_page_minimum(client, f"/v1/runs/{run_id}/tool-calls", headers, 1, "tool calls")
        await _expect_page_minimum(client, f"/v1/runs/{run_id}/usage", headers, 1, "usage")
        await _expect_page_minimum(client, f"/v1/runs/{run_id}/judge-decisions", headers, 1, "judge decisions")
        await _expect_page_minimum(client, f"/v1/runs/{run_id}/metric-results", headers, 1, "metric results")
        await _expect_page_minimum(client, f"/v1/runs/{run_id}/failures", headers, 1, "run failures")
        await _expect_page_minimum(client, f"/v1/feedback?run_id={run_id}", headers, 1, "feedback")
        await _expect_page_minimum(client, f"/v1/comparisons/{summary['comparison_id']}/deltas", headers, 1, "comparison deltas")
        checks.append(("run-detail", "scorecard, traces, spans, retrieval, tools, usage, judges, metrics, failures, and feedback work"))

        await _expect_status(client.post("/run-jobs/process-next", headers=headers, json={}), 403, "viewer cannot process jobs")
        processed = await _json(client.post("/run-jobs/process-next", headers=admin_headers, json={}))
        _assert(processed["processed"] is True, "admin process-next must process the queued demo job")
        _assert(processed["job"]["status"] == "completed", "processed demo job must complete")
        processed_run_id = processed["run"]["id"]
        await _expect_page_minimum(client, f"/v1/runs/{processed_run_id}/retrieval-hits", headers, 1, "processed job retrieval hits")
        await _expect_page_minimum(client, f"/v1/runs/{processed_run_id}/tool-calls", headers, 1, "processed job tool calls")
        checks.append(("worker", "viewer is blocked from processing jobs; admin process-next completes queued demo job with evidence"))

        metrics = await _json(client.get("/metrics", headers=headers))
        _assert(metrics["runs"] >= 3, "metrics must include seeded and processed runs")
        _assert(metrics["datasets"] >= 1, "metrics must include seeded datasets")
        for key in ("metric_results", "failure_modes", "trace_spans", "retrieval_hits", "tool_calls", "span_usage", "judge_decisions", "comparison_deltas"):
            _assert(metrics["analytics"][key] >= 1, f"metrics analytics.{key} must be populated")
        checks.append(("metrics", "operational counters and analytical table counters are populated"))

    print(f"Demo walkthrough OK: {db_path}")
    for name, detail in checks:
        print(f"  [{name}] {detail}")


async def _expect_page_contains(client: httpx.AsyncClient, path: str, headers: dict[str, str], label: str, key: str, expected: str) -> None:
    payload = await _json(client.get(path, headers=headers))
    items = payload["items"]
    _assert(any(item.get(key) == expected for item in items), f"{label} must include {expected}")


async def _expect_page_minimum(client: httpx.AsyncClient, path: str, headers: dict[str, str], minimum: int, label: str) -> None:
    payload = await _json(client.get(path, headers=headers))
    _assert(payload["page"]["total"] >= minimum, f"{label} must have at least {minimum} rows")


async def _expect_trace_tree(client: httpx.AsyncClient, path: str, headers: dict[str, str], label: str) -> None:
    payload = await _json(client.get(path, headers=headers))
    _assert(len(payload.get("spans", [])) >= 1, f"{label} must include at least one root span")


async def _expect_status(response_coro: Any, expected: int, label: str) -> httpx.Response:
    response = await response_coro
    if response.status_code != expected:
        raise AssertionError(f"{label} returned {response.status_code}, expected {expected}: {response.text}")
    return response


async def _json(response_coro: Any) -> Any:
    response = await response_coro
    if response.status_code >= 400:
        raise AssertionError(f"{response.request.method} {response.request.url.path} returned {response.status_code}: {response.text}")
    return response.json()


async def _expect_minimum(items: list[Any], minimum: int, label: str) -> None:
    _assert(len(items) >= minimum, f"{label} must have at least {minimum} rows")


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


if __name__ == "__main__":
    main()

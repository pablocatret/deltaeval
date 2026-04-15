from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SCRIPTS = ROOT / "scripts"
for path in (SRC, SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from deltaeval import DeltaEval
from deltaeval.api.app import FastAPI, create_app
from deltaeval.demo import DEMO_DATASETS
try:
    import httpx
except Exception:  # pragma: no cover - optional dependency
    httpx = None
import seed_demo


if httpx is None:
    TestClient = None
else:
    class TestClient:
        def __init__(self, app) -> None:
            self.app = app

        def get(self, path: str, **kwargs):
            import asyncio

            return asyncio.run(self.request("GET", path, **kwargs))

        def post(self, path: str, **kwargs):
            import asyncio

            return asyncio.run(self.request("POST", path, **kwargs))

        async def request(self, method: str, path: str, **kwargs):
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.request(method, path, **kwargs)


class SeedDemoTests(unittest.TestCase):
    def _db_path(self) -> Path:
        tmpdir = ROOT / ".testdata"
        tmpdir.mkdir(exist_ok=True)
        path = tmpdir / "seed_demo_test.db"
        if path.exists():
            path.unlink()
        return path

    def test_seed_demo_is_idempotent_and_visible_through_v1(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        db_path = self._db_path()
        first = seed_demo.seed_demo(db_path)
        second = seed_demo.seed_demo(db_path)
        self.assertEqual(first, second)

        framework = DeltaEval.create_sqlite(db_path)
        service = framework.app
        self.assertEqual(set(first["datasets"]), set(DEMO_DATASETS))
        self.assertGreaterEqual(len(service.list_datasets()), len(DEMO_DATASETS))
        self.assertEqual(len(service.list_runs()), 3)
        self.assertTrue(service.list_retrieval_hits(first["candidate_run_id"]))
        self.assertTrue(service.list_tool_calls(first["candidate_run_id"]))
        self.assertTrue(service.list_usage(first["candidate_run_id"]))
        self.assertTrue(service.list_judge_decisions(first["candidate_run_id"]))
        self.assertTrue(service.list_comparison_deltas(first["comparison_id"]))
        self.assertTrue(service.list_release_decisions(run_id=first["candidate_run_id"]))
        self.assertTrue(service.list_feedback(first["candidate_run_id"]))

        client = TestClient(create_app(service, bootstrap_mutations_enabled=True))
        self.assertEqual(client.get("/v1/runs").status_code, 200)
        self.assertGreaterEqual(client.get("/v1/datasets").json()["page"]["total"], len(DEMO_DATASETS))
        self.assertGreaterEqual(client.get(f"/v1/runs/{first['candidate_run_id']}/retrieval-hits").json()["page"]["total"], 1)
        self.assertGreaterEqual(client.get(f"/v1/runs/{first['candidate_run_id']}/tool-calls").json()["page"]["total"], 1)
        self.assertGreaterEqual(client.get(f"/v1/runs/{first['candidate_run_id']}/usage").json()["page"]["total"], 1)
        self.assertGreaterEqual(client.get(f"/v1/runs/{first['candidate_run_id']}/judge-decisions").json()["page"]["total"], 1)
        self.assertGreaterEqual(client.get(f"/v1/feedback?run_id={first['candidate_run_id']}").json()["page"]["total"], 1)
        self.assertGreaterEqual(client.get(f"/v1/comparisons/{first['comparison_id']}/deltas").json()["page"]["total"], 1)
        self.assertGreaterEqual(client.get("/v1/release-control").json()["page"]["total"], 1)

    def test_demo_seed_endpoint_requires_explicit_enablement(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        db_path = self._db_path()
        framework = DeltaEval.create_sqlite(db_path)
        disabled = TestClient(
            create_app(
                framework.app,
                bootstrap_mutations_enabled=True,
                demo_seed_callback=lambda: seed_demo.seed_demo(db_path),
            )
        )
        self.assertEqual(disabled.post("/demo/seed").status_code, 403)

        enabled = TestClient(
            create_app(
                framework.app,
                bootstrap_mutations_enabled=True,
                demo_mutations_enabled=True,
                demo_seed_callback=lambda: seed_demo.seed_demo(db_path),
            )
        )
        response = enabled.post("/demo/seed")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["seeded"])
        self.assertIn("candidate_run_id", payload["summary"])
        self.assertGreaterEqual(enabled.get("/v1/runs").json()["page"]["total"], 3)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval.api.app import FastAPI, create_app
from deltaeval.api.security import ApiAuthConfig, ApiKeyPrincipal
from deltaeval.capabilities.judges import LLMJudgeSettings
from deltaeval.api.settings import ApiSettings
try:
    import httpx
except Exception:  # pragma: no cover - optional dependency
    httpx = None
from deltaeval.services.app import ApplicationService, ValidationIssue
from deltaeval.runtime.engine import ExecutionEngine
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.domain.schemas import DatasetExample, DatasetSpec
from deltaeval.adapters.memory import (
    InMemoryArtifactStore,
    InMemoryAuditSink,
    InMemoryAuthzService,
    InMemoryDatasetStore,
    InMemoryFeedbackStore,
    InMemoryPolicyEngine,
    InMemoryRegistry,
    InMemoryRunStore,
    InMemoryTraceStore,
)
from deltaeval.adapters.sqlite import SQLiteApiKeyStore, StaticRoleAuthzService


if httpx is None:
    TestClient = None
else:
    class TestClient:
        def __init__(self, app) -> None:
            self.app = app

        def get(self, path: str, **kwargs):
            return asyncio.run(self.request("GET", path, **kwargs))

        def post(self, path: str, **kwargs):
            return asyncio.run(self.request("POST", path, **kwargs))

        async def request(self, method: str, path: str, **kwargs):
            transport = httpx.ASGITransport(app=self.app)
            path, kwargs = self._merge_query_params(path, kwargs)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.request(method, path, **kwargs)

        def _merge_query_params(self, path: str, kwargs: dict):
            if "?" not in path:
                return path, kwargs
            split = urlsplit(path)
            merged = dict(parse_qsl(split.query, keep_blank_values=True))
            merged.update(kwargs.get("params") or {})
            kwargs["params"] = merged
            return urlunsplit((split.scheme, split.netloc, split.path, "", split.fragment)), kwargs


def create_test_service(authz_service=None, audit_sink=None) -> ApplicationService:
    return ApplicationService(
        engine=ExecutionEngine(
            run_store=InMemoryRunStore(),
            trace_store=InMemoryTraceStore(),
            dataset_store=InMemoryDatasetStore(),
            artifact_store=InMemoryArtifactStore(),
            feedback_store=InMemoryFeedbackStore(),
            policy_engine=InMemoryPolicyEngine(),
            authz_service=authz_service or InMemoryAuthzService(),
            audit_sink=audit_sink or InMemoryAuditSink(),
        ),
        registry=InMemoryRegistry(),
    )


def api_auth_config() -> ApiAuthConfig:
    return ApiAuthConfig(
        enabled=True,
        api_keys={
            "admin-key": ApiKeyPrincipal(actor="admin-user", roles=("admin",)),
            "runner-key": ApiKeyPrincipal(actor="runner-user", roles=("runner",)),
            "viewer-key": ApiKeyPrincipal(actor="viewer-user", roles=("viewer",)),
        },
    )


class ApiTests(unittest.TestCase):
    def test_paginate_items_validates_and_reports_next_offset(self) -> None:
        service = create_test_service()
        page = service.paginate_items(
            [{"id": "b", "name": "B"}, {"id": "a", "name": "A"}, {"id": "c", "name": "C"}],
            limit=2,
            offset=0,
            sort="id",
        )
        self.assertEqual([item["id"] for item in page["items"]], ["a", "b"])
        self.assertEqual(page["page"]["total"], 3)
        self.assertEqual(page["page"]["next_offset"], 2)

        empty = service.paginate_items([{"id": "a"}], limit=1, offset=3)
        self.assertEqual(empty["items"], [])
        self.assertIsNone(empty["page"]["next_offset"])

        with self.assertRaises(ValidationIssue):
            service.paginate_items([], limit=0)
        with self.assertRaises(ValidationIssue):
            service.paginate_items([], limit=201)
        with self.assertRaises(ValidationIssue):
            service.paginate_items([], offset=-1)

    def test_create_app_without_fastapi_dependency_is_guarded(self) -> None:
        service = create_test_service()
        if FastAPI is None:
            with self.assertRaises(RuntimeError):
                create_app(service)
        else:
            app = create_app(service)
            self.assertEqual(app.title, "DeltaEval API")
            route_paths = {route.path for route in app.routes}
            self.assertIn("/health", route_paths)
            self.assertIn("/ready", route_paths)
            self.assertIn("/metrics", route_paths)
            self.assertIn("/demo/status", route_paths)
            self.assertIn("/demo/seed", route_paths)
            self.assertIn("/datasets", route_paths)
            self.assertIn("/runs", route_paths)
            self.assertIn("/run-jobs", route_paths)
            self.assertIn("/run-jobs/process-next", route_paths)
            self.assertIn("/run-jobs/recover-stale", route_paths)
            self.assertIn("/run-jobs/{job_id}", route_paths)
            self.assertIn("/production-traces", route_paths)
            self.assertIn("/v1/traces/ingest", route_paths)
            self.assertIn("/datasets/materialize", route_paths)
            self.assertIn("/replays", route_paths)
            self.assertIn("/runtime-presets", route_paths)
            self.assertIn("/evaluators", route_paths)
            self.assertIn("/runs/{run_id}/traces", route_paths)
            self.assertIn("/comparisons", route_paths)
            self.assertIn("/failures", route_paths)
            self.assertIn("/feedback", route_paths)
            self.assertIn("/v1/runs", route_paths)
            self.assertIn("/v1/runs/{run_id}", route_paths)
            self.assertIn("/v1/runs/{run_id}/scorecard", route_paths)
            self.assertIn("/v1/runs/{run_id}/traces", route_paths)
            self.assertIn("/v1/runs/{run_id}/spans", route_paths)
            self.assertIn("/v1/runs/{run_id}/retrieval-hits", route_paths)
            self.assertIn("/v1/runs/{run_id}/tool-calls", route_paths)
            self.assertIn("/v1/runs/{run_id}/usage", route_paths)
            self.assertIn("/v1/runs/{run_id}/judge-decisions", route_paths)
            self.assertIn("/v1/runs/{run_id}/artifacts", route_paths)
            self.assertIn("/v1/runs/{run_id}/metric-results", route_paths)
            self.assertIn("/v1/runs/{run_id}/failures", route_paths)
            self.assertIn("/v1/datasets", route_paths)
            self.assertIn("/v1/datasets/{name}", route_paths)
            self.assertIn("/v1/comparisons", route_paths)
            self.assertIn("/v1/comparisons/{comparison_id}", route_paths)
            self.assertIn("/v1/comparisons/{comparison_id}/deltas", route_paths)
            self.assertIn("/v1/failures", route_paths)
            self.assertIn("/v1/release-control", route_paths)
            self.assertIn("/v1/release-decisions", route_paths)
            self.assertIn("/v1/release-decisions/{decision_id}", route_paths)
            self.assertIn("/v1/run-jobs", route_paths)
            self.assertIn("/v1/feedback", route_paths)

    def test_discovery_endpoints_return_registered_runtime_presets_and_evaluators(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        app = create_app(service, bootstrap_mutations_enabled=True)
        client = TestClient(app)

        runtime_response = client.post(
            "/runtime-presets",
            json={
                "name": "local-static",
                "mode": "static",
                "payload": {"answer": "ok"},
                "input_key": "question",
                "answer_key": "answer",
            },
        )
        self.assertEqual(runtime_response.status_code, 200)

        evaluator_response = client.post("/evaluators", json={"name": "exact_match"})
        self.assertEqual(evaluator_response.status_code, 200)

        runtime_list = client.get("/runtime-presets")
        self.assertEqual(runtime_list.status_code, 200)
        self.assertEqual(runtime_list.json()[0]["name"], "local-static")
        self.assertEqual(runtime_list.json()[0]["capability_type"], "runtime_preset")

        evaluator_list = client.get("/evaluators")
        self.assertEqual(evaluator_list.status_code, 200)
        self.assertEqual(evaluator_list.json()[0]["name"], "exact_match")
        self.assertEqual(evaluator_list.json()[0]["capability_type"], "evaluator")

    def test_registration_endpoints_are_blocked_in_operator_mode(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(create_app(service))

        response = client.post("/runtime-presets", json={"name": "blocked-runtime"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"]["code"], "capability_mode_blocked")

    def test_invalid_write_payload_returns_structured_error(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(create_app(service))

        response = client.post(
            "/datasets",
            json={"name": "", "examples": []},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"]["code"], "validation_error")

    def test_ready_endpoint_checks_application_dependencies(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(create_app(service))
        response = client.get("/ready")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ready")

    def test_metrics_endpoint_reports_operational_counts(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        service.register_dataset(
            DatasetSpec(
                name="metrics_api",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        client = TestClient(create_app(service))
        response = client.get("/metrics")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["datasets"], 1)
        self.assertEqual(response.json()["runs"], 0)
        self.assertEqual(response.json()["run_jobs"], {})
        self.assertEqual(response.json()["stale_running_jobs"], 0)
        self.assertEqual(response.json()["running_leases_expiring_soon"], 0)
        self.assertEqual(response.json()["analytics"]["metric_results"], 0)
        self.assertEqual(response.json()["analytics"]["failure_modes"], 0)
        self.assertEqual(response.json()["analytics"]["trace_spans"], 0)

    def test_demo_status_reports_operator_demo_readiness(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(
            create_app(
                service,
                bootstrap_mutations_enabled=True,
                demo_mutations_enabled=True,
                demo_seed_callback=lambda: {"dataset": "demo"},
                cors_origins=("http://localhost:5173",),
                api_auth_config=ApiAuthConfig(enabled=True, api_keys={"admin-key": ApiKeyPrincipal(actor="admin", roles=("admin",))}),
            )
        )
        response = client.get("/demo/status")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["auth_enabled"])
        self.assertEqual(payload["auth_mode"], "api_key")
        self.assertTrue(payload["bootstrap_mutations_enabled"])
        self.assertTrue(payload["demo_mutations_enabled"])
        self.assertTrue(payload["demo_seed_configured"])
        self.assertEqual(payload["cors_origins"], ["http://localhost:5173"])
        self.assertEqual(payload["llm_judge"]["configured"], False)

    def test_llm_judge_status_is_non_sensitive_and_registers_configured_evaluator(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(
            create_app(
                service,
                llm_judge_settings=LLMJudgeSettings(
                    enabled=True,
                    base_url="http://127.0.0.1:11434/v1",
                    api_key="secret-judge-key",
                    model="judge-model",
                    allow_private_network=True,
                    prompt_version="rubric-v1",
                ),
            )
        )

        status = client.get("/llm-judge/status")
        evaluators = client.get("/evaluators")

        self.assertEqual(status.status_code, 200)
        payload = status.json()
        self.assertTrue(payload["enabled"])
        self.assertTrue(payload["configured"])
        self.assertEqual(payload["model"], "judge-model")
        self.assertEqual(payload["base_url_host"], "127.0.0.1")
        self.assertNotIn("secret-judge-key", str(payload))
        self.assertEqual(evaluators.status_code, 200)
        self.assertIn("llm_judge_score", {item["name"] for item in evaluators.json()})
        registry_entry = service.registry.get("evaluator", "llm_judge_score")
        self.assertIsInstance(registry_entry, dict)
        self.assertEqual(registry_entry["factory"], "configured_llm_judge")

    def test_configured_llm_judge_descriptor_resolves_only_with_server_settings(self) -> None:
        service = create_test_service()
        service.registry.register(
            "evaluator",
            "llm_judge_score",
            {"name": "llm_judge_score", "factory": "configured_llm_judge"},
        )

        with self.assertRaises(ValidationIssue):
            service._resolve_evaluators(["llm_judge_score"])

        service.llm_judge_settings = LLMJudgeSettings(
            enabled=True,
            base_url="http://127.0.0.1:11434/v1",
            api_key="secret-judge-key",
            model="judge-model",
            allow_private_network=True,
        )
        resolved = service._resolve_evaluators(["llm_judge_score"])
        self.assertEqual(resolved[0].name, "llm_judge_score")

    def test_invalid_llm_judge_settings_are_not_registered_or_resolved_as_internal_error(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(
            create_app(
                service,
                llm_judge_settings=LLMJudgeSettings(
                    enabled=True,
                    base_url="not-a-url",
                    api_key="secret-judge-key",
                    model="judge-model",
                ),
            )
        )

        status = client.get("/llm-judge/status")
        evaluators = client.get("/evaluators")
        service.registry.register(
            "evaluator",
            "llm_judge_score",
            {"name": "llm_judge_score", "factory": "configured_llm_judge"},
        )

        self.assertEqual(status.status_code, 200)
        self.assertFalse(status.json()["configured"])
        self.assertIn("configuration_error", status.json())
        self.assertNotIn("llm_judge_score", {item["name"] for item in evaluators.json()})
        with self.assertRaises(ValidationIssue) as issue:
            service._resolve_evaluators(["llm_judge_score"])
        self.assertIn("absolute HTTP(S) URL", str(issue.exception))

    def test_asgi_factory_with_sqlite_llm_judge_starts_and_keeps_registry_json_serializable(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        from deltaeval.api.asgi import create_asgi_app
        from deltaeval.adapters.sqlite import SQLiteRegistry

        db_path = ROOT / ".testdata" / "asgi_llm_judge_test.db"
        settings = ApiSettings(
            db_path=str(db_path),
            llm_judge=LLMJudgeSettings(
                enabled=True,
                base_url="http://127.0.0.1:11434/v1",
                api_key="secret-judge-key",
                model="judge-model",
                allow_private_network=True,
            ),
        )

        client = TestClient(create_asgi_app(settings))
        status = client.get("/llm-judge/status")
        evaluators = client.get("/evaluators")
        registry_entry = SQLiteRegistry(db_path).get("evaluator", "llm_judge_score")

        self.assertEqual(status.status_code, 200)
        self.assertNotIn("secret-judge-key", str(status.json()))
        self.assertEqual(evaluators.status_code, 200)
        self.assertIn("llm_judge_score", {item["name"] for item in evaluators.json()})
        self.assertIsInstance(registry_entry, dict)
        self.assertEqual(registry_entry["factory"], "configured_llm_judge")

    def test_manual_llm_judge_bootstrap_uses_configured_descriptor(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(
            create_app(
                service,
                bootstrap_mutations_enabled=True,
                llm_judge_settings=LLMJudgeSettings(
                    enabled=True,
                    base_url="http://127.0.0.1:11434/v1",
                    api_key="secret-judge-key",
                    model="judge-model",
                    allow_private_network=True,
                ),
            )
        )

        response = client.post("/evaluators", json={"name": "llm_judge_score"})
        registry_entry = service.registry.get("evaluator", "llm_judge_score")

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(registry_entry, dict)
        self.assertEqual(registry_entry["factory"], "configured_llm_judge")

    def test_manual_llm_judge_bootstrap_requires_server_settings(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(create_app(service, bootstrap_mutations_enabled=True))

        response = client.post("/evaluators", json={"name": "llm_judge_score"})

        self.assertEqual(response.status_code, 400)
        self.assertIn("LLM judge is not configured", response.json()["detail"]["message"])

    def test_cors_is_disabled_by_default_and_enabled_when_configured(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        disabled = TestClient(create_app(create_test_service()))
        disabled_response = disabled.get("/health", headers={"Origin": "https://app.example.com"})
        self.assertNotIn("access-control-allow-origin", disabled_response.headers)

        enabled = TestClient(create_app(create_test_service(), cors_origins=("https://app.example.com",)))
        enabled_response = enabled.get("/health", headers={"Origin": "https://app.example.com"})
        self.assertEqual(enabled_response.headers.get("access-control-allow-origin"), "https://app.example.com")

    def test_asgi_factory_builds_configured_app(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        from deltaeval.api.asgi import create_asgi_app

        settings = ApiSettings(
            db_path=str(ROOT / ".testdata" / "asgi_test.db"),
            auth_enabled=True,
            api_keys={"viewer-key": ApiKeyPrincipal(actor="viewer", roles=("viewer",))},
            cors_origins=("https://app.example.com",),
        )
        client = TestClient(create_asgi_app(settings))
        unauthorized = client.get("/v1/runs")
        self.assertEqual(unauthorized.status_code, 401)
        authorized = client.get("/v1/runs", headers={"Authorization": "Bearer viewer-key"})
        self.assertEqual(authorized.status_code, 200)

    def test_run_job_endpoints_enqueue_idempotently_and_process(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        service.register_dataset(
            DatasetSpec(
                name="api_jobs",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset(
            "api-runtime",
            {"name": "api-runtime", "mode": "static", "payload": {"answer": "A"}},
        )
        client = TestClient(create_app(service))
        payload = {
            "name": "api-job-run",
            "dataset_name": "api_jobs",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "api-runtime",
            "idempotency_key": "api-job-1",
            "max_attempts": 2,
        }
        first = client.post("/run-jobs", json=payload)
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.json()["idempotent"])
        job_id = first.json()["job"]["id"]

        duplicate = client.post("/run-jobs", json=payload)
        self.assertEqual(duplicate.status_code, 200)
        self.assertTrue(duplicate.json()["idempotent"])
        self.assertEqual(duplicate.json()["job"]["id"], job_id)

        listed = client.get("/run-jobs")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()[0]["status"], "queued")

        processed = client.post("/run-jobs/process-next")
        self.assertEqual(processed.status_code, 200)
        self.assertTrue(processed.json()["processed"])
        self.assertEqual(processed.json()["job"]["status"], "completed")

        running = client.post("/run-jobs", json={**payload, "name": "api-job-running", "idempotency_key": "api-job-running"})
        self.assertEqual(running.status_code, 200)
        running_job_id = running.json()["job"]["id"]
        service.run_job_store.claim_next_queued()
        cancelled = client.post(f"/run-jobs/{running_job_id}/cancel")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["job"]["status"], "running")
        self.assertIsNotNone(cancelled.json()["job"]["cancel_requested_at"])

    def test_run_job_recover_stale_endpoint_is_authz_protected(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service(authz_service=StaticRoleAuthzService(allow_system=False))
        client = TestClient(create_app(service, api_auth_config=api_auth_config()))
        viewer = client.post("/run-jobs/recover-stale", headers={"Authorization": "Bearer viewer-key"})
        self.assertEqual(viewer.status_code, 403)
        runner = client.post("/run-jobs/recover-stale", headers={"Authorization": "Bearer runner-key"})
        self.assertEqual(runner.status_code, 200)
        self.assertEqual(runner.json()["recovered"], 0)

    def test_production_trace_ingest_accepts_agent_state_transitions(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        client = TestClient(create_app(service))
        response = client.post(
            "/production-traces",
            json={
                "source": "agent-gateway",
                "trace": [
                    {
                        "run_id": "prod-agent",
                        "name": "agent-root",
                        "kind": "run",
                        "started_at": "2026-01-01T00:00:00+00:00",
                        "ended_at": "2026-01-01T00:00:01+00:00",
                        "metadata": {"session_id": "session-1", "model": "gpt-eval"},
                        "state_transitions": [
                            {
                                "from_state": "start",
                                "to_state": "search",
                                "action": "tool:search",
                                "reason": "Need grounding evidence.",
                                "success": True,
                            },
                            {
                                "from": "search",
                                "to_state": "answer",
                                "action": "finalize",
                                "success": False,
                            },
                        ],
                    }
                ],
            },
        )
        self.assertEqual(response.status_code, 200)
        spans = service.engine.trace_store.get_spans("prod-agent")
        self.assertEqual(spans[0].started_at.isoformat(), "2026-01-01T00:00:00+00:00")
        self.assertEqual(spans[0].metadata["session_id"], "session-1")
        self.assertEqual(spans[0].metadata["model"], "gpt-eval")
        self.assertEqual(spans[0].state_transitions[0].from_state, "start")
        self.assertEqual(spans[0].state_transitions[0].action, "tool:search")
        self.assertFalse(spans[0].state_transitions[1].success)

    def test_v1_paginated_read_endpoints_and_validation(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        service.register_dataset(
            DatasetSpec(
                name="api_v1",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset(
            "v1-runtime",
            {"name": "v1-runtime", "mode": "static", "payload": {"answer": "A"}},
        )
        client = TestClient(create_app(service))
        run_payload = {
            "name": "api-v1-run",
            "dataset_name": "api_v1",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "v1-runtime",
            "environment": "demo",
            "model_versions": {"candidate": "demo-candidate-v2"},
        }
        run_response = client.post("/runs", json=run_payload)
        self.assertEqual(run_response.status_code, 200)
        run_id = run_response.json()["run"]["id"]
        client.post("/feedback", json={"run_id": run_id, "label": "approved"})
        client.post("/run-jobs", json={**run_payload, "name": "api-v1-job", "idempotency_key": "v1-job"})

        for path in ["/v1/runs", "/v1/datasets", "/v1/run-jobs", f"/v1/feedback?run_id={run_id}", "/v1/failures", "/v1/comparisons"]:
            response = client.get(path, params={"limit": 1, "offset": 0})
            self.assertEqual(response.status_code, 200, path)
            self.assertIn("items", response.json())
            self.assertIn("page", response.json())
            self.assertEqual(response.json()["page"]["limit"], 1)

        self.assertEqual(client.get("/v1/runs", params={"limit": 0}).status_code, 400)
        self.assertEqual(client.get("/v1/runs", params={"limit": 201}).status_code, 400)
        self.assertEqual(client.get("/v1/runs", params={"offset": -1}).status_code, 400)
        model_filtered = client.get("/v1/runs", params={"model_version": "demo-candidate-v2"})
        self.assertEqual(model_filtered.status_code, 200)
        self.assertEqual(model_filtered.json()["page"]["total"], 2)
        self.assertIn(run_id, {item["id"] for item in model_filtered.json()["items"]})
        missing_model = client.get("/v1/runs", params={"model_version": "missing-model"})
        self.assertEqual(missing_model.status_code, 200)
        self.assertEqual(missing_model.json()["page"]["total"], 0)

    def test_v1_detail_surfaces_and_query_contracts(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        service.register_dataset(
            DatasetSpec(
                name="api_v1_detail",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset(
            "detail-runtime",
            {
                "name": "detail-runtime",
                "mode": "static",
                "payload": {
                    "answer": "A",
                    "retrieval_hits": [
                        {"document_id": "doc-api", "chunk_id": "chunk-1", "text": "A", "score": 0.9, "rank": 1, "attributed": True}
                    ],
                    "tool_calls": [
                        {"tool_name": "search", "arguments": {"q": "Q"}, "output": {"answer": "A"}, "latency_ms": 4.0, "success": True}
                    ],
                    "_cost": 0.03,
                    "_tokens": 17,
                },
            },
        )
        client = TestClient(create_app(service))
        base_payload = {
            "dataset_name": "api_v1_detail",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "detail-runtime",
        }
        first = client.post("/runs", json={**base_payload, "name": "api-v1-detail-a"})
        second = client.post("/runs", json={**base_payload, "name": "api-v1-detail-b"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        first_run_id = first.json()["run"]["id"]
        second_run_id = second.json()["run"]["id"]

        comparison = client.post("/comparisons", json={"baseline_run_id": first_run_id, "candidate_run_id": second_run_id})
        self.assertEqual(comparison.status_code, 200)
        comparison_id = comparison.json()["id"]

        run_detail = client.get(f"/v1/runs/{first_run_id}")
        self.assertEqual(run_detail.status_code, 200)
        self.assertEqual(run_detail.json()["run"]["id"], first_run_id)
        self.assertIn("scorecard", run_detail.json()["links"])

        scorecard = client.get(f"/v1/runs/{first_run_id}/scorecard")
        self.assertEqual(scorecard.status_code, 200)
        self.assertEqual(scorecard.json()["run_id"], first_run_id)

        traces = client.get(f"/v1/runs/{first_run_id}/traces")
        self.assertEqual(traces.status_code, 200)
        self.assertEqual(traces.json()["run_id"], first_run_id)

        spans = client.get(f"/v1/runs/{first_run_id}/spans", params={"kind": "run", "limit": 1})
        self.assertEqual(spans.status_code, 200)
        self.assertIn("items", spans.json())
        self.assertEqual(spans.json()["page"]["limit"], 1)

        retrieval_hits = client.get(f"/v1/runs/{first_run_id}/retrieval-hits")
        self.assertEqual(retrieval_hits.status_code, 200)
        self.assertEqual(retrieval_hits.json()["items"][0]["document_id"], "doc-api")

        tool_calls = client.get(f"/v1/runs/{first_run_id}/tool-calls", params={"tool_name": "search", "success": True})
        self.assertEqual(tool_calls.status_code, 200)
        self.assertEqual(tool_calls.json()["items"][0]["tool_name"], "search")

        usage = client.get(f"/v1/runs/{first_run_id}/usage")
        self.assertEqual(usage.status_code, 200)
        self.assertGreaterEqual(sum(item["tokens"] for item in usage.json()["items"]), 17)

        judge_decisions = client.get(f"/v1/runs/{first_run_id}/judge-decisions")
        self.assertEqual(judge_decisions.status_code, 200)
        self.assertIn("items", judge_decisions.json())

        artifacts = client.get(f"/v1/runs/{first_run_id}/artifacts", params={"kind": "scorecard"})
        self.assertEqual(artifacts.status_code, 200)
        self.assertTrue(all(item["kind"] == "scorecard" for item in artifacts.json()["items"]))

        metrics = client.get(f"/v1/runs/{first_run_id}/metric-results", params={"metric": "exact_match", "passed": True})
        self.assertEqual(metrics.status_code, 200)
        self.assertEqual(metrics.json()["items"][0]["metric_name"], "exact_match")

        failures = client.get(f"/v1/runs/{first_run_id}/failures")
        self.assertEqual(failures.status_code, 200)
        self.assertIn("items", failures.json())

        dataset = client.get("/v1/datasets/api_v1_detail")
        self.assertEqual(dataset.status_code, 200)
        self.assertEqual(dataset.json()["dataset"]["name"], "api_v1_detail")

        comparison_detail = client.get(f"/v1/comparisons/{comparison_id}")
        self.assertEqual(comparison_detail.status_code, 200)
        self.assertEqual(comparison_detail.json()["id"], comparison_id)

        comparison_deltas = client.get(f"/v1/comparisons/{comparison_id}/deltas")
        self.assertEqual(comparison_deltas.status_code, 200)
        self.assertIn("items", comparison_deltas.json())

        release_control = client.get("/v1/release-control", params={"limit": 1})
        self.assertEqual(release_control.status_code, 200)
        self.assertIn("items", release_control.json())

        decision = client.post(
            "/v1/release-decisions",
            json={"run_id": first_run_id, "decision": "approved", "notes": "Ready."},
        )
        self.assertEqual(decision.status_code, 200)
        self.assertEqual(decision.json()["decision"], "approved")
        decision_id = decision.json()["id"]
        decision_detail = client.get(f"/v1/release-decisions/{decision_id}")
        self.assertEqual(decision_detail.status_code, 200)
        self.assertEqual(decision_detail.json()["id"], decision_id)
        decision_list = client.get("/v1/release-decisions", params={"run_id": first_run_id})
        self.assertEqual(decision_list.status_code, 200)
        self.assertEqual(decision_list.json()["items"][0]["id"], decision_id)

    def test_v1_rag_gold_curation_workflow(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service()
        service.register_dataset(
            DatasetSpec(
                name="api_rag_gold",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "DeltaEval evaluates RAG systems."})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("retrieval_quality"))
        service.register_runtime_preset(
            "rag-gold-runtime",
            {
                "name": "rag-gold-runtime",
                "mode": "static",
                "payload": {
                    "answer": "DeltaEval evaluates RAG systems.",
                    "retrieval_hits": [
                        {
                            "document_id": "doc-gold",
                            "chunk_id": "c1",
                            "text": "DeltaEval evaluates RAG systems.",
                            "score": 0.95,
                            "rank": 1,
                            "attributed": True,
                        }
                    ],
                },
            },
        )
        client = TestClient(create_app(service))
        run_response = client.post(
            "/runs",
            json={
                "name": "api-rag-gold-run",
                "dataset_name": "api_rag_gold",
                "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
                "evaluator_names": ["retrieval_quality"],
                "runtime_name": "rag-gold-runtime",
            },
        )
        self.assertEqual(run_response.status_code, 200)
        run_id = run_response.json()["run"]["id"]

        candidates = client.get(f"/v1/runs/{run_id}/rag-gold-candidates")
        self.assertEqual(candidates.status_code, 200)
        self.assertEqual(candidates.json()["items"][0]["hit"]["document_id"], "doc-gold")

        gold_dataset = client.post(
            "/v1/datasets/rag-gold",
            json={"run_id": run_id, "name": "api_rag_gold_curated", "include_attributed_only": True},
        )
        self.assertEqual(gold_dataset.status_code, 200)
        self.assertEqual(gold_dataset.json()["dataset"]["dataset_kind"], "gold")
        self.assertEqual(gold_dataset.json()["dataset"]["examples"][0]["labels"]["gold_chunks"][0]["chunk_id"], "c1")

    def test_actor_header_is_propagated_to_audit_for_runs_and_jobs(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        audit_sink = InMemoryAuditSink()
        service = ApplicationService(
            engine=ExecutionEngine(
                run_store=InMemoryRunStore(),
                trace_store=InMemoryTraceStore(),
                dataset_store=InMemoryDatasetStore(),
                artifact_store=InMemoryArtifactStore(),
                feedback_store=InMemoryFeedbackStore(),
                policy_engine=InMemoryPolicyEngine(),
                authz_service=InMemoryAuthzService(),
                audit_sink=audit_sink,
            ),
            registry=InMemoryRegistry(),
        )
        service.register_dataset(
            DatasetSpec(
                name="actor_api",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset("actor-runtime", {"name": "actor-runtime", "mode": "static", "payload": {"answer": "A"}})
        client = TestClient(create_app(service))
        payload = {
            "name": "actor-run",
            "dataset_name": "actor_api",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "actor-runtime",
        }
        run_response = client.post("/runs", json=payload, headers={"X-DeltaEval-Actor": "alice"})
        self.assertEqual(run_response.status_code, 200)
        self.assertTrue(any(event["actor"] == "alice" and event["action"] == "run.completed" for event in audit_sink.events))

        job_response = client.post("/run-jobs", json={**payload, "name": "actor-job", "idempotency_key": "actor-job"}, headers={"X-DeltaEval-Actor": "bob"})
        self.assertEqual(job_response.status_code, 200)
        self.assertEqual(job_response.json()["job"]["actor"], "bob")
        self.assertTrue(any(event["actor"] == "bob" and event["action"] == "run_job.enqueued" for event in audit_sink.events))

    def test_api_auth_rejects_missing_and_invalid_keys(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service(
            authz_service=StaticRoleAuthzService(allow_system=False)
        )
        client = TestClient(create_app(service, api_auth_config=api_auth_config()))

        missing = client.get("/v1/runs")
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(missing.json()["detail"]["code"], "auth_required")

        invalid = client.get("/v1/runs", headers={"X-DeltaEval-API-Key": "bad-key"})
        self.assertEqual(invalid.status_code, 401)
        self.assertEqual(invalid.json()["detail"]["code"], "invalid_api_key")

    def test_api_auth_roles_gate_reads_and_writes(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        service = create_test_service(
            authz_service=StaticRoleAuthzService(allow_system=False)
        )
        service.register_dataset(
            DatasetSpec(
                name="auth_api",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset("auth-runtime", {"name": "auth-runtime", "mode": "static", "payload": {"answer": "A"}})
        client = TestClient(create_app(service, api_auth_config=api_auth_config(), bootstrap_mutations_enabled=True))
        payload = {
            "name": "auth-job",
            "dataset_name": "auth_api",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "auth-runtime",
            "idempotency_key": "auth-job",
        }

        viewer_read = client.get("/v1/runs", headers={"Authorization": "Bearer viewer-key"})
        self.assertEqual(viewer_read.status_code, 200)

        viewer_write = client.post("/runs", json={key: value for key, value in payload.items() if key != "idempotency_key"}, headers={"Authorization": "Bearer viewer-key"})
        self.assertEqual(viewer_write.status_code, 403)
        self.assertEqual(viewer_write.json()["detail"]["code"], "forbidden")

        runner_job = client.post("/run-jobs", json=payload, headers={"Authorization": "Bearer runner-key"})
        self.assertEqual(runner_job.status_code, 200)
        processed = client.post("/run-jobs/process-next", headers={"Authorization": "Bearer runner-key"})
        self.assertEqual(processed.status_code, 200)
        self.assertEqual(processed.json()["job"]["status"], "completed")
        run_id = processed.json()["run"]["id"]

        runner_decision = client.post(
            "/v1/release-decisions",
            json={"run_id": run_id, "decision": "approved"},
            headers={"Authorization": "Bearer runner-key"},
        )
        self.assertEqual(runner_decision.status_code, 200)
        viewer_decision_read = client.get("/v1/release-decisions", headers={"Authorization": "Bearer viewer-key"})
        self.assertEqual(viewer_decision_read.status_code, 200)
        runner_override = client.post(
            "/v1/release-decisions",
            json={"run_id": run_id, "decision": "override", "override_reason": "Accept known issue."},
            headers={"Authorization": "Bearer runner-key"},
        )
        self.assertEqual(runner_override.status_code, 403)
        admin_override = client.post(
            "/v1/release-decisions",
            json={"run_id": run_id, "decision": "override", "override_reason": "Accept known issue."},
            headers={"Authorization": "Bearer admin-key"},
        )
        self.assertEqual(admin_override.status_code, 200)

        blocked_registration = client.post("/evaluators", json={"name": "exact_match"}, headers={"Authorization": "Bearer runner-key"})
        self.assertEqual(blocked_registration.status_code, 403)
        self.assertEqual(blocked_registration.json()["detail"]["code"], "forbidden")

        admin_registration = client.post(
            "/runtime-presets",
            json={"name": "admin-runtime", "mode": "static", "payload": {"answer": "A"}},
            headers={"Authorization": "Bearer admin-key"},
        )
        self.assertEqual(admin_registration.status_code, 200)

    def test_api_auth_uses_api_key_actor_instead_of_spoofed_actor_header(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        audit_sink = InMemoryAuditSink()
        service = create_test_service(
            authz_service=StaticRoleAuthzService(allow_system=False),
            audit_sink=audit_sink,
        )
        service.register_dataset(
            DatasetSpec(
                name="auth_actor_api",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset("auth-actor-runtime", {"name": "auth-actor-runtime", "mode": "static", "payload": {"answer": "A"}})
        client = TestClient(create_app(service, api_auth_config=api_auth_config()))
        payload = {
            "name": "auth-actor-job",
            "dataset_name": "auth_actor_api",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "auth-actor-runtime",
            "idempotency_key": "auth-actor-job",
        }

        response = client.post(
            "/run-jobs",
            json=payload,
            headers={"Authorization": "Bearer runner-key", "X-DeltaEval-Actor": "mallory"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["job"]["actor"], "runner-user")
        self.assertTrue(any(event["actor"] == "runner-user" and event["action"] == "run_job.enqueued" for event in audit_sink.events))
        self.assertFalse(any(event["actor"] == "mallory" for event in audit_sink.events))

    def test_api_auth_supports_durable_key_store_revocation_and_audit_metadata(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        db_path = ROOT / ".testdata" / "api_key_auth.db"
        if db_path.exists():
            db_path.unlink()
        key_store = SQLiteApiKeyStore(db_path)
        api_key, record = key_store.issue_key(
            actor="tenant-runner",
            roles=("runner",),
            tenant_id="tenant-1",
            project_ids=("project-a",),
        )
        audit_sink = InMemoryAuditSink()
        service = create_test_service(
            authz_service=StaticRoleAuthzService(allow_system=False),
            audit_sink=audit_sink,
        )
        service.register_dataset(
            DatasetSpec(
                name="durable_auth_api",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset("durable-auth-runtime", {"name": "durable-auth-runtime", "mode": "static", "payload": {"answer": "A"}})
        client = TestClient(create_app(service, api_auth_config=ApiAuthConfig(enabled=True, api_key_store=key_store)))

        read = client.get("/v1/runs", headers={"Authorization": f"Bearer {api_key}"})
        self.assertEqual(read.status_code, 200)
        used = key_store.get_key(record.key_id)
        self.assertIsNotNone(used.last_used_at)
        self.assertTrue(
            any(
                event["actor"] == "tenant-runner"
                and event["action"] == "auth.allowed"
                and event["metadata"]["key_id"] == record.key_id
                and event["metadata"]["tenant_id"] == "tenant-1"
                and event["metadata"]["project_id"] == "project-a"
                and event["metadata"]["allowed_project_ids"] == ["project-a"]
                for event in audit_sink.events
            )
        )

        payload = {
            "name": "durable-auth-job",
            "dataset_name": "durable_auth_api",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "durable-auth-runtime",
            "idempotency_key": "durable-auth-job",
        }
        write = client.post("/run-jobs", json=payload, headers={"Authorization": f"Bearer {api_key}"})
        self.assertEqual(write.status_code, 200)
        self.assertEqual(write.json()["job"]["actor"], "tenant-runner")

        wrong_project = client.get(
            "/v1/runs",
            headers={"Authorization": f"Bearer {api_key}", "X-DeltaEval-Project": "project-b"},
        )
        self.assertEqual(wrong_project.status_code, 403)
        self.assertEqual(wrong_project.json()["detail"]["code"], "project_forbidden")
        wrong_tenant = client.get(
            "/v1/runs",
            headers={"Authorization": f"Bearer {api_key}", "X-DeltaEval-Tenant": "tenant-b"},
        )
        self.assertEqual(wrong_tenant.status_code, 403)
        self.assertEqual(wrong_tenant.json()["detail"]["code"], "tenant_forbidden")
        self.assertTrue(any(event["actor"] == "tenant-runner" and event["action"] == "auth.scope_denied" for event in audit_sink.events))

        key_store.revoke_key(record.key_id)
        revoked = client.get("/v1/runs", headers={"Authorization": f"Bearer {api_key}"})
        self.assertEqual(revoked.status_code, 401)
        self.assertEqual(revoked.json()["detail"]["code"], "invalid_api_key")
        self.assertTrue(any(event["actor"] == "anonymous" and event["action"] == "auth.failed" for event in audit_sink.events))

    def test_api_auth_scopes_created_resources_by_tenant_and_project(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        db_path = ROOT / ".testdata" / "api_scope_auth.db"
        if db_path.exists():
            db_path.unlink()
        key_store = SQLiteApiKeyStore(db_path)
        key_a, _ = key_store.issue_key(actor="admin-a", roles=("admin",), tenant_id="tenant-1", project_ids=("project-a",))
        key_b, _ = key_store.issue_key(actor="admin-b", roles=("admin",), tenant_id="tenant-1", project_ids=("project-b",))
        audit_sink = InMemoryAuditSink()
        service = create_test_service(authz_service=StaticRoleAuthzService(allow_system=False), audit_sink=audit_sink)
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_runtime_preset("scope-runtime", {"name": "scope-runtime", "mode": "static", "payload": {"answer": "A"}})
        client = TestClient(create_app(service, api_auth_config=ApiAuthConfig(enabled=True, api_key_store=key_store)))

        dataset_payload = {
            "name": "scoped_dataset",
            "examples": [{"input": {"question": "Q"}, "expected_output": {"answer": "A"}}],
        }
        created_dataset = client.post("/datasets", json=dataset_payload, headers={"Authorization": f"Bearer {key_a}"})
        self.assertEqual(created_dataset.status_code, 200)
        self.assertEqual(created_dataset.json()["metadata"]["security_scope"]["project_id"], "project-a")

        run_payload = {
            "name": "scoped-job",
            "dataset_name": "scoped_dataset",
            "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
            "evaluator_names": ["exact_match"],
            "runtime_name": "scope-runtime",
            "idempotency_key": "scoped-job",
        }
        created_job = client.post("/run-jobs", json=run_payload, headers={"Authorization": f"Bearer {key_a}"})
        self.assertEqual(created_job.status_code, 200)
        run_id = created_job.json()["run"]["id"]
        job_id = created_job.json()["job"]["id"]
        self.assertEqual(created_job.json()["run"]["metadata"]["security_scope"]["project_id"], "project-a")

        visible_a = client.get("/v1/runs", headers={"Authorization": f"Bearer {key_a}"})
        self.assertEqual(len(visible_a.json()["items"]), 1)
        hidden_b = client.get("/v1/runs", headers={"Authorization": f"Bearer {key_b}"})
        self.assertEqual(hidden_b.json()["items"], [])

        datasets_b = client.get("/v1/datasets", headers={"Authorization": f"Bearer {key_b}"})
        self.assertEqual(datasets_b.json()["items"], [])
        dataset_detail_b = client.get("/v1/datasets/scoped_dataset", headers={"Authorization": f"Bearer {key_b}"})
        self.assertEqual(dataset_detail_b.status_code, 403)
        self.assertEqual(dataset_detail_b.json()["detail"]["code"], "scope_forbidden")

        run_detail_b = client.get(f"/v1/runs/{run_id}", headers={"Authorization": f"Bearer {key_b}"})
        self.assertEqual(run_detail_b.status_code, 403)
        jobs_b = client.get("/v1/run-jobs", headers={"Authorization": f"Bearer {key_b}"})
        self.assertEqual(jobs_b.json()["items"], [])
        job_b = client.get(f"/run-jobs/{job_id}", headers={"Authorization": f"Bearer {key_b}"})
        self.assertEqual(job_b.status_code, 403)

        created_dataset_b = client.post(
            "/datasets",
            json={**dataset_payload, "name": "scoped_dataset_b"},
            headers={"Authorization": f"Bearer {key_b}"},
        )
        self.assertEqual(created_dataset_b.status_code, 200)
        created_job_b = client.post(
            "/run-jobs",
            json={**run_payload, "name": "scoped-job-b", "dataset_name": "scoped_dataset_b", "idempotency_key": "scoped-job-b"},
            headers={"Authorization": f"Bearer {key_b}"},
        )
        self.assertEqual(created_job_b.status_code, 200)
        run_b_id = created_job_b.json()["run"]["id"]

        foreign_trace = client.post(
            "/production-traces",
            json={
                "source": "gateway",
                "trace": [{"run_id": run_b_id, "name": "root", "kind": "run", "input_payload": {}, "output_payload": {}}],
            },
            headers={"Authorization": f"Bearer {key_a}"},
        )
        self.assertEqual(foreign_trace.status_code, 403)
        self.assertEqual(foreign_trace.json()["detail"]["code"], "scope_forbidden")

        own_trace = client.post(
            "/production-traces",
            json={
                "source": "gateway",
                "trace": [
                    {
                        "run_id": "prod_scope_a",
                        "name": "root",
                        "kind": "run",
                        "input_payload": {"question": "Q"},
                        "output_payload": {"answer": "A"},
                    }
                ],
            },
            headers={"Authorization": f"Bearer {key_a}"},
        )
        self.assertEqual(own_trace.status_code, 200)
        stored_span = service.engine.trace_store.get_spans("prod_scope_a")[0]
        self.assertEqual(stored_span.metadata["security_scope"]["project_id"], "project-a")

        foreign_trace_append = client.post(
            "/production-traces",
            json={
                "source": "gateway",
                "trace": [{"run_id": "prod_scope_a", "name": "root-b", "kind": "run", "input_payload": {}, "output_payload": {}}],
            },
            headers={"Authorization": f"Bearer {key_b}"},
        )
        self.assertEqual(foreign_trace_append.status_code, 403)
        self.assertEqual(foreign_trace_append.json()["detail"]["code"], "scope_forbidden")

        foreign_materialize = client.post(
            "/datasets/materialize",
            json={"source_trace_ids": ["prod_scope_a"], "name": "foreign_materialized"},
            headers={"Authorization": f"Bearer {key_b}"},
        )
        self.assertEqual(foreign_materialize.status_code, 403)
        self.assertEqual(foreign_materialize.json()["detail"]["code"], "scope_forbidden")

        own_materialize = client.post(
            "/datasets/materialize",
            json={"source_trace_ids": ["prod_scope_a"], "name": "own_materialized"},
            headers={"Authorization": f"Bearer {key_a}"},
        )
        self.assertEqual(own_materialize.status_code, 200)
        self.assertEqual(own_materialize.json()["metadata"]["security_scope"]["project_id"], "project-a")
        self.assertTrue(any(event["action"] == "auth.scope_denied" and event["metadata"]["reason"] == "resource_scope_mismatch" for event in audit_sink.events))

    def test_api_auth_scopes_rag_gold_materialization(self) -> None:
        if FastAPI is None or TestClient is None:
            self.skipTest("FastAPI test client is unavailable")

        db_path = ROOT / ".testdata" / "api_rag_gold_scope_auth.db"
        if db_path.exists():
            db_path.unlink()
        key_store = SQLiteApiKeyStore(db_path)
        key_a, _ = key_store.issue_key(actor="admin-a", roles=("admin",), tenant_id="tenant-1", project_ids=("project-a",))
        key_b, _ = key_store.issue_key(actor="admin-b", roles=("admin",), tenant_id="tenant-1", project_ids=("project-b",))
        service = create_test_service(authz_service=StaticRoleAuthzService(allow_system=False))
        service.register_evaluator(create_builtin_evaluator("retrieval_quality"))
        service.register_runtime_preset(
            "rag-scope-runtime",
            {
                "name": "rag-scope-runtime",
                "mode": "static",
                "payload": {
                    "answer": "DeltaEval evaluates RAG systems.",
                    "retrieval_hits": [
                        {
                            "document_id": "doc-scope",
                            "chunk_id": "c1",
                            "text": "DeltaEval evaluates RAG systems.",
                            "score": 0.95,
                            "rank": 1,
                            "attributed": True,
                        }
                    ],
                },
            },
        )
        client = TestClient(create_app(service, api_auth_config=ApiAuthConfig(enabled=True, api_key_store=key_store)))
        dataset = client.post(
            "/datasets",
            json={
                "name": "rag_scope_dataset",
                "examples": [{"input": {"question": "Q"}, "expected_output": {"answer": "DeltaEval evaluates RAG systems."}}],
            },
            headers={"Authorization": f"Bearer {key_a}"},
        )
        self.assertEqual(dataset.status_code, 200)
        run = client.post(
            "/runs",
            json={
                "name": "rag-scope-run",
                "dataset_name": "rag_scope_dataset",
                "task": {"name": "qa", "input_keys": ["question"], "output_keys": ["answer"]},
                "evaluator_names": ["retrieval_quality"],
                "runtime_name": "rag-scope-runtime",
            },
            headers={"Authorization": f"Bearer {key_a}"},
        )
        self.assertEqual(run.status_code, 200)
        run_id = run.json()["run"]["id"]

        foreign_gold = client.post(
            "/v1/datasets/rag-gold",
            json={"run_id": run_id, "name": "foreign_rag_gold", "include_attributed_only": True},
            headers={"Authorization": f"Bearer {key_b}"},
        )
        self.assertEqual(foreign_gold.status_code, 403)
        self.assertEqual(foreign_gold.json()["detail"]["code"], "scope_forbidden")

        own_gold = client.post(
            "/v1/datasets/rag-gold",
            json={"run_id": run_id, "name": "own_rag_gold", "include_attributed_only": True},
            headers={"Authorization": f"Bearer {key_a}"},
        )
        self.assertEqual(own_gold.status_code, 200)
        self.assertEqual(own_gold.json()["dataset"]["metadata"]["security_scope"]["project_id"], "project-a")


if __name__ == "__main__":
    unittest.main()

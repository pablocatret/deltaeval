from __future__ import annotations

import sys
import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval import DeltaEval
from deltaeval.adapters.sqlite import (
    SQLiteApiKeyStore,
    SQLiteAuditSink,
    SQLiteAnalyticsStore,
    SQLiteArtifactStore,
    SQLiteDatasetStore,
    SQLiteFeedbackStore,
    SQLitePolicyEngine,
    SQLiteRegistry,
    SQLiteRunJobStore,
    SQLiteRunStore,
    SQLiteStore,
    SQLiteTraceStore,
    StaticRoleAuthzService,
)
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.capabilities.evaluators import ExactMatchEvaluator, GroundednessEvaluator
from deltaeval.domain.schemas import (
    ComparisonDelta,
    ComparisonReport,
    DatasetExample,
    DatasetSpec,
    EvalSpec,
    FailureMode,
    FeedbackRecord,
    JudgeDecision,
    MetricResult,
    ReleaseDecisionRecord,
    ReleaseGate,
    RetrievalHit,
    RunJobRecord,
    RunRecord,
    RunSpec,
    TaskSpec,
    ToolCall,
    TraceSpan,
)
from deltaeval.runtime.engine import ExecutionEngine
from deltaeval.services.app import ApplicationService
from deltaeval.adapters.memory import InMemoryAuditSink, InMemoryAuthzService


class SQLiteAdapterTests(unittest.TestCase):
    def _db_path(self, name: str) -> Path:
        tmpdir = ROOT / ".testdata"
        tmpdir.mkdir(exist_ok=True)
        path = tmpdir / name
        if path.exists():
            path.unlink()
        return path

    def test_sqlite_persistence_roundtrip_and_queries(self) -> None:
        db_path = self._db_path("deltaeval.db")
        framework = DeltaEval.create_sqlite(db_path)
        framework.register_evaluator(create_builtin_evaluator("exact_match"))
        framework.register_evaluator(create_builtin_evaluator("groundedness"))
        framework.register_runtime_preset(
            "sqlite-runtime",
            {
                "name": "sqlite-runtime",
                "mode": "static",
                "payload": {
                    "answer": "DeltaEval is a professional evaluation framework.",
                    "contexts": ["DeltaEval is a professional evaluation framework."],
                    "retrieval_hits": [{"document_id": "doc-1", "chunk_id": "c1", "text": "DeltaEval is a professional evaluation framework.", "score": 0.99}],
                },
            },
        )
        dataset = DatasetSpec(
            name="prod_shadow",
            input_schema={"question": "string"},
            output_schema={"answer": "string"},
            examples=[
                DatasetExample(
                    input={"question": "What is DeltaEval?"},
                    expected_output={"answer": "DeltaEval is a professional evaluation framework."},
                )
            ],
            dataset_kind="regression_benchmark",
            version_label="2026.04",
        )
        framework.register_dataset(dataset)
        run_spec = RunSpec(
            name="sqlite-run",
            task=TaskSpec(name="qa", input_keys=("question",), output_keys=("answer",)),
            dataset_name="prod_shadow",
            eval_spec=EvalSpec(
                evaluators=("exact_match", "groundedness"),
                release_gates=(ReleaseGate(metric_name="exact_match", minimum=1.0),),
            ),
            environment="staging",
            model_versions={"primary": "v1"},
        )
        result = framework.run(
            run_spec,
            executor=lambda _: {
                "answer": "DeltaEval is a professional evaluation framework.",
                "contexts": ["DeltaEval is a professional evaluation framework."],
                "retrieval_hits": [{"document_id": "doc-1", "chunk_id": "c1", "text": "DeltaEval is a professional evaluation framework.", "score": 0.99}],
                "tool_calls": [{"tool_name": "search_docs", "arguments": {"q": "what"}, "output": {"hits": 1}, "latency_ms": 13.0}],
            },
            evaluators=[ExactMatchEvaluator(), GroundednessEvaluator()],
        )
        framework.submit_feedback(FeedbackRecord(run_id=result.run.id, label="approved", notes="persisted"))
        framework.submit_run_spec(run_spec)
        started = framework.start_run(
            run_spec_name=run_spec.name,
            runtime_name="sqlite-runtime",
            evaluator_names=["exact_match", "groundedness"],
        )
        self.assertEqual(started.run.status, "completed")

        reloaded = DeltaEval.create_sqlite(db_path)
        runs = reloaded.list_runs()
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0]["dataset_name"], "prod_shadow")
        detail = reloaded.get_run_detail(result.run.id)
        self.assertEqual(detail["feedback"][0]["label"], "approved")
        self.assertEqual(detail["scorecard"]["summary"]["metrics"]["exact_match"], 1.0)
        self.assertEqual(detail["traces"][0]["retrieval_hits"][0]["document_id"], "doc-1")
        self.assertGreaterEqual(len(reloaded.list_runs()), 2)

    def test_sqlite_registry_and_service_queries(self) -> None:
        db_path = self._db_path("queries.db")
        service = ApplicationService(
            engine=ExecutionEngine(
                run_store=SQLiteRunStore(db_path),
                trace_store=SQLiteTraceStore(db_path),
                dataset_store=SQLiteDatasetStore(db_path),
                artifact_store=SQLiteArtifactStore(db_path),
                feedback_store=SQLiteFeedbackStore(db_path),
                policy_engine=SQLitePolicyEngine(db_path),
                authz_service=InMemoryAuthzService(),
                audit_sink=InMemoryAuditSink(),
            ),
            registry=SQLiteRegistry(db_path),
        )
        service.register_evaluator(create_builtin_evaluator("exact_match"))
        service.register_evaluator(create_builtin_evaluator("groundedness"))
        service.register_runtime_preset(
            "query-runtime",
            {
                "name": "query-runtime",
                "mode": "static",
                "payload": {"answer": "wrong", "contexts": ["noise"]},
            },
        )
        dataset = DatasetSpec(
            name="trace_source",
            examples=[
                DatasetExample(
                    input={"question": "Q"},
                    expected_output={"answer": "A"},
                )
            ],
            dataset_kind="source",
        )
        service.register_dataset(dataset)
        run_spec = RunSpec(
            name="candidate",
            task=TaskSpec(name="qa", input_keys=("question",), output_keys=("answer",)),
            dataset_name=dataset.name,
            eval_spec=EvalSpec(evaluators=("exact_match",)),
            environment="prod",
            model_versions={"primary": "candidate-v2"},
        )
        service.submit_run_spec(run_spec)
        result = service.start_run(
            run_spec_name=run_spec.name,
            runtime_name="query-runtime",
            evaluator_names=["exact_match", "groundedness"],
        )
        self.assertTrue(service.list_failures())
        self.assertEqual(service.get_dataset_detail(dataset.name)["stats"]["dataset_kind"], "source")
        materialized = service.materialize_dataset_from_production(source_trace_ids=[result.run.id], name="shadow_set")
        self.assertEqual(materialized.dataset_kind, "production_derived")
        replay = service.start_replay(
            baseline_run_id=result.run.id,
            run_spec_name=run_spec.name,
            runtime_name="query-runtime",
            evaluator_names=["exact_match", "groundedness"],
        )
        self.assertIn("comparison", replay)

    def test_sqlite_schema_migration_indexes_and_audit_are_durable(self) -> None:
        db_path = self._db_path("ops.db")
        store = SQLiteStore(db_path)
        self.assertIn(1, store.applied_migrations())
        self.assertIn(2, store.applied_migrations())
        self.assertIn(5, store.applied_migrations())
        self.assertIn(6, store.applied_migrations())
        self.assertIn(7, store.applied_migrations())

        with store.connection() as conn:
            indexes = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()}
            self.assertIn("idx_traces_run_parent", indexes)
            self.assertIn("idx_artifacts_run_kind", indexes)
            self.assertIn("idx_run_jobs_status_created", indexes)
            self.assertIn("idx_trace_spans_run_kind", indexes)
            self.assertIn("idx_retrieval_hits_run_rank", indexes)
            self.assertIn("idx_tool_calls_run_tool", indexes)
            self.assertIn("idx_span_usage_run", indexes)
            self.assertIn("idx_judge_decisions_run", indexes)
            self.assertIn("idx_comparison_deltas_comparison_metric", indexes)
            tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
            self.assertIn("run_jobs", tables)
            self.assertIn("api_keys", tables)
            self.assertIn("trace_spans", tables)
            self.assertIn("retrieval_hits_readmodel", tables)
            self.assertIn("tool_calls_readmodel", tables)
            self.assertIn("span_usage", tables)
            self.assertIn("judge_decisions_readmodel", tables)
            self.assertIn("comparison_reports", tables)
            self.assertIn("comparison_deltas", tables)
            run_columns = {row["name"] for row in conn.execute("PRAGMA table_info(runs)").fetchall()}
            self.assertIn("tenant_id", run_columns)
            self.assertIn("project_id", run_columns)

        audit = SQLiteAuditSink(db_path)
        audit.record("alice", "run.execute", "dataset:support", {"run_id": "run_1"})
        reloaded = SQLiteAuditSink(db_path)
        events = reloaded.list_events(actor="alice")
        self.assertEqual(events[0]["action"], "run.execute")
        self.assertEqual(events[0]["metadata"]["run_id"], "run_1")

    def test_sqlite_api_key_store_issues_revokes_and_rotates_hashed_keys(self) -> None:
        db_path = self._db_path("api_keys.db")
        store = SQLiteApiKeyStore(db_path)
        plaintext, record = store.issue_key(
            actor="alice",
            roles=("runner",),
            tenant_id="tenant-a",
            project_ids=("project-1",),
            metadata={"purpose": "ci"},
        )
        self.assertNotEqual(plaintext, record.key_hash)
        self.assertTrue(record.active)

        reloaded = SQLiteApiKeyStore(db_path)
        found = reloaded.lookup_key(plaintext)
        self.assertIsNotNone(found)
        self.assertEqual(found.actor, "alice")
        self.assertEqual(found.tenant_id, "tenant-a")
        self.assertEqual(found.project_ids, ("project-1",))
        self.assertEqual(found.metadata["purpose"], "ci")

        reloaded.mark_used(record.key_id, used_at=datetime(2026, 1, 1, tzinfo=UTC))
        self.assertEqual(reloaded.get_key(record.key_id).last_used_at, datetime(2026, 1, 1, tzinfo=UTC))

        rotated_plaintext, rotated = reloaded.rotate_key(record.key_id)
        self.assertFalse(reloaded.lookup_key(plaintext).active)
        self.assertEqual(reloaded.lookup_key(rotated_plaintext).key_id, rotated.key_id)
        self.assertEqual(rotated.metadata["rotated_from"], record.key_id)
        self.assertEqual(reloaded.get_key(record.key_id).revoked_at.tzinfo, UTC)

    def test_sqlite_run_job_store_roundtrip_idempotency_and_claim_order(self) -> None:
        db_path = self._db_path("jobs.db")
        store = SQLiteRunJobStore(db_path)
        first = store.create_job(
            RunJobRecord(
                run_id="run_1",
                run_spec_name="spec",
                runtime_name="runtime",
                evaluator_names=("exact_match",),
                idempotency_key="job-key",
            )
        )
        second = store.create_job(
            RunJobRecord(
                run_id="run_2",
                run_spec_name="spec",
                runtime_name="runtime",
                evaluator_names=("groundedness",),
            )
        )
        reloaded = SQLiteRunJobStore(db_path)
        self.assertEqual(reloaded.get_job(first.id).idempotency_key, "job-key")
        self.assertEqual(reloaded.get_job_by_idempotency_key("job-key").id, first.id)
        with self.assertRaises(ValueError):
            reloaded.create_job(
                RunJobRecord(
                    run_id="run_3",
                    run_spec_name="spec",
                    runtime_name="runtime",
                    evaluator_names=("exact_match",),
                    idempotency_key="job-key",
                )
            )
        claimed = reloaded.claim_next_queued()
        self.assertEqual(claimed.id, first.id)
        self.assertEqual(claimed.status, "running")
        self.assertEqual(claimed.attempts, 1)
        self.assertEqual(reloaded.list_jobs(status="queued")[0].id, second.id)

    def test_sqlite_v1_database_is_upgraded_with_run_jobs_table(self) -> None:
        db_path = self._db_path("v1_upgrade.db")
        with sqlite3.connect(db_path) as conn:
            conn.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
            conn.execute("INSERT INTO schema_migrations (version, applied_at) VALUES (1, '2026-01-01T00:00:00+00:00')")
            conn.commit()

        store = SQLiteStore(db_path)
        self.assertEqual(store.applied_migrations(), (1, 2, 3, 4, 5, 6, 7))
        with store.connection() as conn:
            tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
            self.assertIn("run_jobs", tables)
            self.assertIn("metric_results", tables)
            self.assertIn("failure_modes", tables)
            self.assertIn("release_decisions", tables)
            self.assertIn("api_keys", tables)
            self.assertIn("trace_spans", tables)
            self.assertIn("comparison_deltas", tables)
            self.assertIn("tenant_id", {row["name"] for row in conn.execute("PRAGMA table_info(datasets)").fetchall()})
            self.assertIn("project_id", {row["name"] for row in conn.execute("PRAGMA table_info(run_jobs)").fetchall()})
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(run_jobs)").fetchall()}
            self.assertIn("lease_expires_at", columns)

    def test_sqlite_trace_readmodels_are_queryable(self) -> None:
        db_path = self._db_path("trace_readmodels.db")
        scope = {"security_scope": {"tenant_id": "tenant-1", "project_id": "project-a"}}
        run = SQLiteRunStore(db_path).create_run(RunRecord(run_spec_id="spec", name="run", dataset_name="dataset", metadata=scope))
        trace_store = SQLiteTraceStore(db_path)
        span = TraceSpan(
            id="span_queryable",
            run_id=run.id,
            name="rag step",
            kind="retrieval",
            status="completed",
            retrieval_hits=[
                RetrievalHit(
                    id="hit_queryable",
                    document_id="doc-1",
                    chunk_id="chunk-1",
                    text="Evidence",
                    score=0.91,
                    rank=1,
                    attributed=True,
                )
            ],
            tool_calls=[
                ToolCall(
                    id="tool_queryable",
                    tool_name="search",
                    arguments={"q": "deltaeval"},
                    output={"hits": 1},
                    latency_ms=12.5,
                    success=True,
                )
            ],
            cost=0.02,
            tokens=42,
        )
        trace_store.save_spans([span])

        self.assertEqual(trace_store.list_span_rows(run_id=run.id, kind="retrieval")[0]["id"], "span_queryable")
        self.assertEqual(trace_store.list_retrieval_hit_rows(run_id=run.id)[0]["document_id"], "doc-1")
        self.assertEqual(trace_store.list_tool_call_rows(run_id=run.id, tool_name="search", success=True)[0]["tool_name"], "search")
        self.assertEqual(trace_store.list_usage_rows(run_id=run.id)[0]["tokens"], 42)
        self.assertEqual(trace_store.list_span_rows(tenant_id="tenant-1", project_id="project-a")[0]["id"], "span_queryable")
        self.assertEqual(trace_store.list_span_rows(tenant_id="tenant-1", project_id="project-b"), [])

    def test_sqlite_judge_and_comparison_readmodels_are_queryable(self) -> None:
        db_path = self._db_path("analytics_readmodels.db")
        scope = {"security_scope": {"tenant_id": "tenant-1", "project_id": "project-a"}}
        run_store = SQLiteRunStore(db_path)
        baseline = run_store.create_run(RunRecord(run_spec_id="spec", name="baseline", dataset_name="dataset", metadata=scope))
        candidate = run_store.create_run(RunRecord(run_spec_id="spec", name="candidate", dataset_name="dataset", metadata=scope))
        analytics = SQLiteAnalyticsStore(db_path)
        analytics.save_judge_decisions(
            candidate.id,
            "scorecard_1",
            [JudgeDecision(id="judge_queryable", judge_name="groundedness_judge", score=0.8, verdict="pass", reasoning="Grounded.", evidence=["chunk-1"])],
        )
        self.assertEqual(analytics.list_judge_decision_rows(run_id=candidate.id)[0]["judge_name"], "groundedness_judge")
        self.assertEqual(analytics.list_judge_decision_rows(judge_name="groundedness_judge", tenant_id="tenant-1")[0]["id"], "judge_queryable")

        registry = SQLiteRegistry(db_path)
        report = ComparisonReport(
            id="comparison_queryable",
            baseline_run_id=baseline.id,
            candidate_run_id=candidate.id,
            deltas=[
                ComparisonDelta(
                    id="delta_queryable",
                    metric_name="exact_match",
                    baseline_score=0.9,
                    candidate_score=0.7,
                    delta=-0.2,
                    regression=True,
                )
            ],
            summary={"regression_count": 1},
        )
        registry.register("comparison", report.id, report)
        self.assertEqual(registry.list_comparison_rows(tenant_id="tenant-1")[0]["id"], "comparison_queryable")
        self.assertEqual(registry.list_comparison_delta_rows(report.id)[0]["metric_name"], "exact_match")

    def test_sqlite_scope_columns_support_query_pushdown(self) -> None:
        db_path = self._db_path("scope_pushdown.db")
        run_store = SQLiteRunStore(db_path)
        dataset_store = SQLiteDatasetStore(db_path)
        job_store = SQLiteRunJobStore(db_path)
        scope_a = {"security_scope": {"tenant_id": "tenant-1", "project_id": "project-a"}}
        scope_b = {"security_scope": {"tenant_id": "tenant-1", "project_id": "project-b"}}
        dataset_store.save_dataset(DatasetSpec(name="dataset_a", metadata=scope_a))
        dataset_store.save_dataset(DatasetSpec(name="dataset_b", metadata=scope_b))
        run_a = run_store.create_run(RunRecord(run_spec_id="spec", name="run_a", dataset_name="dataset_a", metadata=scope_a))
        run_b = run_store.create_run(RunRecord(run_spec_id="spec", name="run_b", dataset_name="dataset_b", metadata=scope_b))
        job_store.create_job(RunJobRecord(run_id=run_a.id, run_spec_name="spec", runtime_name="rt", evaluator_names=("exact_match",), metadata=scope_a))
        job_store.create_job(RunJobRecord(run_id=run_b.id, run_spec_name="spec", runtime_name="rt", evaluator_names=("exact_match",), metadata=scope_b))

        self.assertEqual([item.name for item in dataset_store.list_datasets(tenant_id="tenant-1", project_id="project-a")], ["dataset_a"])
        self.assertEqual([item.name for item in run_store.list_runs(tenant_id="tenant-1", project_id="project-b")], ["run_b"])
        self.assertEqual(len(job_store.list_jobs(tenant_id="tenant-1", project_id="project-a")), 1)

    def test_sqlite_analytics_store_persists_queryable_metrics_failures_and_release_decisions(self) -> None:
        db_path = self._db_path("analytics.db")
        store = SQLiteAnalyticsStore(db_path)
        metric = MetricResult(
            metric_name="groundedness",
            score=0.2,
            passed=False,
            severity="high",
            example_id="example_1",
            details={"evidence": [{"chunk_id": "chunk_1"}]},
        )
        failure = FailureMode(
            name="groundedness_failures",
            description="Weak grounding.",
            severity="high",
            example_ids=("example_1",),
            evidence=[{"chunk_id": "chunk_1"}],
            probable_cause="Unsupported answer.",
            recommended_action="Inspect grounding evidence.",
            metric_source="groundedness",
            metric_name="groundedness",
            category="grounding",
        )
        store.save_metric_results("run_1", "scorecard_1", [metric])
        store.save_failure_modes("run_1", "scorecard_1", [failure])
        decision = store.create_release_decision(
            ReleaseDecisionRecord(
                run_id="run_1",
                scorecard_id="scorecard_1",
                decision="blocked",
                reviewer="alice",
                gate_passed=False,
                gate_report={"passed": False},
            )
        )

        reloaded = SQLiteAnalyticsStore(db_path)
        self.assertEqual(reloaded.list_metric_results(run_id="run_1", metric_name="groundedness")[0].id, metric.id)
        self.assertEqual(reloaded.list_failure_modes(run_id="run_1", category="grounding")[0].recommended_action, "Inspect grounding evidence.")
        self.assertEqual(reloaded.get_release_decision(decision.id).reviewer, "alice")
        self.assertEqual(reloaded.list_release_decisions(run_id="run_1", decision="blocked")[0].id, decision.id)

    def test_sqlite_run_job_lease_heartbeat_cancel_and_recovery(self) -> None:
        db_path = self._db_path("jobs_reliability.db")
        store = SQLiteRunJobStore(db_path)
        job = store.create_job(
            RunJobRecord(
                run_id="run_lease",
                run_spec_name="spec",
                runtime_name="runtime",
                evaluator_names=("exact_match",),
                max_attempts=2,
                timeout_seconds=5,
            )
        )
        claimed = store.claim_next_queued(lease_seconds=10)
        self.assertEqual(claimed.id, job.id)
        self.assertIsNotNone(claimed.claimed_at)
        self.assertIsNotNone(claimed.heartbeat_at)
        self.assertIsNotNone(claimed.lease_expires_at)

        heartbeat = store.heartbeat_job(job.id, lease_seconds=20)
        self.assertGreater(heartbeat.lease_expires_at, claimed.lease_expires_at)

        cancelled = store.request_cancel(job.id, requested_at=datetime(2026, 1, 1, tzinfo=UTC))
        self.assertIsNotNone(cancelled.cancel_requested_at)

        cancelled.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        store.update_job(cancelled)
        recovered = store.recover_stale_running_jobs()
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0].status, "queued")

    def test_static_role_authz_blocks_unmapped_actors(self) -> None:
        authz = StaticRoleAuthzService(actor_roles={"analyst": {"analyst"}, "viewer": {"viewer"}})
        self.assertTrue(authz.authorize("analyst", "run.execute", "dataset:support"))
        self.assertTrue(authz.authorize("analyst", "comparison.create", "comparison"))
        self.assertTrue(authz.authorize("viewer", "api.read", "runs"))
        self.assertFalse(authz.authorize("viewer", "run.execute", "dataset:support"))
        self.assertFalse(authz.authorize("viewer", "dataset.write", "dataset:support"))
        self.assertTrue(authz.authorize("system", "run.execute", "dataset:support"))


if __name__ == "__main__":
    unittest.main()

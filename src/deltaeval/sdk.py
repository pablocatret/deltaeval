"""Typed SDK entry point."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from deltaeval.adapters.memory import InMemoryRegistry
from deltaeval.adapters.sqlite import (
    SQLiteAuditSink,
    SQLiteAnalyticsStore,
    SQLiteArtifactStore,
    SQLiteDatasetStore,
    SQLiteFeedbackStore,
    SQLitePolicyEngine,
    SQLiteRegistry,
    SQLiteRunJobStore,
    SQLiteRunStore,
    SQLiteTraceStore,
    StaticRoleAuthzService,
)
from deltaeval.domain.ports import (
    ArtifactStorePort,
    AuditPort,
    AuthzPort,
    DatasetStorePort,
    EvaluatorPort,
    FeedbackPort,
    PolicyPort,
    RunStorePort,
    TraceStorePort,
)
from deltaeval.domain.schemas import DatasetSpec, FeedbackRecord, ProductionTraceIngest, RunSpec, Scorecard
from deltaeval.runtime.engine import ExecutionEngine
from deltaeval.runtime.results import ComparisonResult, RunResult
from deltaeval.services.app import ApplicationService


@dataclass(slots=True)
class DeltaEval:
    app: ApplicationService

    @classmethod
    def create_default(
        cls,
        *,
        run_store: RunStorePort,
        trace_store: TraceStorePort,
        dataset_store: DatasetStorePort,
        artifact_store: ArtifactStorePort,
        feedback_store: FeedbackPort,
        policy_engine: PolicyPort,
        authz_service: AuthzPort,
        audit_sink: AuditPort,
    ) -> "DeltaEval":
        engine = ExecutionEngine(
            run_store=run_store,
            trace_store=trace_store,
            dataset_store=dataset_store,
            artifact_store=artifact_store,
            feedback_store=feedback_store,
            policy_engine=policy_engine,
            authz_service=authz_service,
            audit_sink=audit_sink,
        )
        return cls(app=ApplicationService(engine=engine, registry=InMemoryRegistry()))

    @classmethod
    def create_sqlite(cls, path: str | Path) -> "DeltaEval":
        db_path = str(path)
        engine = ExecutionEngine(
            run_store=SQLiteRunStore(db_path),
            trace_store=SQLiteTraceStore(db_path),
            dataset_store=SQLiteDatasetStore(db_path),
            artifact_store=SQLiteArtifactStore(db_path),
            feedback_store=SQLiteFeedbackStore(db_path),
            policy_engine=SQLitePolicyEngine(db_path),
            authz_service=StaticRoleAuthzService(),
            audit_sink=SQLiteAuditSink(db_path),
            analytics_store=SQLiteAnalyticsStore(db_path),
        )
        return cls(app=ApplicationService(engine=engine, registry=SQLiteRegistry(db_path), run_job_store=SQLiteRunJobStore(db_path)))

    def register_dataset(self, dataset: DatasetSpec) -> None:
        self.app.register_dataset(dataset)

    def register_evaluator(self, evaluator: EvaluatorPort) -> None:
        self.app.register_evaluator(evaluator)

    def register_runtime_preset(self, name: str, preset: dict[str, object]) -> None:
        self.app.register_runtime_preset(name, preset)

    def submit_run_spec(self, run_spec: RunSpec) -> RunSpec:
        return self.app.submit_run_spec(run_spec)

    def run(self, run_spec: RunSpec, executor, evaluators: Sequence[EvaluatorPort], actor: str = "system") -> RunResult:
        return self.app.run(run_spec, executor=executor, evaluators=evaluators, actor=actor)

    def start_run(self, run_spec_name: str, runtime_name: str, evaluator_names: Sequence[str], actor: str = "system") -> RunResult:
        return self.app.start_run(
            run_spec_name=run_spec_name,
            runtime_name=runtime_name,
            evaluator_names=evaluator_names,
            actor=actor,
        )

    def enqueue_run_job(
        self,
        run_spec: RunSpec,
        *,
        runtime_name: str,
        evaluator_names: Sequence[str],
        actor: str = "system",
        idempotency_key: str | None = None,
        max_attempts: int = 1,
        timeout_seconds: int | None = None,
    ) -> dict:
        return self.app.enqueue_run_job(
            run_spec,
            runtime_name=runtime_name,
            evaluator_names=evaluator_names,
            actor=actor,
            idempotency_key=idempotency_key,
            max_attempts=max_attempts,
            timeout_seconds=timeout_seconds,
        )

    def process_next_run_job(self) -> dict:
        return self.app.process_next_run_job()

    def compare(self, baseline: Scorecard, candidate: Scorecard) -> ComparisonResult:
        return self.app.compare_scorecards(baseline, candidate)

    def list_runs(self) -> list[dict]:
        return self.app.list_runs()

    def get_run_detail(self, run_id: str) -> dict:
        return self.app.get_run_detail(run_id)

    def submit_feedback(self, feedback: FeedbackRecord) -> FeedbackRecord:
        return self.app.submit_feedback(feedback)

    def ingest_production_trace(self, ingest: ProductionTraceIngest) -> dict:
        return self.app.ingest_production_trace(ingest)

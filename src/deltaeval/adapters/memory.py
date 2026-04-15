"""In-memory adapters for local execution and tests."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, Iterable

from deltaeval.domain.ports import (
    ArtifactStorePort,
    AnalyticsStorePort,
    AuditPort,
    AuthzPort,
    DatasetStorePort,
    FeedbackPort,
    PolicyPort,
    RegistryPort,
    RunJobStorePort,
    RunStorePort,
    TraceStorePort,
)
from deltaeval.domain.schemas import (
    ArtifactRecord,
    DatasetSpec,
    FailureMode,
    FeedbackRecord,
    MetricResult,
    ReleaseDecisionRecord,
    ReleaseGate,
    RunJobRecord,
    RunRecord,
    Scorecard,
    TraceSpan,
)


class InMemoryTraceStore(TraceStorePort):
    def __init__(self) -> None:
        self._spans: dict[str, list[TraceSpan]] = defaultdict(list)

    def save_spans(self, spans) -> None:
        for span in spans:
            self._spans[span.run_id].append(span)

    def get_spans(self, run_id: str) -> list[TraceSpan]:
        return list(self._spans.get(run_id, []))


class InMemoryDatasetStore(DatasetStorePort):
    def __init__(self) -> None:
        self._datasets: dict[str, DatasetSpec] = {}

    def save_dataset(self, dataset: DatasetSpec) -> None:
        self._datasets[dataset.name] = dataset

    def get_dataset(self, name: str) -> DatasetSpec:
        return self._datasets[name]

    def list_datasets(self) -> list[DatasetSpec]:
        return list(self._datasets.values())


class InMemoryRunStore(RunStorePort):
    def __init__(self) -> None:
        self._runs: dict[str, RunRecord] = {}

    def create_run(self, run: RunRecord) -> RunRecord:
        self._runs[run.id] = run
        return run

    def update_run(self, run: RunRecord) -> RunRecord:
        self._runs[run.id] = run
        return run

    def get_run(self, run_id: str) -> RunRecord:
        return self._runs[run_id]

    def list_runs(self) -> list[RunRecord]:
        return list(self._runs.values())


class InMemoryRunJobStore(RunJobStorePort):
    def __init__(self) -> None:
        self._jobs: dict[str, RunJobRecord] = {}

    def create_job(self, job: RunJobRecord) -> RunJobRecord:
        if job.idempotency_key and self.get_job_by_idempotency_key(job.idempotency_key) is not None:
            raise ValueError(f"Run job idempotency key already exists: {job.idempotency_key}")
        self._jobs[job.id] = job
        return job

    def update_job(self, job: RunJobRecord) -> RunJobRecord:
        self._jobs[job.id] = job
        return job

    def get_job(self, job_id: str) -> RunJobRecord:
        return self._jobs[job_id]

    def get_job_by_idempotency_key(self, idempotency_key: str) -> RunJobRecord | None:
        for job in self._jobs.values():
            if job.idempotency_key == idempotency_key:
                return job
        return None

    def list_jobs(self, status: str | None = None) -> list[RunJobRecord]:
        jobs = list(self._jobs.values())
        if status is not None:
            jobs = [job for job in jobs if job.status == status]
        return sorted(jobs, key=lambda job: (job.created_at, job.id))

    def claim_next_queued(self, *, lease_seconds: int = 300) -> RunJobRecord | None:
        queued = self.list_jobs(status="queued")
        if not queued:
            return None
        job = queued[0]
        job.status = "running"
        job.attempts += 1
        now = datetime.now(UTC)
        job.started_at = now
        job.claimed_at = now
        job.heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        job.ended_at = None
        self.update_job(job)
        return job

    def heartbeat_job(self, job_id: str, *, lease_seconds: int = 300) -> RunJobRecord:
        job = self.get_job(job_id)
        now = datetime.now(UTC)
        job.heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        return self.update_job(job)

    def request_cancel(self, job_id: str, *, requested_at: datetime | None = None) -> RunJobRecord:
        job = self.get_job(job_id)
        job.cancel_requested_at = requested_at or datetime.now(UTC)
        return self.update_job(job)

    def recover_stale_running_jobs(self, *, now: datetime | None = None) -> list[RunJobRecord]:
        current = now or datetime.now(UTC)
        recovered = []
        for job in self.list_jobs(status="running"):
            stale = job.lease_expires_at is not None and job.lease_expires_at <= current
            timed_out = job.timeout_seconds is not None and job.claimed_at is not None and job.claimed_at + timedelta(seconds=job.timeout_seconds) <= current
            if not stale and not timed_out:
                continue
            job.last_error = "Run job lease expired." if stale else "Run job timed out."
            job.ended_at = current
            if job.attempts < job.max_attempts:
                job.status = "queued"
                job.ended_at = None
                job.claimed_at = None
                job.heartbeat_at = None
                job.lease_expires_at = None
            else:
                job.status = "failed"
            recovered.append(self.update_job(job))
        return recovered


class InMemoryArtifactStore(ArtifactStorePort):
    def __init__(self) -> None:
        self._artifacts: dict[str, list[ArtifactRecord]] = defaultdict(list)

    def save_artifact(self, artifact: ArtifactRecord) -> ArtifactRecord:
        self._artifacts[artifact.run_id].append(artifact)
        return artifact

    def list_artifacts(self, run_id: str) -> list[ArtifactRecord]:
        return list(self._artifacts.get(run_id, []))


class InMemoryFeedbackStore(FeedbackPort):
    def __init__(self) -> None:
        self._feedback: dict[str, list[FeedbackRecord]] = defaultdict(list)

    def add_feedback(self, feedback: FeedbackRecord) -> FeedbackRecord:
        self._feedback[feedback.run_id].append(feedback)
        return feedback

    def list_feedback(self, run_id: str) -> list[FeedbackRecord]:
        return list(self._feedback.get(run_id, []))


class InMemoryAnalyticsStore(AnalyticsStorePort):
    def __init__(self) -> None:
        self._metric_rows: list[tuple[str, str, MetricResult]] = []
        self._failure_rows: list[tuple[str, str, FailureMode]] = []
        self._release_decisions: dict[str, ReleaseDecisionRecord] = {}

    def save_metric_results(self, run_id: str, scorecard_id: str, metrics) -> None:
        self._metric_rows = [row for row in self._metric_rows if not (row[0] == run_id and row[1] == scorecard_id)]
        self._metric_rows.extend((run_id, scorecard_id, metric) for metric in metrics)

    def save_failure_modes(self, run_id: str, scorecard_id: str, failures) -> None:
        self._failure_rows = [row for row in self._failure_rows if not (row[0] == run_id and row[1] == scorecard_id)]
        self._failure_rows.extend((run_id, scorecard_id, failure) for failure in failures)

    def list_metric_results(
        self,
        *,
        run_id: str | None = None,
        scorecard_id: str | None = None,
        metric_name: str | None = None,
        severity: str | None = None,
        passed: bool | None = None,
    ) -> list[MetricResult]:
        metrics = []
        for row_run_id, row_scorecard_id, metric in self._metric_rows:
            if run_id is not None and row_run_id != run_id:
                continue
            if scorecard_id is not None and row_scorecard_id != scorecard_id:
                continue
            if metric_name is not None and metric.metric_name != metric_name:
                continue
            if severity is not None and metric.severity != severity:
                continue
            if passed is not None and metric.passed is not passed:
                continue
            metrics.append(metric)
        return sorted(metrics, key=lambda item: (item.metric_name, item.example_id or "", item.id))

    def list_failure_modes(
        self,
        *,
        run_id: str | None = None,
        scorecard_id: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        metric_name: str | None = None,
    ) -> list[FailureMode]:
        failures = []
        for row_run_id, row_scorecard_id, failure in self._failure_rows:
            if run_id is not None and row_run_id != run_id:
                continue
            if scorecard_id is not None and row_scorecard_id != scorecard_id:
                continue
            if category is not None and failure.category != category:
                continue
            if severity is not None and failure.severity != severity:
                continue
            if metric_name is not None and failure.metric_name != metric_name:
                continue
            failures.append(failure)
        return sorted(failures, key=lambda item: (item.category or "", item.metric_name or "", item.id))

    def create_release_decision(self, decision: ReleaseDecisionRecord) -> ReleaseDecisionRecord:
        self._release_decisions[decision.id] = decision
        return decision

    def get_release_decision(self, decision_id: str) -> ReleaseDecisionRecord:
        return self._release_decisions[decision_id]

    def list_release_decisions(self, *, run_id: str | None = None, decision: str | None = None) -> list[ReleaseDecisionRecord]:
        decisions = []
        for item in self._release_decisions.values():
            if run_id is not None and item.run_id != run_id:
                continue
            if decision is not None and item.decision != decision:
                continue
            decisions.append(item)
        return sorted(decisions, key=lambda item: (item.created_at, item.id), reverse=True)


class InMemoryPolicyEngine(PolicyPort):
    def apply_release_gates(self, scorecard: Scorecard, gates: list[ReleaseGate] | tuple[ReleaseGate, ...]) -> dict[str, Any]:
        metric_map = scorecard.summary.get("metrics", {})
        evaluations = []
        for gate in gates:
            score = metric_map.get(gate.metric_name)
            passed = True
            if gate.minimum is not None and (score is None or score < gate.minimum):
                passed = False
            if gate.maximum is not None and (score is None or score > gate.maximum):
                passed = False
            evaluations.append(
                {
                    "gate_id": gate.id,
                    "metric_name": gate.metric_name,
                    "score": score,
                    "passed": passed,
                    "severity": gate.severity,
                }
            )
        return {
            "passed": all(item["passed"] for item in evaluations) if evaluations else True,
            "evaluations": evaluations,
        }


class InMemoryAuthzService(AuthzPort):
    def authorize(self, actor: str, action: str, resource: str) -> bool:
        return True


class InMemoryAuditSink(AuditPort):
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def record(self, actor: str, action: str, resource: str, metadata: dict[str, Any] | None = None) -> None:
        self.events.append(
            {
                "actor": actor,
                "action": action,
                "resource": resource,
                "metadata": metadata or {},
            }
        )


class InMemoryRegistry(RegistryPort):
    def __init__(self) -> None:
        self._values: dict[str, dict[str, Any]] = defaultdict(dict)

    def register(self, kind: str, name: str, value: Any) -> None:
        self._values[kind][name] = value

    def get(self, kind: str, name: str) -> Any:
        return self._values[kind][name]

    def list(self, kind: str) -> Iterable[str]:
        return tuple(self._values[kind].keys())

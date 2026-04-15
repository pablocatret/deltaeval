"""Stable ports for the framework core."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Iterable, Sequence

from deltaeval.domain.schemas import (
    ArtifactRecord,
    ComparisonReport,
    DatasetExample,
    DatasetSpec,
    FeedbackRecord,
    FailureMode,
    JudgeDecision,
    MetricResult,
    ReleaseDecisionRecord,
    ReleaseGate,
    RunJobRecord,
    RunRecord,
    RunSpec,
    Scorecard,
    TraceSpan,
)
from typing import Callable


class ModelProviderPort(ABC):
    @abstractmethod
    def chat(self, messages: Sequence[dict[str, Any]], **kwargs: Any) -> dict[str, Any]: ...

    @abstractmethod
    def complete(self, prompt: str, **kwargs: Any) -> str: ...

    @abstractmethod
    def embed(self, texts: Sequence[str], **kwargs: Any) -> list[list[float]]: ...

    @abstractmethod
    def rerank(self, query: str, documents: Sequence[str], **kwargs: Any) -> list[float]: ...

    @abstractmethod
    def structured_output(self, prompt: str, schema: dict[str, Any], **kwargs: Any) -> dict[str, Any]: ...

    @abstractmethod
    def tool_call(self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]], **kwargs: Any) -> dict[str, Any]: ...


class RetrieverPort(ABC):
    @abstractmethod
    def search(self, query: str, top_k: int = 5, **kwargs: Any) -> list[dict[str, Any]]: ...

    @abstractmethod
    def fetch_evidence(self, document_ids: Sequence[str], **kwargs: Any) -> list[dict[str, Any]]: ...

    @abstractmethod
    def filter_by_metadata(self, query: str, filters: dict[str, Any], **kwargs: Any) -> list[dict[str, Any]]: ...

    @abstractmethod
    def hybrid_search(self, query: str, top_k: int = 5, **kwargs: Any) -> list[dict[str, Any]]: ...

    @abstractmethod
    def rerank(self, query: str, candidates: Sequence[dict[str, Any]], **kwargs: Any) -> list[dict[str, Any]]: ...


class AgentRuntimePort(ABC):
    @abstractmethod
    def execute_episode(self, payload: dict[str, Any], **kwargs: Any) -> dict[str, Any]: ...

    @abstractmethod
    def snapshot_memory(self) -> dict[str, Any]: ...

    @abstractmethod
    def transition_state(self, current_state: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]: ...


class EvaluatorPort(ABC):
    name: str

    @abstractmethod
    def evaluate(
        self,
        *,
        example: DatasetExample,
        prediction: dict[str, Any],
        trace: Sequence[TraceSpan],
        run_spec: RunSpec,
    ) -> list[MetricResult]: ...


class JudgePort(ABC):
    @abstractmethod
    def judge(
        self,
        *,
        example: DatasetExample,
        prediction: dict[str, Any],
        rubric: dict[str, Any] | None = None,
    ) -> JudgeDecision: ...


class TraceStorePort(ABC):
    @abstractmethod
    def save_spans(self, spans: Sequence[TraceSpan]) -> None: ...

    @abstractmethod
    def get_spans(self, run_id: str) -> list[TraceSpan]: ...


class DatasetStorePort(ABC):
    @abstractmethod
    def save_dataset(self, dataset: DatasetSpec) -> None: ...

    @abstractmethod
    def get_dataset(self, name: str) -> DatasetSpec: ...

    @abstractmethod
    def list_datasets(self) -> list[DatasetSpec]: ...


class RunStorePort(ABC):
    @abstractmethod
    def create_run(self, run: RunRecord) -> RunRecord: ...

    @abstractmethod
    def update_run(self, run: RunRecord) -> RunRecord: ...

    @abstractmethod
    def get_run(self, run_id: str) -> RunRecord: ...

    @abstractmethod
    def list_runs(self) -> list[RunRecord]: ...


class RunJobStorePort(ABC):
    @abstractmethod
    def create_job(self, job: RunJobRecord) -> RunJobRecord: ...

    @abstractmethod
    def update_job(self, job: RunJobRecord) -> RunJobRecord: ...

    @abstractmethod
    def get_job(self, job_id: str) -> RunJobRecord: ...

    @abstractmethod
    def get_job_by_idempotency_key(self, idempotency_key: str) -> RunJobRecord | None: ...

    @abstractmethod
    def list_jobs(self, status: str | None = None) -> list[RunJobRecord]: ...

    @abstractmethod
    def claim_next_queued(self, *, lease_seconds: int = 300) -> RunJobRecord | None: ...

    @abstractmethod
    def heartbeat_job(self, job_id: str, *, lease_seconds: int = 300) -> RunJobRecord: ...

    @abstractmethod
    def request_cancel(self, job_id: str, *, requested_at: datetime | None = None) -> RunJobRecord: ...

    @abstractmethod
    def recover_stale_running_jobs(self, *, now: datetime | None = None) -> list[RunJobRecord]: ...


class ArtifactStorePort(ABC):
    @abstractmethod
    def save_artifact(self, artifact: ArtifactRecord) -> ArtifactRecord: ...

    @abstractmethod
    def list_artifacts(self, run_id: str) -> list[ArtifactRecord]: ...


class FeedbackPort(ABC):
    @abstractmethod
    def add_feedback(self, feedback: FeedbackRecord) -> FeedbackRecord: ...

    @abstractmethod
    def list_feedback(self, run_id: str) -> list[FeedbackRecord]: ...


class AnalyticsStorePort(ABC):
    @abstractmethod
    def save_metric_results(self, run_id: str, scorecard_id: str, metrics: Sequence[MetricResult]) -> None: ...

    @abstractmethod
    def save_failure_modes(self, run_id: str, scorecard_id: str, failures: Sequence[FailureMode]) -> None: ...

    @abstractmethod
    def list_metric_results(
        self,
        *,
        run_id: str | None = None,
        scorecard_id: str | None = None,
        metric_name: str | None = None,
        severity: str | None = None,
        passed: bool | None = None,
    ) -> list[MetricResult]: ...

    @abstractmethod
    def list_failure_modes(
        self,
        *,
        run_id: str | None = None,
        scorecard_id: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        metric_name: str | None = None,
    ) -> list[FailureMode]: ...

    @abstractmethod
    def create_release_decision(self, decision: ReleaseDecisionRecord) -> ReleaseDecisionRecord: ...

    @abstractmethod
    def get_release_decision(self, decision_id: str) -> ReleaseDecisionRecord: ...

    @abstractmethod
    def list_release_decisions(
        self,
        *,
        run_id: str | None = None,
        decision: str | None = None,
    ) -> list[ReleaseDecisionRecord]: ...


class PolicyPort(ABC):
    @abstractmethod
    def apply_release_gates(self, scorecard: Scorecard, gates: Sequence[ReleaseGate]) -> dict[str, Any]: ...


class AuthzPort(ABC):
    @abstractmethod
    def authorize(self, actor: str, action: str, resource: str) -> bool: ...


class AuditPort(ABC):
    @abstractmethod
    def record(self, actor: str, action: str, resource: str, metadata: dict[str, Any] | None = None) -> None: ...


class RegistryPort(ABC):
    @abstractmethod
    def register(self, kind: str, name: str, value: Any) -> None: ...

    @abstractmethod
    def get(self, kind: str, name: str) -> Any: ...

    @abstractmethod
    def list(self, kind: str) -> Iterable[str]: ...


class ComparisonPort(ABC):
    @abstractmethod
    def compare(self, baseline: Scorecard, candidate: Scorecard) -> ComparisonReport: ...


class ExecutionBackendPort(ABC):
    @abstractmethod
    def create_executor(self, runtime_name: str, registry: RegistryPort) -> Callable[[dict[str, Any]], dict[str, Any]]: ...

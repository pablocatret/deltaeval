"""Pydantic API models with a lightweight fallback for test environments."""

from __future__ import annotations

from typing import Any

try:
    from pydantic import BaseModel, Field, ValidationError
except Exception:  # pragma: no cover - fallback when pydantic is unavailable
    _MISSING = object()

    class ValidationError(ValueError):
        pass

    class _FieldInfo:
        def __init__(self, default: Any = _MISSING, default_factory: Any = _MISSING) -> None:
            self.default = default
            self.default_factory = default_factory

    def Field(default: Any = _MISSING, default_factory: Any = _MISSING):
        return _FieldInfo(default=default, default_factory=default_factory)

    class BaseModel:
        def __init__(self, **kwargs: Any) -> None:
            annotations: dict[str, Any] = {}
            for cls in reversed(self.__class__.mro()):
                annotations.update(getattr(cls, "__annotations__", {}))
            for name in annotations:
                default = getattr(self.__class__, name, _MISSING)
                if name in kwargs:
                    value = kwargs.pop(name)
                elif isinstance(default, _FieldInfo) and default.default_factory is not _MISSING:
                    value = default.default_factory()
                elif isinstance(default, _FieldInfo) and default.default is not _MISSING:
                    value = default.default
                elif default is not _MISSING:
                    value = default
                else:
                    raise ValidationError(f"Missing required field: {name}")
                setattr(self, name, value)
            for key, value in kwargs.items():
                setattr(self, key, value)

        def model_dump(self) -> dict[str, Any]:
            return dict(self.__dict__)


class DatasetExampleInputModel(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict)
    expected_output: dict[str, Any] = Field(default_factory=dict)
    labels: dict[str, Any] = Field(default_factory=dict)
    split: str = "train"


class DatasetCreateRequest(BaseModel):
    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    examples: list[DatasetExampleInputModel] = Field(default_factory=list)
    source_provenance: dict[str, Any] = Field(default_factory=dict)
    dataset_kind: str = "source"
    version_label: str | None = None
    parent_dataset_id: str | None = None


class TaskSpecInputModel(BaseModel):
    name: str
    description: str = ""
    input_keys: list[str] = Field(default_factory=list)
    output_keys: list[str] = Field(default_factory=list)
    constraints: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class ReleaseGateInputModel(BaseModel):
    metric_name: str
    minimum: float | None = None
    maximum: float | None = None
    severity: str = "high"
    description: str = ""


class RunSubmissionRequest(BaseModel):
    name: str
    dataset_name: str
    task: TaskSpecInputModel
    evaluator_names: list[str] = Field(default_factory=list)
    runtime_name: str
    environment: str = "dev"
    seed: int | None = 42
    model_versions: dict[str, str] = Field(default_factory=dict)
    input_overrides: dict[str, Any] = Field(default_factory=dict)
    thresholds: dict[str, float] = Field(default_factory=dict)
    release_gates: list[ReleaseGateInputModel] = Field(default_factory=list)


class RunJobSubmissionRequest(BaseModel):
    name: str
    dataset_name: str
    task: TaskSpecInputModel
    evaluator_names: list[str] = Field(default_factory=list)
    runtime_name: str
    environment: str = "dev"
    seed: int | None = 42
    model_versions: dict[str, str] = Field(default_factory=dict)
    input_overrides: dict[str, Any] = Field(default_factory=dict)
    thresholds: dict[str, float] = Field(default_factory=dict)
    release_gates: list[ReleaseGateInputModel] = Field(default_factory=list)
    actor: str = "system"
    idempotency_key: str | None = None
    max_attempts: int = 1
    timeout_seconds: int | None = None


class ProductionTraceSpanInput(BaseModel):
    run_id: str
    parent_span_id: str | None = None
    name: str
    kind: str
    started_at: str | None = None
    ended_at: str | None = None
    status: str = "completed"
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_payload: dict[str, Any] = Field(default_factory=dict)
    events: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    state_transitions: list[dict[str, Any]] = Field(default_factory=list)
    retrieval_hits: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    cost: float = 0.0
    tokens: int = 0


class ProductionTraceIngestRequest(BaseModel):
    source: str
    environment: str = "prod"
    trace: list[ProductionTraceSpanInput]
    annotations: dict[str, Any] = Field(default_factory=dict)


class MaterializeDatasetRequest(BaseModel):
    source_trace_ids: list[str]
    name: str
    parent_dataset_id: str | None = None


class RagGoldDatasetRequest(BaseModel):
    run_id: str
    name: str
    include_attributed_only: bool = False
    min_score: float = 0.0
    parent_dataset_id: str | None = None


class ReplayRequest(BaseModel):
    baseline_run_id: str
    run_spec_name: str
    runtime_name: str
    evaluator_names: list[str] = Field(default_factory=list)


class ComparisonRequest(BaseModel):
    baseline_run_id: str
    candidate_run_id: str


class FeedbackRequest(BaseModel):
    run_id: str
    label: str
    notes: str = ""
    severity: str = "medium"
    span_id: str | None = None
    example_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    gold_override: dict[str, Any] = Field(default_factory=dict)


class ReleaseDecisionRequest(BaseModel):
    run_id: str
    decision: str
    scorecard_id: str | None = None
    policy_version: str = "v1"
    reviewer: str | None = None
    notes: str = ""
    override_reason: str = ""


class RuntimePresetRequest(BaseModel):
    name: str
    mode: str = "static"
    payload: dict[str, Any] = Field(default_factory=dict)
    mappings: list[dict[str, Any]] = Field(default_factory=list)
    fallback: dict[str, Any] = Field(default_factory=dict)
    input_key: str = "question"
    answer_key: str = "answer"


class EvaluatorRegistrationRequest(BaseModel):
    name: str


class EvaluatorSummaryModel(BaseModel):
    name: str
    capability_type: str = "evaluator"
    label: str = ""
    description: str = ""


class RuntimePresetSummaryModel(BaseModel):
    name: str
    capability_type: str = "runtime_preset"
    mode: str = "static"
    label: str = ""
    description: str = ""


class ErrorResponseModel(BaseModel):
    code: str
    message: str


class PageMetaModel(BaseModel):
    limit: int
    offset: int
    total: int
    next_offset: int | None = None


class PaginatedResponseModel(BaseModel):
    items: list[dict[str, Any]]
    page: PageMetaModel


class ScorecardDetailModel(BaseModel):
    id: str
    run_id: str
    global_score: float
    metric_results: list[dict[str, Any]] = Field(default_factory=list)
    failures: list[dict[str, Any]] = Field(default_factory=list)
    judge_decisions: list[dict[str, Any]] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


class RunSummaryModel(BaseModel):
    id: str
    name: str
    status: str
    dataset_name: str
    summary: dict[str, Any] = Field(default_factory=dict)
    artifact_count: int = 0
    trace_count: int = 0
    failure_count: int = 0
    gate_passed: bool | None = None
    global_score: float | None = None


class RunJobModel(BaseModel):
    id: str
    run_id: str
    run_spec_name: str
    runtime_name: str
    evaluator_names: list[str]
    actor: str = "system"
    status: str
    attempts: int = 0
    max_attempts: int = 1
    idempotency_key: str | None = None
    last_error: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    claimed_at: str | None = None
    heartbeat_at: str | None = None
    timeout_seconds: int | None = None
    lease_expires_at: str | None = None
    cancel_requested_at: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)


class RunJobProcessResultModel(BaseModel):
    processed: bool
    job: dict[str, Any] | None = None
    run: dict[str, Any] | None = None
    scorecard: dict[str, Any] | None = None
    gate_report: dict[str, Any] | None = None
    error: str | None = None


class RunJobRecoverResultModel(BaseModel):
    recovered: int
    jobs: list[dict[str, Any]] = Field(default_factory=list)


class ReleaseDecisionModel(BaseModel):
    id: str
    run_id: str
    scorecard_id: str | None = None
    decision: str
    policy_version: str = "v1"
    reviewer: str = "system"
    notes: str = ""
    override_reason: str = ""
    gate_passed: bool | None = None
    gate_report: dict[str, Any] = Field(default_factory=dict)
    created_at: str | None = None


class RunDetailModel(BaseModel):
    run: dict[str, Any]
    traces: list[dict[str, Any]]
    artifacts: list[dict[str, Any]]
    feedback: list[dict[str, Any]]
    scorecard: dict[str, Any] | None = None


class V1RunDetailModel(RunDetailModel):
    links: dict[str, str] = Field(default_factory=dict)


class ComparisonReportModel(BaseModel):
    id: str
    baseline_run_id: str
    candidate_run_id: str
    deltas: list[dict[str, Any]] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


class TraceTreeModel(BaseModel):
    run_id: str
    spans: list[dict[str, Any]]


class DatasetDetailModel(BaseModel):
    dataset: dict[str, Any]
    stats: dict[str, Any]


class FailureClusterModel(BaseModel):
    category: str
    count: int
    run_ids: list[str]
    metrics: list[str]
    example_ids: list[str]


class ReleaseControlRowModel(BaseModel):
    run_id: str
    run_name: str
    dataset_name: str
    gate_passed: bool | None = None
    gate_status: str = "pending"
    global_score: float | None = None
    failure_count: int = 0
    gates: list[dict[str, Any]] = Field(default_factory=list)
    latest_decision: dict[str, Any] | None = None

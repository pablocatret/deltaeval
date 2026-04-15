"""Canonical schemas for framework specs and runtime outputs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from deltaeval.domain.base import VersionedEntity, new_id

Severity = Literal["low", "medium", "high", "critical"]
RunStatus = Literal["pending", "queued", "running", "completed", "failed", "cancelled"]
RunJobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
ReleaseDecision = Literal["approved", "blocked", "override"]
SpanKind = Literal["run", "step", "model", "retrieval", "tool", "judge", "metric"]


def utc_timestamp() -> datetime:
    return datetime.now(UTC)


def _init_entity(entity: VersionedEntity, kwargs: dict[str, Any], prefix: str) -> None:
    VersionedEntity.__init__(entity, id=kwargs.pop("id", new_id(prefix)), **kwargs)


@dataclass(slots=True, init=False)
class TaskSpec(VersionedEntity):
    name: str
    description: str
    input_keys: tuple[str, ...]
    output_keys: tuple[str, ...]
    constraints: dict[str, Any]
    tags: tuple[str, ...]

    def __init__(
        self,
        name: str,
        description: str = "",
        input_keys: tuple[str, ...] = (),
        output_keys: tuple[str, ...] = (),
        constraints: dict[str, Any] | None = None,
        tags: tuple[str, ...] = (),
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "task")
        self.name = name
        self.description = description
        self.input_keys = input_keys
        self.output_keys = output_keys
        self.constraints = constraints or {}
        self.tags = tags


@dataclass(slots=True, init=False)
class PipelineStepSpec(VersionedEntity):
    name: str
    kind: str
    config: dict[str, Any]
    dependencies: tuple[str, ...]

    def __init__(
        self,
        name: str,
        kind: str,
        config: dict[str, Any] | None = None,
        dependencies: tuple[str, ...] = (),
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "step")
        self.name = name
        self.kind = kind
        self.config = config or {}
        self.dependencies = dependencies


@dataclass(slots=True, init=False)
class PipelineSpec(VersionedEntity):
    name: str
    steps: tuple[PipelineStepSpec, ...]
    graph: dict[str, tuple[str, ...]]
    defaults: dict[str, Any]

    def __init__(
        self,
        name: str,
        steps: tuple[PipelineStepSpec, ...] = (),
        graph: dict[str, tuple[str, ...]] | None = None,
        defaults: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "pipeline")
        self.name = name
        self.steps = steps
        self.graph = graph or {}
        self.defaults = defaults or {}


@dataclass(slots=True, init=False)
class AgentToolSpec(VersionedEntity):
    name: str
    description: str
    requires_confirmation: bool
    input_schema: dict[str, Any]

    def __init__(
        self,
        name: str,
        description: str = "",
        requires_confirmation: bool = False,
        input_schema: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "tool")
        self.name = name
        self.description = description
        self.requires_confirmation = requires_confirmation
        self.input_schema = input_schema or {}


@dataclass(slots=True, init=False)
class AgentSpec(VersionedEntity):
    name: str
    planner: str
    executor: str
    tools: tuple[AgentToolSpec, ...]
    memory_policy: dict[str, Any]
    stop_conditions: dict[str, Any]

    def __init__(
        self,
        name: str,
        planner: str = "default",
        executor: str = "default",
        tools: tuple[AgentToolSpec, ...] = (),
        memory_policy: dict[str, Any] | None = None,
        stop_conditions: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "agent")
        self.name = name
        self.planner = planner
        self.executor = executor
        self.tools = tools
        self.memory_policy = memory_policy or {}
        self.stop_conditions = stop_conditions or {}


@dataclass(slots=True, init=False)
class DatasetExample(VersionedEntity):
    input: dict[str, Any]
    expected_output: dict[str, Any]
    labels: dict[str, Any]
    split: str

    def __init__(
        self,
        input: dict[str, Any],
        expected_output: dict[str, Any],
        labels: dict[str, Any] | None = None,
        split: str = "train",
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "example")
        self.input = input
        self.expected_output = expected_output
        self.labels = labels or {}
        self.split = split


@dataclass(slots=True, init=False)
class DatasetSpec(VersionedEntity):
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    examples: list[DatasetExample]
    source_provenance: dict[str, Any]
    dataset_kind: str
    version_label: str | None
    parent_dataset_id: str | None

    def __init__(
        self,
        name: str,
        description: str = "",
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        examples: list[DatasetExample] | None = None,
        source_provenance: dict[str, Any] | None = None,
        dataset_kind: str = "source",
        version_label: str | None = None,
        parent_dataset_id: str | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "dataset")
        self.name = name
        self.description = description
        self.input_schema = input_schema or {}
        self.output_schema = output_schema or {}
        self.examples = examples or []
        self.source_provenance = source_provenance or {}
        self.dataset_kind = dataset_kind
        self.version_label = version_label
        self.parent_dataset_id = parent_dataset_id


@dataclass(slots=True, init=False)
class ReleaseGate(VersionedEntity):
    metric_name: str
    minimum: float | None
    maximum: float | None
    severity: Severity
    description: str

    def __init__(
        self,
        metric_name: str,
        minimum: float | None = None,
        maximum: float | None = None,
        severity: Severity = "high",
        description: str = "",
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "gate")
        self.metric_name = metric_name
        self.minimum = minimum
        self.maximum = maximum
        self.severity = severity
        self.description = description


@dataclass(slots=True, init=False)
class EvalSpec(VersionedEntity):
    evaluators: tuple[str, ...]
    aggregation: dict[str, Any]
    judge_config: dict[str, Any]
    thresholds: dict[str, float]
    release_gates: tuple[ReleaseGate, ...]

    def __init__(
        self,
        evaluators: tuple[str, ...],
        aggregation: dict[str, Any] | None = None,
        judge_config: dict[str, Any] | None = None,
        thresholds: dict[str, float] | None = None,
        release_gates: tuple[ReleaseGate, ...] = (),
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "eval")
        self.evaluators = evaluators
        self.aggregation = aggregation or {"method": "mean"}
        self.judge_config = judge_config or {}
        self.thresholds = thresholds or {}
        self.release_gates = release_gates


@dataclass(slots=True, init=False)
class RunSpec(VersionedEntity):
    name: str
    task: TaskSpec
    dataset_name: str
    pipeline: PipelineSpec | None
    agent: AgentSpec | None
    eval_spec: EvalSpec
    environment: str
    seed: int | None
    model_versions: dict[str, str]
    input_overrides: dict[str, Any]

    def __init__(
        self,
        name: str,
        task: TaskSpec,
        dataset_name: str,
        eval_spec: EvalSpec,
        pipeline: PipelineSpec | None = None,
        agent: AgentSpec | None = None,
        environment: str = "dev",
        seed: int | None = 42,
        model_versions: dict[str, str] | None = None,
        input_overrides: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "run_spec")
        self.name = name
        self.task = task
        self.dataset_name = dataset_name
        self.pipeline = pipeline
        self.agent = agent
        self.eval_spec = eval_spec
        self.environment = environment
        self.seed = seed
        self.model_versions = model_versions or {}
        self.input_overrides = input_overrides or {}


@dataclass(slots=True, init=False)
class ToolCall(VersionedEntity):
    tool_name: str
    arguments: dict[str, Any]
    output: dict[str, Any]
    latency_ms: float
    success: bool

    def __init__(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        latency_ms: float = 0.0,
        success: bool = True,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "tool_call")
        self.tool_name = tool_name
        self.arguments = arguments or {}
        self.output = output or {}
        self.latency_ms = latency_ms
        self.success = success


@dataclass(slots=True, init=False)
class AgentStateTransition(VersionedEntity):
    from_state: str
    to_state: str
    action: str
    reason: str
    success: bool

    def __init__(
        self,
        from_state: str,
        to_state: str,
        action: str = "",
        reason: str = "",
        success: bool = True,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "state_transition")
        self.from_state = from_state
        self.to_state = to_state
        self.action = action
        self.reason = reason
        self.success = success


@dataclass(slots=True, init=False)
class RetrievalHit(VersionedEntity):
    document_id: str
    chunk_id: str
    text: str
    score: float
    rank: int
    metadata_filters: dict[str, Any]
    attributed: bool

    def __init__(
        self,
        document_id: str,
        chunk_id: str,
        text: str,
        score: float,
        rank: int,
        metadata_filters: dict[str, Any] | None = None,
        attributed: bool = False,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "hit")
        self.document_id = document_id
        self.chunk_id = chunk_id
        self.text = text
        self.score = score
        self.rank = rank
        self.metadata_filters = metadata_filters or {}
        self.attributed = attributed


@dataclass(slots=True, init=False)
class TraceSpan(VersionedEntity):
    run_id: str
    parent_span_id: str | None
    name: str
    kind: SpanKind
    started_at: datetime
    ended_at: datetime | None
    status: str
    input_payload: dict[str, Any]
    output_payload: dict[str, Any]
    events: list[dict[str, Any]]
    tool_calls: list[ToolCall]
    state_transitions: list[AgentStateTransition]
    retrieval_hits: list[RetrievalHit]
    cost: float
    tokens: int

    def __init__(
        self,
        run_id: str,
        name: str,
        kind: SpanKind,
        parent_span_id: str | None = None,
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
        status: str = "completed",
        input_payload: dict[str, Any] | None = None,
        output_payload: dict[str, Any] | None = None,
        events: list[dict[str, Any]] | None = None,
        tool_calls: list[ToolCall] | None = None,
        state_transitions: list[AgentStateTransition] | None = None,
        retrieval_hits: list[RetrievalHit] | None = None,
        cost: float = 0.0,
        tokens: int = 0,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "span")
        self.run_id = run_id
        self.parent_span_id = parent_span_id
        self.name = name
        self.kind = kind
        self.started_at = started_at or utc_timestamp()
        self.ended_at = ended_at
        self.status = status
        self.input_payload = input_payload or {}
        self.output_payload = output_payload or {}
        self.events = events or []
        self.tool_calls = tool_calls or []
        self.state_transitions = state_transitions or []
        self.retrieval_hits = retrieval_hits or []
        self.cost = cost
        self.tokens = tokens


@dataclass(slots=True, init=False)
class JudgeDecision(VersionedEntity):
    judge_name: str
    score: float
    verdict: str
    reasoning: str
    evidence: list[str]

    def __init__(
        self,
        judge_name: str,
        score: float,
        verdict: str,
        reasoning: str,
        evidence: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "judge")
        self.judge_name = judge_name
        self.score = score
        self.verdict = verdict
        self.reasoning = reasoning
        self.evidence = evidence or []


@dataclass(slots=True, init=False)
class MetricResult(VersionedEntity):
    metric_name: str
    score: float
    passed: bool
    details: dict[str, Any]
    example_id: str | None
    severity: Severity

    def __init__(
        self,
        metric_name: str,
        score: float,
        passed: bool = True,
        details: dict[str, Any] | None = None,
        example_id: str | None = None,
        severity: Severity = "medium",
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "metric")
        self.metric_name = metric_name
        self.score = score
        self.passed = passed
        self.details = details or {}
        self.example_id = example_id
        self.severity = severity


@dataclass(slots=True, init=False)
class FailureMode(VersionedEntity):
    name: str
    description: str
    severity: Severity
    example_ids: tuple[str, ...]
    span_ids: tuple[str, ...]
    evidence: list[dict[str, Any]]
    probable_cause: str
    recommended_action: str
    metric_source: str | None
    metric_name: str | None
    category: str | None

    def __init__(
        self,
        name: str,
        description: str,
        severity: Severity = "medium",
        example_ids: tuple[str, ...] = (),
        span_ids: tuple[str, ...] = (),
        evidence: list[dict[str, Any]] | None = None,
        probable_cause: str = "",
        recommended_action: str = "",
        metric_source: str | None = None,
        metric_name: str | None = None,
        category: str | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "failure")
        self.name = name
        self.description = description
        self.severity = severity
        self.example_ids = example_ids
        self.span_ids = span_ids
        self.evidence = evidence or []
        self.probable_cause = probable_cause
        self.recommended_action = recommended_action
        self.metric_source = metric_source
        self.metric_name = metric_name
        self.category = category


@dataclass(slots=True, init=False)
class ReleaseDecisionRecord(VersionedEntity):
    run_id: str
    scorecard_id: str | None
    decision: ReleaseDecision
    policy_version: str
    reviewer: str
    notes: str
    override_reason: str
    gate_passed: bool | None
    gate_report: dict[str, Any]

    def __init__(
        self,
        run_id: str,
        decision: ReleaseDecision,
        scorecard_id: str | None = None,
        policy_version: str = "v1",
        reviewer: str = "system",
        notes: str = "",
        override_reason: str = "",
        gate_passed: bool | None = None,
        gate_report: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "release_decision")
        self.run_id = run_id
        self.scorecard_id = scorecard_id
        self.decision = decision
        self.policy_version = policy_version
        self.reviewer = reviewer
        self.notes = notes
        self.override_reason = override_reason
        self.gate_passed = gate_passed
        self.gate_report = gate_report or {}


@dataclass(slots=True, init=False)
class Scorecard(VersionedEntity):
    run_id: str
    global_score: float
    metric_results: list[MetricResult]
    failures: list[FailureMode]
    judge_decisions: list[JudgeDecision]
    summary: dict[str, Any]

    def __init__(
        self,
        run_id: str,
        global_score: float,
        metric_results: list[MetricResult] | None = None,
        failures: list[FailureMode] | None = None,
        judge_decisions: list[JudgeDecision] | None = None,
        summary: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "scorecard")
        self.run_id = run_id
        self.global_score = global_score
        self.metric_results = metric_results or []
        self.failures = failures or []
        self.judge_decisions = judge_decisions or []
        self.summary = summary or {}


@dataclass(slots=True, init=False)
class ComparisonDelta(VersionedEntity):
    metric_name: str
    baseline_score: float
    candidate_score: float
    delta: float
    regression: bool

    def __init__(
        self,
        metric_name: str,
        baseline_score: float,
        candidate_score: float,
        delta: float,
        regression: bool,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "delta")
        self.metric_name = metric_name
        self.baseline_score = baseline_score
        self.candidate_score = candidate_score
        self.delta = delta
        self.regression = regression


@dataclass(slots=True, init=False)
class ComparisonReport(VersionedEntity):
    baseline_run_id: str
    candidate_run_id: str
    deltas: list[ComparisonDelta]
    summary: dict[str, Any]

    def __init__(
        self,
        baseline_run_id: str,
        candidate_run_id: str,
        deltas: list[ComparisonDelta] | None = None,
        summary: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "comparison")
        self.baseline_run_id = baseline_run_id
        self.candidate_run_id = candidate_run_id
        self.deltas = deltas or []
        self.summary = summary or {}


@dataclass(slots=True, init=False)
class FeedbackRecord(VersionedEntity):
    run_id: str
    span_id: str | None
    example_id: str | None
    label: str
    notes: str
    severity: Severity
    tags: tuple[str, ...]
    gold_override: dict[str, Any]

    def __init__(
        self,
        run_id: str,
        label: str,
        notes: str = "",
        severity: Severity = "medium",
        span_id: str | None = None,
        example_id: str | None = None,
        tags: tuple[str, ...] = (),
        gold_override: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "feedback")
        self.run_id = run_id
        self.span_id = span_id
        self.example_id = example_id
        self.label = label
        self.notes = notes
        self.severity = severity
        self.tags = tags
        self.gold_override = gold_override or {}


@dataclass(slots=True, init=False)
class ProductionTraceIngest(VersionedEntity):
    source: str
    environment: str
    trace: list[TraceSpan]
    annotations: dict[str, Any]

    def __init__(
        self,
        source: str,
        trace: list[TraceSpan],
        environment: str = "prod",
        annotations: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "prod_trace")
        self.source = source
        self.environment = environment
        self.trace = trace
        self.annotations = annotations or {}


@dataclass(slots=True, init=False)
class RunRecord(VersionedEntity):
    run_spec_id: str
    name: str
    status: RunStatus
    dataset_name: str
    scorecard_id: str | None
    trace_ids: list[str]
    artifact_ids: list[str]
    started_at: datetime | None
    ended_at: datetime | None
    summary: dict[str, Any]

    def __init__(
        self,
        run_spec_id: str,
        name: str,
        dataset_name: str,
        status: RunStatus = "pending",
        scorecard_id: str | None = None,
        trace_ids: list[str] | None = None,
        artifact_ids: list[str] | None = None,
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
        summary: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "run")
        self.run_spec_id = run_spec_id
        self.name = name
        self.dataset_name = dataset_name
        self.status = status
        self.scorecard_id = scorecard_id
        self.trace_ids = trace_ids or []
        self.artifact_ids = artifact_ids or []
        self.started_at = started_at
        self.ended_at = ended_at
        self.summary = summary or {}


@dataclass(slots=True, init=False)
class RunJobRecord(VersionedEntity):
    run_id: str
    run_spec_name: str
    runtime_name: str
    evaluator_names: tuple[str, ...]
    actor: str
    status: RunJobStatus
    attempts: int
    max_attempts: int
    idempotency_key: str | None
    last_error: str | None
    started_at: datetime | None
    ended_at: datetime | None
    claimed_at: datetime | None
    heartbeat_at: datetime | None
    timeout_seconds: int | None
    lease_expires_at: datetime | None
    cancel_requested_at: datetime | None

    def __init__(
        self,
        run_id: str,
        run_spec_name: str,
        runtime_name: str,
        evaluator_names: tuple[str, ...],
        actor: str = "system",
        status: RunJobStatus = "queued",
        attempts: int = 0,
        max_attempts: int = 1,
        idempotency_key: str | None = None,
        last_error: str | None = None,
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
        claimed_at: datetime | None = None,
        heartbeat_at: datetime | None = None,
        timeout_seconds: int | None = None,
        lease_expires_at: datetime | None = None,
        cancel_requested_at: datetime | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "run_job")
        self.run_id = run_id
        self.run_spec_name = run_spec_name
        self.runtime_name = runtime_name
        self.evaluator_names = evaluator_names
        self.actor = actor
        self.status = status
        self.attempts = attempts
        self.max_attempts = max_attempts
        self.idempotency_key = idempotency_key
        self.last_error = last_error
        self.started_at = started_at
        self.ended_at = ended_at
        self.claimed_at = claimed_at
        self.heartbeat_at = heartbeat_at
        self.timeout_seconds = timeout_seconds
        self.lease_expires_at = lease_expires_at
        self.cancel_requested_at = cancel_requested_at


@dataclass(slots=True, init=False)
class ArtifactRecord(VersionedEntity):
    run_id: str
    kind: str
    name: str
    payload: dict[str, Any]

    def __init__(
        self,
        run_id: str,
        kind: str,
        name: str,
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        _init_entity(self, kwargs, "artifact")
        self.run_id = run_id
        self.kind = kind
        self.name = name
        self.payload = payload or {}

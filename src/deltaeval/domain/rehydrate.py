"""Helpers to rebuild domain entities from serialized dictionaries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from deltaeval.domain.base import Lineage
from deltaeval.domain.schemas import (
    AgentStateTransition,
    AgentSpec,
    AgentToolSpec,
    ArtifactRecord,
    ComparisonDelta,
    ComparisonReport,
    DatasetExample,
    DatasetSpec,
    EvalSpec,
    FailureMode,
    FeedbackRecord,
    JudgeDecision,
    MetricResult,
    PipelineSpec,
    PipelineStepSpec,
    ProductionTraceIngest,
    ReleaseDecisionRecord,
    ReleaseGate,
    RetrievalHit,
    RunJobRecord,
    RunRecord,
    RunSpec,
    Scorecard,
    TaskSpec,
    ToolCall,
    TraceSpan,
)


def _entity_kwargs(payload: dict[str, Any]) -> dict[str, Any]:
    lineage = payload.get("lineage") or {}
    kwargs = {
        "id": payload.get("id"),
        "schema_version": payload.get("schema_version", "1.0"),
        "created_at": _maybe_dt(payload.get("created_at")),
        "updated_at": _maybe_dt(payload.get("updated_at")),
        "lineage": Lineage(**lineage) if isinstance(lineage, dict) else lineage,
        "metadata": payload.get("metadata", {}),
    }
    return kwargs


def _maybe_dt(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def task_spec_from_dict(payload: dict[str, Any]) -> TaskSpec:
    return TaskSpec(
        name=payload["name"],
        description=payload.get("description", ""),
        input_keys=tuple(payload.get("input_keys", ())),
        output_keys=tuple(payload.get("output_keys", ())),
        constraints=payload.get("constraints", {}),
        tags=tuple(payload.get("tags", ())),
        **_entity_kwargs(payload),
    )


def pipeline_step_from_dict(payload: dict[str, Any]) -> PipelineStepSpec:
    return PipelineStepSpec(
        name=payload["name"],
        kind=payload["kind"],
        config=payload.get("config", {}),
        dependencies=tuple(payload.get("dependencies", ())),
        **_entity_kwargs(payload),
    )


def pipeline_spec_from_dict(payload: dict[str, Any]) -> PipelineSpec:
    return PipelineSpec(
        name=payload["name"],
        steps=tuple(pipeline_step_from_dict(item) for item in payload.get("steps", [])),
        graph={key: tuple(value) for key, value in payload.get("graph", {}).items()},
        defaults=payload.get("defaults", {}),
        **_entity_kwargs(payload),
    )


def agent_tool_from_dict(payload: dict[str, Any]) -> AgentToolSpec:
    return AgentToolSpec(
        name=payload["name"],
        description=payload.get("description", ""),
        requires_confirmation=payload.get("requires_confirmation", False),
        input_schema=payload.get("input_schema", {}),
        **_entity_kwargs(payload),
    )


def agent_spec_from_dict(payload: dict[str, Any]) -> AgentSpec:
    return AgentSpec(
        name=payload["name"],
        planner=payload.get("planner", "default"),
        executor=payload.get("executor", "default"),
        tools=tuple(agent_tool_from_dict(item) for item in payload.get("tools", [])),
        memory_policy=payload.get("memory_policy", {}),
        stop_conditions=payload.get("stop_conditions", {}),
        **_entity_kwargs(payload),
    )


def dataset_example_from_dict(payload: dict[str, Any]) -> DatasetExample:
    return DatasetExample(
        input=payload.get("input", {}),
        expected_output=payload.get("expected_output", {}),
        labels=payload.get("labels", {}),
        split=payload.get("split", "train"),
        **_entity_kwargs(payload),
    )


def dataset_spec_from_dict(payload: dict[str, Any]) -> DatasetSpec:
    return DatasetSpec(
        name=payload["name"],
        description=payload.get("description", ""),
        input_schema=payload.get("input_schema", {}),
        output_schema=payload.get("output_schema", {}),
        examples=[dataset_example_from_dict(item) for item in payload.get("examples", [])],
        source_provenance=payload.get("source_provenance", {}),
        dataset_kind=payload.get("dataset_kind", "source"),
        version_label=payload.get("version_label"),
        parent_dataset_id=payload.get("parent_dataset_id"),
        **_entity_kwargs(payload),
    )


def release_gate_from_dict(payload: dict[str, Any]) -> ReleaseGate:
    return ReleaseGate(
        metric_name=payload["metric_name"],
        minimum=payload.get("minimum"),
        maximum=payload.get("maximum"),
        severity=payload.get("severity", "high"),
        description=payload.get("description", ""),
        **_entity_kwargs(payload),
    )


def eval_spec_from_dict(payload: dict[str, Any]) -> EvalSpec:
    return EvalSpec(
        evaluators=tuple(payload.get("evaluators", ())),
        aggregation=payload.get("aggregation", {}),
        judge_config=payload.get("judge_config", {}),
        thresholds=payload.get("thresholds", {}),
        release_gates=tuple(release_gate_from_dict(item) for item in payload.get("release_gates", [])),
        **_entity_kwargs(payload),
    )


def run_spec_from_dict(payload: dict[str, Any]) -> RunSpec:
    return RunSpec(
        name=payload["name"],
        task=task_spec_from_dict(payload["task"]),
        dataset_name=payload["dataset_name"],
        eval_spec=eval_spec_from_dict(payload["eval_spec"]),
        pipeline=pipeline_spec_from_dict(payload["pipeline"]) if payload.get("pipeline") else None,
        agent=agent_spec_from_dict(payload["agent"]) if payload.get("agent") else None,
        environment=payload.get("environment", "dev"),
        seed=payload.get("seed"),
        model_versions=payload.get("model_versions", {}),
        input_overrides=payload.get("input_overrides", {}),
        **_entity_kwargs(payload),
    )


def tool_call_from_dict(payload: dict[str, Any]) -> ToolCall:
    return ToolCall(
        tool_name=payload["tool_name"],
        arguments=payload.get("arguments", {}),
        output=payload.get("output", {}),
        latency_ms=payload.get("latency_ms", 0.0),
        success=payload.get("success", True),
        **_entity_kwargs(payload),
    )


def agent_state_transition_from_dict(payload: dict[str, Any]) -> AgentStateTransition:
    return AgentStateTransition(
        from_state=payload.get("from_state", ""),
        to_state=payload.get("to_state", ""),
        action=payload.get("action", ""),
        reason=payload.get("reason", ""),
        success=payload.get("success", True),
        **_entity_kwargs(payload),
    )


def retrieval_hit_from_dict(payload: dict[str, Any]) -> RetrievalHit:
    return RetrievalHit(
        document_id=payload.get("document_id", ""),
        chunk_id=payload.get("chunk_id", ""),
        text=payload.get("text", ""),
        score=payload.get("score", 0.0),
        rank=payload.get("rank", 0),
        metadata_filters=payload.get("metadata_filters", {}),
        attributed=payload.get("attributed", False),
        **_entity_kwargs(payload),
    )


def trace_span_from_dict(payload: dict[str, Any]) -> TraceSpan:
    return TraceSpan(
        run_id=payload["run_id"],
        name=payload["name"],
        kind=payload["kind"],
        parent_span_id=payload.get("parent_span_id"),
        started_at=_maybe_dt(payload.get("started_at")),
        ended_at=_maybe_dt(payload.get("ended_at")),
        status=payload.get("status", "completed"),
        input_payload=payload.get("input_payload", {}),
        output_payload=payload.get("output_payload", {}),
        events=payload.get("events", []),
        tool_calls=[tool_call_from_dict(item) for item in payload.get("tool_calls", [])],
        state_transitions=[agent_state_transition_from_dict(item) for item in payload.get("state_transitions", [])],
        retrieval_hits=[retrieval_hit_from_dict(item) for item in payload.get("retrieval_hits", [])],
        cost=payload.get("cost", 0.0),
        tokens=payload.get("tokens", 0),
        **_entity_kwargs(payload),
    )


def judge_decision_from_dict(payload: dict[str, Any]) -> JudgeDecision:
    return JudgeDecision(
        judge_name=payload["judge_name"],
        score=payload.get("score", 0.0),
        verdict=payload.get("verdict", ""),
        reasoning=payload.get("reasoning", ""),
        evidence=list(payload.get("evidence", [])),
        **_entity_kwargs(payload),
    )


def metric_result_from_dict(payload: dict[str, Any]) -> MetricResult:
    return MetricResult(
        metric_name=payload["metric_name"],
        score=payload.get("score", 0.0),
        passed=payload.get("passed", True),
        details=payload.get("details", {}),
        example_id=payload.get("example_id"),
        severity=payload.get("severity", "medium"),
        **_entity_kwargs(payload),
    )


def failure_mode_from_dict(payload: dict[str, Any]) -> FailureMode:
    return FailureMode(
        name=payload["name"],
        description=payload.get("description", ""),
        severity=payload.get("severity", "medium"),
        example_ids=tuple(payload.get("example_ids", ())),
        span_ids=tuple(payload.get("span_ids", ())),
        evidence=list(payload.get("evidence", [])),
        probable_cause=payload.get("probable_cause", ""),
        recommended_action=payload.get("recommended_action", ""),
        metric_source=payload.get("metric_source"),
        metric_name=payload.get("metric_name"),
        category=payload.get("category"),
        **_entity_kwargs(payload),
    )


def release_decision_record_from_dict(payload: dict[str, Any]) -> ReleaseDecisionRecord:
    return ReleaseDecisionRecord(
        run_id=payload["run_id"],
        scorecard_id=payload.get("scorecard_id"),
        decision=payload.get("decision", "blocked"),
        policy_version=payload.get("policy_version", "v1"),
        reviewer=payload.get("reviewer", "system"),
        notes=payload.get("notes", ""),
        override_reason=payload.get("override_reason", ""),
        gate_passed=payload.get("gate_passed"),
        gate_report=payload.get("gate_report", {}),
        **_entity_kwargs(payload),
    )


def scorecard_from_dict(payload: dict[str, Any]) -> Scorecard:
    return Scorecard(
        run_id=payload["run_id"],
        global_score=payload.get("global_score", 0.0),
        metric_results=[metric_result_from_dict(item) for item in payload.get("metric_results", [])],
        failures=[failure_mode_from_dict(item) for item in payload.get("failures", [])],
        judge_decisions=[judge_decision_from_dict(item) for item in payload.get("judge_decisions", [])],
        summary=payload.get("summary", {}),
        **_entity_kwargs(payload),
    )


def comparison_delta_from_dict(payload: dict[str, Any]) -> ComparisonDelta:
    return ComparisonDelta(
        metric_name=payload["metric_name"],
        baseline_score=payload.get("baseline_score", 0.0),
        candidate_score=payload.get("candidate_score", 0.0),
        delta=payload.get("delta", 0.0),
        regression=payload.get("regression", False),
        **_entity_kwargs(payload),
    )


def comparison_report_from_dict(payload: dict[str, Any]) -> ComparisonReport:
    return ComparisonReport(
        baseline_run_id=payload["baseline_run_id"],
        candidate_run_id=payload["candidate_run_id"],
        deltas=[comparison_delta_from_dict(item) for item in payload.get("deltas", [])],
        summary=payload.get("summary", {}),
        **_entity_kwargs(payload),
    )


def feedback_record_from_dict(payload: dict[str, Any]) -> FeedbackRecord:
    return FeedbackRecord(
        run_id=payload["run_id"],
        label=payload.get("label", ""),
        notes=payload.get("notes", ""),
        severity=payload.get("severity", "medium"),
        span_id=payload.get("span_id"),
        example_id=payload.get("example_id"),
        tags=tuple(payload.get("tags", ())),
        gold_override=payload.get("gold_override", {}),
        **_entity_kwargs(payload),
    )


def run_record_from_dict(payload: dict[str, Any]) -> RunRecord:
    return RunRecord(
        run_spec_id=payload["run_spec_id"],
        name=payload.get("name", ""),
        dataset_name=payload.get("dataset_name", ""),
        status=payload.get("status", "pending"),
        scorecard_id=payload.get("scorecard_id"),
        trace_ids=list(payload.get("trace_ids", [])),
        artifact_ids=list(payload.get("artifact_ids", [])),
        started_at=_maybe_dt(payload.get("started_at")),
        ended_at=_maybe_dt(payload.get("ended_at")),
        summary=payload.get("summary", {}),
        **_entity_kwargs(payload),
    )


def run_job_record_from_dict(payload: dict[str, Any]) -> RunJobRecord:
    return RunJobRecord(
        run_id=payload["run_id"],
        run_spec_name=payload["run_spec_name"],
        runtime_name=payload["runtime_name"],
        evaluator_names=tuple(payload.get("evaluator_names", ())),
        actor=payload.get("actor", "system"),
        status=payload.get("status", "queued"),
        attempts=int(payload.get("attempts", 0)),
        max_attempts=max(1, int(payload.get("max_attempts", 1))),
        idempotency_key=payload.get("idempotency_key"),
        last_error=payload.get("last_error"),
        started_at=_maybe_dt(payload.get("started_at")),
        ended_at=_maybe_dt(payload.get("ended_at")),
        claimed_at=_maybe_dt(payload.get("claimed_at")),
        heartbeat_at=_maybe_dt(payload.get("heartbeat_at")),
        timeout_seconds=payload.get("timeout_seconds"),
        lease_expires_at=_maybe_dt(payload.get("lease_expires_at")),
        cancel_requested_at=_maybe_dt(payload.get("cancel_requested_at")),
        **_entity_kwargs(payload),
    )


def artifact_record_from_dict(payload: dict[str, Any]) -> ArtifactRecord:
    return ArtifactRecord(
        run_id=payload["run_id"],
        kind=payload.get("kind", "report"),
        name=payload.get("name", ""),
        payload=payload.get("payload", {}),
        **_entity_kwargs(payload),
    )


def production_trace_ingest_from_dict(payload: dict[str, Any]) -> ProductionTraceIngest:
    return ProductionTraceIngest(
        source=payload.get("source", ""),
        trace=[trace_span_from_dict(item) for item in payload.get("trace", [])],
        environment=payload.get("environment", "prod"),
        annotations=payload.get("annotations", {}),
        **_entity_kwargs(payload),
    )

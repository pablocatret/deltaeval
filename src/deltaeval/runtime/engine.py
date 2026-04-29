"""Execution engine for dataset-backed evaluations."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from statistics import mean
from typing import Any, Callable, Iterable, Sequence

from deltaeval.domain.base import new_id
from deltaeval.domain.ports import (
    AnalyticsStorePort,
    ArtifactStorePort,
    AuditPort,
    AuthzPort,
    ComparisonPort,
    DatasetStorePort,
    EvaluatorPort,
    FeedbackPort,
    PolicyPort,
    RunStorePort,
    TraceStorePort,
)
from deltaeval.domain.schemas import (
    ArtifactRecord,
    ComparisonDelta,
    ComparisonReport,
    FailureMode,
    AgentStateTransition,
    JudgeDecision,
    MetricResult,
    RetrievalHit,
    RunRecord,
    RunSpec,
    Scorecard,
    ToolCall,
    TraceSpan,
)
from deltaeval.runtime.results import ComparisonResult, ExampleExecution, RunResult


PredictionExecutor = Callable[[dict[str, Any]], dict[str, Any]]


class DefaultComparisonEngine(ComparisonPort):
    def compare(self, baseline: Scorecard, candidate: Scorecard) -> ComparisonReport:
        baseline_map = _aggregate_metric_scores(baseline.metric_results)
        candidate_map = _aggregate_metric_scores(candidate.metric_results)
        deltas = []
        for metric_name in sorted(set(baseline_map) | set(candidate_map)):
            base = baseline_map.get(metric_name, 0.0)
            cand = candidate_map.get(metric_name, 0.0)
            deltas.append(
                ComparisonDelta(
                    metric_name=metric_name,
                    baseline_score=base,
                    candidate_score=cand,
                    delta=cand - base,
                    regression=cand < base,
                )
            )
        regressions = sum(1 for delta in deltas if delta.regression)
        return ComparisonReport(
            baseline_run_id=baseline.run_id,
            candidate_run_id=candidate.run_id,
            deltas=deltas,
            summary={
                "regression_count": regressions,
                "improvement_count": sum(1 for delta in deltas if delta.delta > 0),
            },
        )


def _aggregate_metric_scores(metric_results: Sequence[MetricResult]) -> dict[str, float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for result in metric_results:
        grouped[result.metric_name].append(result.score)
    return {metric_name: mean(scores) for metric_name, scores in grouped.items()}


def _failures_from_metrics(metric_results: Sequence[MetricResult]) -> list[FailureMode]:
    taxonomy = {
        "exact_match": ("answer_correctness", "Answer did not match the expected output.", "Candidate answer differs from reference.", "Inspect failed examples and update model, prompt, or gold output."),
        "semantic_match": ("answer_correctness", "Answer meaning drifted from the reference.", "Candidate answer likely changed semantics.", "Review semantic drift examples before release."),
        "structured_validation": ("schema_contract", "Structured output contract was not satisfied.", "Runtime output missed required schema fields.", "Fix output parser or task contract before release."),
        "retrieval_quality": ("retrieval_coverage", "Retrieved evidence did not cover expected information.", "Retriever did not surface enough relevant evidence.", "Tune retrieval query, index, filters, or chunking."),
        "retrieval_coverage": ("retrieval_coverage", "Retrieved chunks missed expected information.", "The retriever did not surface enough of the reference evidence.", "Tune query construction, index filters, chunking, or recall settings."),
        "retrieval_ranking_quality": ("retrieval_ranking", "Relevant evidence was not ranked high enough.", "Reranking or retrieval scoring placed useful chunks too low.", "Inspect top-k ordering and tune reranker, scorer, or chunk granularity."),
        "retrieval_ndcg": ("retrieval_ranking", "Gold reference chunks were not ranked effectively.", "Annotated relevant chunks were missing from early retrieval ranks.", "Tune retriever, reranker, top-k, or chunking against gold chunk labels."),
        "retrieval_mrr": ("retrieval_ranking", "The first gold reference chunk appeared too low in the ranking.", "The retriever did not place a relevant chunk early enough for generation.", "Improve first-hit relevance with query rewriting, filters, or reranking."),
        "citation_precision": ("citation_quality", "Cited chunks included weak or irrelevant evidence.", "The answer attribution points to context that does not support the expected facts.", "Tighten citation selection and require answer claims to reference supporting chunks."),
        "citation_recall": ("citation_quality", "Citations missed expected supporting evidence.", "The answer may use evidence that is not explicitly attributed.", "Improve citation extraction and expose supporting chunk ids for each claim."),
        "context_noise": ("context_quality", "Retrieved context contains too much irrelevant noise.", "Retriever or reranker returned chunks unrelated to the expected answer.", "Reduce top-k, improve filters, or tune reranking for precision."),
        "groundedness": ("grounding", "Answer was weakly grounded in the provided context.", "Answer tokens are weakly supported by retrieved context.", "Inspect context attribution and reduce unsupported generation."),
        "groundedness_by_chunk": ("grounding", "No individual chunk strongly supports the answer.", "The answer appears spread across weak or noisy context chunks.", "Inspect chunk-level support and require claim-to-chunk attribution."),
        "claim_groundedness": ("grounding", "One or more answer claims are weakly supported by retrieved chunks.", "Generated claims do not map cleanly back to retrieved evidence.", "Inspect claim-to-chunk evidence and add citation requirements or judge verification."),
        "context_efficiency": ("context_efficiency", "Too much context was used for the answer quality achieved.", "Context volume is high relative to answer utility.", "Reduce noisy context or improve reranking."),
        "agent_trajectory": ("agent_execution", "Agent trajectory showed loops or ineffective tool usage.", "Agent path includes loops or unproductive tool behavior.", "Inspect tool calls and tighten planner/stop conditions."),
        "agent_loop_score": ("agent_execution", "Agent trajectory repeated states or tool calls.", "Agent planner appears to be looping or retrying the same action.", "Inspect repeated states/tool signatures and tighten stop conditions or planner policy."),
        "agent_dead_end_score": ("agent_execution", "Agent trajectory reached dead ends or failed spans.", "Agent path includes failed spans or ended without a usable answer.", "Inspect failed spans and add recovery/fallback behavior."),
        "agent_tool_failure_score": ("tool_execution", "Agent tool calls failed.", "One or more tools returned failure status or failed spans.", "Inspect tool arguments, service errors, and retry policy."),
        "agent_tool_efficiency": ("tool_efficiency", "Agent used duplicate or low-value tools.", "The trajectory includes duplicate calls or successful calls with empty outputs.", "Deduplicate tool planning and suppress unnecessary tool calls."),
        "agent_path_cost_efficiency": ("agent_cost", "Agent path exceeded cost or latency budget.", "Tool/span latency or cost is high for the completed trajectory.", "Set path budgets and optimize tool ordering, retrieval, or model selection."),
        "agent_task_completion": ("task_completion", "Agent did not complete the task against the reference.", "Final answer is missing or weakly matches expected output.", "Inspect final answer quality and completion criteria."),
        "heuristic_judge_score": ("judge_quality", "Heuristic judge evaluation did not pass.", "The deterministic rubric heuristic flagged a quality issue.", "Review judge evidence and calibrate this local baseline against representative examples."),
        "judge_score": ("judge_quality", "Heuristic judge evaluation did not pass.", "The deterministic rubric heuristic flagged a quality issue.", "Review judge evidence and calibrate this local baseline against representative examples."),
        "llm_judge_score": ("judge_quality", "External LLM judge evaluation did not pass.", "The configured LLM judge flagged a quality issue.", "Review summarized judge evidence, prompt version, provider metadata, and calibration examples."),
        "calibration": ("confidence_calibration", "Confidence estimate did not align with correctness.", "Confidence is miscalibrated against observed correctness.", "Recalibrate confidence reporting or thresholds."),
    }
    severity_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    failures = []
    grouped: dict[str, list[MetricResult]] = defaultdict(list)
    for result in metric_results:
        if not result.passed:
            grouped[result.metric_name].append(result)
    for metric_name, results in grouped.items():
        category, description, probable_cause, recommended_action = taxonomy.get(
            metric_name,
            (
                "quality_regression",
                f"Detected failures for {metric_name}.",
                "Metric result failed its configured threshold.",
                "Inspect metric details and failed examples before release.",
            ),
        )
        evidence = []
        span_ids = []
        for result in results:
            if result.details.get("evidence"):
                evidence.append({"metric_result_id": result.id, "evidence": result.details["evidence"]})
            if result.details.get("span_id"):
                span_ids.append(str(result.details["span_id"]))
        failures.append(
            FailureMode(
                name=f"{metric_name}_failures",
                description=f"{description} Count={len(results)}.",
                severity=max((result.severity for result in results), key=lambda severity: severity_rank.get(severity, 1), default="medium"),
                example_ids=tuple(result.example_id for result in results if result.example_id),
                span_ids=tuple(dict.fromkeys(span_ids)),
                evidence=evidence,
                probable_cause=probable_cause,
                recommended_action=recommended_action,
                metric_source=metric_name,
                metric_name=metric_name,
                category=category,
            )
        )
    return failures


class ExecutionEngine:
    def __init__(
        self,
        *,
        run_store: RunStorePort,
        trace_store: TraceStorePort,
        dataset_store: DatasetStorePort,
        artifact_store: ArtifactStorePort,
        feedback_store: FeedbackPort,
        policy_engine: PolicyPort,
        authz_service: AuthzPort,
        audit_sink: AuditPort,
        analytics_store: AnalyticsStorePort | None = None,
        comparison_engine: ComparisonPort | None = None,
    ) -> None:
        self.run_store = run_store
        self.trace_store = trace_store
        self.dataset_store = dataset_store
        self.artifact_store = artifact_store
        self.feedback_store = feedback_store
        self.policy_engine = policy_engine
        self.authz_service = authz_service
        self.audit_sink = audit_sink
        if analytics_store is None:
            from deltaeval.adapters.memory import InMemoryAnalyticsStore

            analytics_store = InMemoryAnalyticsStore()
        self.analytics_store = analytics_store
        self.comparison_engine = comparison_engine or DefaultComparisonEngine()

    def run(
        self,
        run_spec: RunSpec,
        *,
        executor: PredictionExecutor,
        evaluators: Sequence[EvaluatorPort],
        actor: str = "system",
        existing_run: RunRecord | None = None,
    ) -> RunResult:
        self._authorize(actor, "run.execute", f"dataset:{run_spec.dataset_name}")
        if existing_run is None:
            run = self.run_store.create_run(
                RunRecord(
                    run_spec_id=run_spec.id,
                    name=run_spec.name,
                    dataset_name=run_spec.dataset_name,
                    status="running",
                    started_at=datetime.now(UTC),
                    metadata=run_spec.metadata,
                )
            )
        else:
            run = existing_run
            run.status = "running"
            run.started_at = run.started_at or datetime.now(UTC)
            self.run_store.update_run(run)
        dataset = self.dataset_store.get_dataset(run_spec.dataset_name)
        traces: list[TraceSpan] = []
        example_results: list[ExampleExecution] = []
        metric_results: list[MetricResult] = []
        try:
            for example in dataset.examples:
                payload = {**example.input, **run_spec.input_overrides}
                prediction = executor(payload)
                step_trace = self._trace_example(run.id, example.id, payload, prediction)
                traces.extend(step_trace)
                item_metrics: list[MetricResult] = []
                for evaluator in evaluators:
                    item_metrics.extend(
                        evaluator.evaluate(
                            example=example,
                            prediction=prediction,
                            trace=step_trace,
                            run_spec=run_spec,
                        )
                    )
                metric_results.extend(item_metrics)
                example_results.append(
                    ExampleExecution(
                        example_id=example.id,
                        prediction=prediction,
                        trace=step_trace,
                        metrics=item_metrics,
                    )
                )
            self.trace_store.save_spans(traces)
            scorecard = self._build_scorecard(run.id, metric_results)
            gate_report = self.policy_engine.apply_release_gates(scorecard, run_spec.eval_spec.release_gates)
            artifact = self.artifact_store.save_artifact(
                ArtifactRecord(
                    run_id=run.id,
                    kind="scorecard",
                    name=f"{run.name}-scorecard",
                    payload=scorecard.to_dict(),
                )
            )
            self.analytics_store.save_metric_results(run.id, scorecard.id, scorecard.metric_results)
            self.analytics_store.save_failure_modes(run.id, scorecard.id, scorecard.failures)
            save_judges = getattr(self.analytics_store, "save_judge_decisions", None)
            if save_judges is not None:
                save_judges(run.id, scorecard.id, scorecard.judge_decisions)
            run.status = "completed"
            run.ended_at = datetime.now(UTC)
            run.trace_ids = [span.id for span in traces]
            run.artifact_ids = [artifact.id]
            run.scorecard_id = scorecard.id
            run.summary = {
                "global_score": scorecard.global_score,
                "gate_passed": gate_report["passed"],
                "gate_evaluations": gate_report.get("evaluations", []),
                "metrics": scorecard.summary["metrics"],
                "failure_count": scorecard.summary.get("failure_count", 0),
                "failure_categories": scorecard.summary.get("failure_categories", []),
                "environment": run_spec.environment,
                "model_versions": run_spec.model_versions,
                "release_gates": [gate.to_dict() for gate in run_spec.eval_spec.release_gates],
            }
            self.run_store.update_run(run)
            self.audit_sink.record(actor, "run.completed", run.id, {"scorecard_id": scorecard.id})
            return RunResult(run=run, scorecard=scorecard, traces=traces, example_results=example_results, gate_report=gate_report)
        except Exception as exc:
            run.status = "failed"
            run.ended_at = datetime.now(UTC)
            run.summary = {"error": str(exc)}
            self.run_store.update_run(run)
            self.audit_sink.record(actor, "run.failed", run.id, {"error": str(exc)})
            raise

    def compare(self, baseline: Scorecard, candidate: Scorecard) -> ComparisonResult:
        report = self.comparison_engine.compare(baseline, candidate)
        return ComparisonResult(report=report, baseline=baseline, candidate=candidate)

    def ingest_feedback(self, feedback) -> Any:
        return self.feedback_store.add_feedback(feedback)

    def _trace_example(
        self,
        run_id: str,
        example_id: str,
        payload: dict[str, Any],
        prediction: dict[str, Any],
    ) -> list[TraceSpan]:
        tool_calls = [
            ToolCall(
                tool_name=item.get("tool_name", f"tool_{idx}"),
                arguments=item.get("arguments", {}),
                output=item.get("output", {}),
                latency_ms=float(item.get("latency_ms", 0.0)),
                success=item.get("success", True),
            )
            for idx, item in enumerate(prediction.get("tool_calls", []), start=1)
        ]
        raw_state_transitions = prediction.get("state_transitions", [])
        state_transitions = [
            AgentStateTransition(
                from_state=item.get("from_state", item.get("from", "")),
                to_state=item.get("to_state", item.get("to", "")),
                action=item.get("action", ""),
                reason=item.get("reason", ""),
                success=item.get("success", True),
            )
            for item in raw_state_transitions
            if isinstance(item, dict)
        ]
        retrieval_hits = [
            RetrievalHit(
                document_id=item.get("document_id", item.get("id", "")),
                chunk_id=item.get("chunk_id", item.get("id", "")),
                text=item.get("text", ""),
                score=float(item.get("score", 0.0)),
                rank=int(item.get("rank", idx)),
                metadata_filters=item.get("metadata_filters", {}),
                attributed=item.get("attributed", False),
            )
            for idx, item in enumerate(prediction.get("retrieval_hits", prediction.get("evidence", [])), start=1)
        ]
        root_span = TraceSpan(
            run_id=run_id,
            name=f"example:{example_id}",
            kind="run",
            input_payload=payload,
            output_payload=prediction,
            ended_at=datetime.now(UTC),
            events=[
                {"type": "example_completed", "example_id": example_id},
                *prediction.get("events", []),
            ],
            tool_calls=tool_calls,
            state_transitions=state_transitions,
            retrieval_hits=retrieval_hits,
            cost=float(prediction.get("_cost", 0.0)),
            tokens=int(prediction.get("_tokens", 0)),
        )
        child_spans = []
        for idx, tool in enumerate(tool_calls, start=1):
            child_spans.append(
                TraceSpan(
                    run_id=run_id,
                    parent_span_id=root_span.id,
                    name=f"tool:{tool.tool_name or idx}",
                    kind="tool",
                    input_payload=tool.arguments,
                    output_payload=tool.output,
                    ended_at=datetime.now(UTC),
                    cost=0.0,
                    tokens=0,
                )
            )
        if retrieval_hits:
            child_spans.append(
                TraceSpan(
                    run_id=run_id,
                    parent_span_id=root_span.id,
                    name="retrieval",
                    kind="retrieval",
                    input_payload={"query": payload},
                    output_payload={"hit_count": len(retrieval_hits)},
                    ended_at=datetime.now(UTC),
                    retrieval_hits=retrieval_hits,
                )
            )
        for idx, decision in enumerate(prediction.get("judge_decisions", []), start=1):
            child_spans.append(
                TraceSpan(
                    run_id=run_id,
                    parent_span_id=root_span.id,
                    name=f"judge:{decision.get('judge_name', idx)}",
                    kind="judge",
                    input_payload=payload,
                    output_payload=decision,
                    ended_at=datetime.now(UTC),
                )
            )
        return [root_span, *child_spans]

    def _build_scorecard(self, run_id: str, metric_results: Sequence[MetricResult]) -> Scorecard:
        aggregated = _aggregate_metric_scores(metric_results)
        global_score = mean(aggregated.values()) if aggregated else 0.0
        failures = _failures_from_metrics(metric_results)
        judge_decisions = [
            JudgeDecision(
                judge_name=result.details.get("judge_name", "judge"),
                score=result.score,
                verdict="pass" if result.passed else "fail",
                reasoning=result.details.get("reasoning", ""),
                evidence=result.details.get("evidence", []),
                metadata={
                    key: value
                    for key, value in result.details.items()
                    if key not in {"judge_name", "reasoning", "evidence", "verdict"}
                },
            )
            for result in metric_results
            if result.metric_name in {"heuristic_judge_score", "judge_score", "llm_judge_score"}
        ]
        return Scorecard(
            run_id=run_id,
            global_score=global_score,
            metric_results=list(metric_results),
            failures=failures,
            judge_decisions=judge_decisions,
            summary={
                "metrics": aggregated,
                "failure_count": len(failures),
                "failure_categories": sorted({failure.category for failure in failures if failure.category}),
            },
        )

    def _authorize(self, actor: str, action: str, resource: str) -> None:
        if not self.authz_service.authorize(actor, action, resource):
            raise PermissionError(f"{actor} is not authorized to perform {action} on {resource}")
        self.audit_sink.record(actor, "authz.allowed", resource, {"action": action})

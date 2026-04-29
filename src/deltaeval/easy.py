"""Convenience API for CI-friendly DeltaEval release checks."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from deltaeval.adapters.memory import (
    InMemoryArtifactStore,
    InMemoryAuditSink,
    InMemoryAuthzService,
    InMemoryDatasetStore,
    InMemoryFeedbackStore,
    InMemoryPolicyEngine,
    InMemoryRunStore,
    InMemoryTraceStore,
)
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.domain.ports import EvaluatorPort
from deltaeval.domain.schemas import DatasetExample, DatasetSpec, EvalSpec, FeedbackRecord, ReleaseGate, RunSpec, TaskSpec
from deltaeval.runtime.results import RunResult
from deltaeval.sdk import DeltaEval


PredictionCallable = Callable[[dict[str, Any]], dict[str, Any]]

EVALUATOR_PRESETS: dict[str, tuple[str, ...]] = {
    "llm_basic": ("semantic_match", "heuristic_judge_score"),
    "rag": ("semantic_match", "retrieval_quality", "groundedness", "context_efficiency", "heuristic_judge_score"),
    "agent": ("agent_trajectory", "heuristic_judge_score"),
    "rag_agent": (
        "semantic_match",
        "retrieval_quality",
        "groundedness",
        "context_efficiency",
        "agent_trajectory",
        "heuristic_judge_score",
    ),
}

DEFAULT_THRESHOLDS: dict[str, float] = {
    "exact_match": 1.0,
    "semantic_match": 0.52,
    "retrieval_quality": 0.58,
    "retrieval_coverage": 0.60,
    "retrieval_ranking_quality": 0.50,
    "retrieval_ndcg": 0.60,
    "retrieval_mrr": 0.50,
    "citation_precision": 0.60,
    "citation_recall": 0.50,
    "context_noise": 0.50,
    "groundedness": 0.50,
    "groundedness_by_chunk": 0.50,
    "claim_groundedness": 0.55,
    "context_efficiency": 0.25,
    "agent_trajectory": 0.55,
    "agent_loop_score": 0.80,
    "agent_dead_end_score": 0.80,
    "agent_tool_failure_score": 0.80,
    "agent_tool_efficiency": 0.70,
    "agent_path_cost_efficiency": 0.50,
    "agent_task_completion": 0.65,
    "heuristic_judge_score": 0.65,
    "judge_score": 0.65,
    "llm_judge_score": 0.65,
    "agent_path_cost_budget": 0.12,
    "agent_path_latency_ms_budget": 500.0,
}

EVALUATOR_THRESHOLD_KEYS: dict[str, tuple[str, ...]] = {
    "exact_match": ("exact_match",),
    "semantic_match": ("semantic_match",),
    "retrieval_quality": (
        "retrieval_coverage",
        "retrieval_ranking_quality",
        "citation_precision",
        "citation_recall",
        "context_noise",
        "retrieval_quality",
        "retrieval_ndcg",
        "retrieval_mrr",
    ),
    "groundedness": ("groundedness", "groundedness_by_chunk", "claim_groundedness"),
    "context_efficiency": ("context_efficiency",),
    "agent_trajectory": (
        "agent_loop_score",
        "agent_dead_end_score",
        "agent_tool_failure_score",
        "agent_tool_efficiency",
        "agent_path_cost_efficiency",
        "agent_task_completion",
        "agent_trajectory",
        "agent_path_cost_budget",
        "agent_path_latency_ms_budget",
    ),
    "heuristic_judge_score": ("heuristic_judge_score",),
    "judge_score": ("judge_score",),
    "llm_judge_score": ("llm_judge_score",),
}

DEFAULT_RELEASE_GATES: dict[str, dict[str, float]] = {
    "llm_basic": {"semantic_match": 0.52, "heuristic_judge_score": 0.65},
    "rag": {"retrieval_quality": 0.58, "groundedness": 0.50, "heuristic_judge_score": 0.65},
    "agent": {"agent_trajectory": 0.55, "heuristic_judge_score": 0.65},
    "rag_agent": {"retrieval_quality": 0.58, "groundedness": 0.50, "heuristic_judge_score": 0.65},
}


class DeltaEvalReleaseError(Exception):
    """Raised when an easy release check blocks a candidate."""

    def __init__(self, message: str, summary: dict[str, Any]) -> None:
        super().__init__(message)
        self.summary = summary


@dataclass(slots=True)
class EasyRunResult:
    run_id: str
    name: str
    passed: bool
    score: float
    failure_count: int
    gate_report: dict[str, Any]
    raw: RunResult


@dataclass(slots=True)
class EasyReleaseCheckResult:
    passed: bool
    baseline: EasyRunResult
    candidate: EasyRunResult
    comparison_id: str
    release_decision_id: str
    summary: dict[str, Any]
    ui_api_url: str | None = None

    def raise_for_release(self) -> None:
        if not self.passed:
            raise DeltaEvalReleaseError("DeltaEval release check failed.", self.summary)


@dataclass(slots=True)
class DeltaEvalProject:
    """High-level facade over the advanced DeltaEval SDK."""

    framework: DeltaEval
    db_path: Path | None = None
    ui_api_url: str | None = None

    @classmethod
    def sqlite(cls, path: str | Path, *, ui_api_url: str | None = None) -> "DeltaEvalProject":
        db_path = Path(path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return cls(framework=DeltaEval.create_sqlite(db_path), db_path=db_path, ui_api_url=ui_api_url)

    @classmethod
    def memory(cls, *, ui_api_url: str | None = None) -> "DeltaEvalProject":
        return cls(
            framework=DeltaEval.create_default(
                run_store=InMemoryRunStore(),
                trace_store=InMemoryTraceStore(),
                dataset_store=InMemoryDatasetStore(),
                artifact_store=InMemoryArtifactStore(),
                feedback_store=InMemoryFeedbackStore(),
                policy_engine=InMemoryPolicyEngine(),
                authz_service=InMemoryAuthzService(),
                audit_sink=InMemoryAuditSink(),
            ),
            ui_api_url=ui_api_url,
        )

    def dataset(
        self,
        name: str,
        examples: Sequence[DatasetExample | Mapping[str, Any]],
        *,
        description: str = "",
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        source_provenance: dict[str, Any] | None = None,
        dataset_kind: str = "source",
        version_label: str | None = None,
        parent_dataset_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> DatasetSpec:
        spec = DatasetSpec(
            name=name,
            description=description,
            input_schema=input_schema,
            output_schema=output_schema,
            examples=[_coerce_example(example) for example in examples],
            source_provenance=source_provenance,
            dataset_kind=dataset_kind,
            version_label=version_label,
            parent_dataset_id=parent_dataset_id,
            metadata=metadata or {},
        )
        self._ensure_dataset(spec)
        return spec

    def evaluate(
        self,
        name: str,
        dataset: str | DatasetSpec,
        app: PredictionCallable,
        *,
        preset: str = "rag_agent",
        gates: Mapping[str, float] | None = None,
        evaluators: Sequence[str | EvaluatorPort] | None = None,
        thresholds: Mapping[str, float] | None = None,
        release_gates: Sequence[ReleaseGate] | None = None,
        task: TaskSpec | None = None,
        environment: str = "dev",
        model_versions: Mapping[str, str] | None = None,
        metadata: Mapping[str, Any] | None = None,
        actor: str = "system",
        judge_config: Mapping[str, Any] | None = None,
    ) -> EasyRunResult:
        dataset_spec = self._dataset_spec(dataset)
        dataset_name = dataset_spec.name
        evaluator_names = _resolve_evaluator_names(preset, evaluators)
        evaluator_instances = _resolve_evaluator_instances(evaluator_names, evaluators)
        self._ensure_evaluators(evaluator_instances)
        self._ensure_actor(actor)
        run_name = self._unique_run_name(name)
        run_spec = RunSpec(
            name=run_name,
            task=task or _default_task(dataset_spec, preset),
            dataset_name=dataset_name,
            eval_spec=EvalSpec(
                evaluators=tuple(evaluator_names),
                thresholds=_thresholds_for(preset, thresholds, evaluator_names=evaluator_names),
                judge_config=dict(judge_config or {}),
                release_gates=_release_gates_for(
                    preset,
                    gates=gates,
                    release_gates=release_gates,
                    evaluator_names=evaluator_names,
                    custom_evaluators=evaluators is not None,
                ),
            ),
            environment=environment,
            model_versions=dict(model_versions or {}),
            metadata=dict(metadata or {}),
        )
        result = self.framework.run(
            run_spec,
            executor=app,
            evaluators=evaluator_instances,
            actor=actor,
        )
        return _easy_run_result(result)

    def release_check(
        self,
        dataset: str | DatasetSpec,
        baseline: PredictionCallable,
        candidate: PredictionCallable,
        *,
        preset: str = "rag_agent",
        gates: Mapping[str, float] | None = None,
        evaluators: Sequence[str | EvaluatorPort] | None = None,
        thresholds: Mapping[str, float] | None = None,
        release_gates: Sequence[ReleaseGate] | None = None,
        task: TaskSpec | None = None,
        environment: str = "dev",
        model_versions: Mapping[str, str] | None = None,
        metadata: Mapping[str, Any] | None = None,
        actor: str = "system",
        reviewer: str | None = None,
        notes: str = "",
        policy_version: str = "v1",
        baseline_name: str = "baseline",
        candidate_name: str = "candidate",
        feedback: str | Mapping[str, Any] | None = None,
        judge_config: Mapping[str, Any] | None = None,
    ) -> EasyReleaseCheckResult:
        shared = {
            "preset": preset,
            "gates": gates,
            "evaluators": evaluators,
            "thresholds": thresholds,
            "release_gates": release_gates,
            "task": task,
            "environment": environment,
            "metadata": metadata,
            "actor": actor,
            "judge_config": judge_config,
        }
        baseline_result = self.evaluate(
            baseline_name,
            dataset,
            baseline,
            model_versions={**dict(model_versions or {}), "role": "baseline"},
            **shared,
        )
        candidate_result = self.evaluate(
            candidate_name,
            dataset,
            candidate,
            model_versions={**dict(model_versions or {}), "role": "candidate"},
            **shared,
        )
        comparison = self.framework.app.create_comparison(
            baseline_run_id=baseline_result.run_id,
            candidate_run_id=candidate_result.run_id,
            actor=actor,
        )
        decision_value = "approved" if candidate_result.passed else "blocked"
        decision = self.framework.app.create_release_decision(
            run_id=candidate_result.run_id,
            decision=decision_value,
            actor=actor,
            reviewer=reviewer,
            notes=notes,
            policy_version=policy_version,
        )
        if feedback is not None:
            self.framework.app.submit_feedback(_feedback_for(candidate_result.run_id, feedback), actor=actor)

        summary = _release_summary(
            passed=candidate_result.passed,
            baseline=baseline_result,
            candidate=candidate_result,
            comparison_id=comparison.report.id,
            release_decision_id=decision.id,
            decision=decision_value,
            regression_count=int(comparison.report.summary.get("regression_count", 0)),
        )
        return EasyReleaseCheckResult(
            passed=candidate_result.passed,
            baseline=baseline_result,
            candidate=candidate_result,
            comparison_id=comparison.report.id,
            release_decision_id=decision.id,
            summary=summary,
            ui_api_url=self.ui_api_url,
        )

    def _dataset_spec(self, dataset: str | DatasetSpec) -> DatasetSpec:
        if isinstance(dataset, DatasetSpec):
            self._ensure_dataset(dataset)
            return dataset
        try:
            return self.framework.app.engine.dataset_store.get_dataset(dataset)
        except KeyError as exc:
            raise ValueError(f"Unknown dataset '{dataset}'. Register it with project.dataset(...) first.") from exc

    def _ensure_dataset(self, dataset: DatasetSpec) -> None:
        try:
            existing = self.framework.app.engine.dataset_store.get_dataset(dataset.name)
        except KeyError:
            self.framework.register_dataset(dataset)
            return
        if not _dataset_equivalent(existing, dataset):
            raise ValueError(
                f"Dataset '{dataset.name}' already exists with different content. "
                "Use a new dataset name to avoid evaluating stale examples."
            )

    def _ensure_evaluators(self, evaluators: Sequence[EvaluatorPort]) -> None:
        registered = {item["name"] for item in self.framework.app.list_evaluators()}
        for evaluator in evaluators:
            if evaluator.name not in registered:
                self.framework.register_evaluator(evaluator)
                registered.add(evaluator.name)

    def _ensure_actor(self, actor: str) -> None:
        actor_roles = getattr(self.framework.app.engine.authz_service, "actor_roles", None)
        if actor_roles is not None:
            actor_roles.setdefault(actor, set()).add("admin")

    def _unique_run_name(self, base: str) -> str:
        existing = set(self.framework.app.registry.list("run_spec"))
        if base not in existing:
            return base
        index = 2
        while f"{base}-{index}" in existing:
            index += 1
        return f"{base}-{index}"


def _coerce_example(example: DatasetExample | Mapping[str, Any]) -> DatasetExample:
    if isinstance(example, DatasetExample):
        return example
    if "input" not in example:
        raise ValueError("Dataset examples require an 'input' field.")
    raw_input = example["input"]
    if isinstance(raw_input, str):
        input_payload = {"question": raw_input}
    elif isinstance(raw_input, Mapping):
        input_payload = dict(raw_input)
    else:
        raise ValueError("Dataset example 'input' must be a mapping or a string question.")
    expected = example.get("expected_output", example.get("expected", {}))
    expected_output = dict(expected) if isinstance(expected, Mapping) else {"answer": expected}
    raw_labels = example.get("labels") or {}
    if not isinstance(raw_labels, Mapping):
        raise ValueError("Dataset example 'labels' must be a mapping when provided.")
    labels = dict(raw_labels)
    if "gold_chunks" in example and "gold_chunks" not in labels:
        labels["gold_chunks"] = example["gold_chunks"]
    return DatasetExample(
        input=input_payload,
        expected_output=expected_output,
        labels=labels,
        split=str(example.get("split", "eval")),
    )


def _resolve_evaluator_names(preset: str, evaluators: Sequence[str | EvaluatorPort] | None) -> tuple[str, ...]:
    if evaluators is not None:
        return tuple(evaluator if isinstance(evaluator, str) else evaluator.name for evaluator in evaluators)
    try:
        return EVALUATOR_PRESETS[preset]
    except KeyError as exc:
        supported = ", ".join(sorted(EVALUATOR_PRESETS))
        raise ValueError(f"Unknown easy preset '{preset}'. Supported presets: {supported}.") from exc


def _resolve_evaluator_instances(evaluator_names: Sequence[str], evaluators: Sequence[str | EvaluatorPort] | None) -> list[EvaluatorPort]:
    if evaluators is None:
        return [create_builtin_evaluator(name) for name in evaluator_names]
    instances: list[EvaluatorPort] = []
    for evaluator in evaluators:
        if isinstance(evaluator, str):
            instances.append(create_builtin_evaluator(evaluator))
        else:
            instances.append(evaluator)
    return instances


def _thresholds_for(
    preset: str,
    thresholds: Mapping[str, float] | None,
    *,
    evaluator_names: Sequence[str] | None = None,
) -> dict[str, float]:
    names = tuple(evaluator_names or _resolve_evaluator_names(preset, None))
    threshold_keys = {key for name in names for key in EVALUATOR_THRESHOLD_KEYS.get(name, (name,))}
    selected = {name: value for name, value in DEFAULT_THRESHOLDS.items() if name in threshold_keys}
    selected.update(dict(thresholds or {}))
    return selected


def _release_gates_for(
    preset: str,
    *,
    gates: Mapping[str, float] | None,
    release_gates: Sequence[ReleaseGate] | None,
    evaluator_names: Sequence[str] | None = None,
    custom_evaluators: bool = False,
) -> tuple[ReleaseGate, ...]:
    if release_gates is not None:
        return tuple(release_gates)
    if gates is not None:
        gate_values = dict(gates)
    elif custom_evaluators:
        gate_values = {
            name: DEFAULT_THRESHOLDS[name]
            for name in tuple(evaluator_names or ())
            if name in DEFAULT_THRESHOLDS
        }
    else:
        gate_values = dict(DEFAULT_RELEASE_GATES.get(preset, {}))
    return tuple(
        ReleaseGate(
            metric_name=metric_name,
            minimum=minimum,
            severity="high",
            description=f"{metric_name} must be >= {minimum}.",
        )
        for metric_name, minimum in gate_values.items()
    )


def _default_task(dataset: DatasetSpec, preset: str) -> TaskSpec:
    input_keys = tuple(dataset.examples[0].input.keys()) if dataset.examples else ("question",)
    output_keys = tuple(dataset.examples[0].expected_output.keys()) if dataset.examples else ("answer",)
    return TaskSpec(
        name=f"{dataset.name}_{preset}",
        description="Easy API evaluation task.",
        input_keys=input_keys or ("question",),
        output_keys=output_keys or ("answer",),
        tags=("easy", preset),
    )


def _dataset_equivalent(left: DatasetSpec, right: DatasetSpec) -> bool:
    return _dataset_signature(left) == _dataset_signature(right)


def _dataset_signature(dataset: DatasetSpec) -> dict[str, Any]:
    return {
        "name": dataset.name,
        "description": dataset.description,
        "input_schema": dataset.input_schema,
        "output_schema": dataset.output_schema,
        "source_provenance": dataset.source_provenance,
        "dataset_kind": dataset.dataset_kind,
        "version_label": dataset.version_label,
        "parent_dataset_id": dataset.parent_dataset_id,
        "metadata": dataset.metadata,
        "examples": [
            {
                "input": example.input,
                "expected_output": example.expected_output,
                "labels": example.labels,
                "split": example.split,
            }
            for example in dataset.examples
        ],
    }


def _easy_run_result(result: RunResult) -> EasyRunResult:
    summary = result.scorecard.summary
    return EasyRunResult(
        run_id=result.run.id,
        name=result.run.name,
        passed=bool(result.gate_report.get("passed", True)),
        score=float(result.scorecard.global_score),
        failure_count=int(summary.get("failure_count", 0)),
        gate_report=result.gate_report,
        raw=result,
    )


def _feedback_for(run_id: str, feedback: str | Mapping[str, Any]) -> FeedbackRecord:
    if isinstance(feedback, str):
        return FeedbackRecord(
            run_id=run_id,
            label="release_check_feedback",
            notes=feedback,
            severity="high",
            tags=("easy", "release-check"),
        )
    return FeedbackRecord(
        run_id=run_id,
        label=str(feedback.get("label", "release_check_feedback")),
        notes=str(feedback.get("notes", "")),
        severity=feedback.get("severity", "high"),  # type: ignore[arg-type]
        span_id=feedback.get("span_id"),  # type: ignore[arg-type]
        example_id=feedback.get("example_id"),  # type: ignore[arg-type]
        tags=tuple(feedback.get("tags", ("easy", "release-check"))),
        gold_override=dict(feedback.get("gold_override", {})),
    )


def _release_summary(
    *,
    passed: bool,
    baseline: EasyRunResult,
    candidate: EasyRunResult,
    comparison_id: str,
    release_decision_id: str,
    decision: str,
    regression_count: int,
) -> dict[str, Any]:
    return {
        "passed": passed,
        "decision": decision,
        "baseline_run_id": baseline.run_id,
        "candidate_run_id": candidate.run_id,
        "comparison_id": comparison_id,
        "release_decision_id": release_decision_id,
        "baseline_score": baseline.score,
        "candidate_score": candidate.score,
        "score_delta": candidate.score - baseline.score,
        "candidate_gate_report": candidate.gate_report,
        "candidate_failure_count": candidate.failure_count,
        "top_failure_categories": candidate.raw.scorecard.summary.get("failure_categories", []),
        "regression_count": regression_count,
    }

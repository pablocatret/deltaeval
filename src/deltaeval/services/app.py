"""Application service facade."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import re
from typing import Any, Sequence

from deltaeval.domain.base import new_id
from deltaeval.domain.base import serialize
from deltaeval.capabilities.evaluators import JudgeEvaluator
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.capabilities.judges import HTTPChatJudge, LLMJudgeConfigError, LLMJudgeSettings
from deltaeval.domain.ports import EvaluatorPort, ExecutionBackendPort, RegistryPort, RunJobStorePort
from deltaeval.domain.rehydrate import comparison_report_from_dict, scorecard_from_dict
from deltaeval.domain.schemas import (
    ArtifactRecord,
    DatasetExample,
    DatasetSpec,
    FeedbackRecord,
    ProductionTraceIngest,
    ReleaseGate,
    ReleaseDecisionRecord,
    RunJobRecord,
    RunRecord,
    RunSpec,
    Scorecard,
)
from deltaeval.runtime.backends import LocalPresetExecutionBackend
from deltaeval.runtime.engine import ExecutionEngine
from deltaeval.runtime.results import ComparisonResult, RunResult

MAX_NAME_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 1000
MAX_NOTES_LENGTH = 4000
MAX_TAGS = 20
MAX_DATASET_EXAMPLES = 1000
MAX_TRACE_SPANS = 500
MAX_RETRIEVAL_HITS_PER_SPAN = 50
MAX_TOOL_CALLS_PER_SPAN = 50
MAX_METADATA_KEYS = 100
MAX_PAGE_LIMIT = 200
DEFAULT_RUN_JOB_LEASE_SECONDS = 300
SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9._-]+$")
VALID_SEVERITIES = {"low", "medium", "high", "critical"}
VALID_GATE_SEVERITIES = {"low", "medium", "high", "critical"}


def summary_matches_model_version(summary: dict[str, Any], model_version: str | None) -> bool:
    if not model_version:
        return True
    model_versions = summary.get("model_versions", {})
    if isinstance(model_versions, dict):
        return model_version in {str(value) for value in model_versions.values()}
    return str(model_versions) == model_version


class ServiceError(Exception):
    code = "service_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationIssue(ServiceError):
    code = "validation_error"


class ConflictIssue(ServiceError):
    code = "conflict"


class NotFoundIssue(ServiceError):
    code = "not_found"


class CapabilityModeIssue(ServiceError):
    code = "capability_mode_blocked"


@dataclass(slots=True)
class ApplicationService:
    engine: ExecutionEngine
    registry: RegistryPort
    run_job_store: RunJobStorePort | None = None
    execution_backend: ExecutionBackendPort | None = None
    bootstrap_mutations_enabled: bool = False
    llm_judge_settings: LLMJudgeSettings | None = None

    def __post_init__(self) -> None:
        if self.execution_backend is None:
            self.execution_backend = LocalPresetExecutionBackend()
        if self.run_job_store is None:
            from deltaeval.adapters.memory import InMemoryRunJobStore

            self.run_job_store = InMemoryRunJobStore()

    def register_dataset(self, dataset: DatasetSpec) -> None:
        self.create_dataset(dataset)

    def create_dataset(self, dataset: DatasetSpec) -> DatasetSpec:
        self._validate_identifier("dataset name", dataset.name)
        self._validate_text("dataset description", dataset.description, MAX_DESCRIPTION_LENGTH)
        self._validate_dataset_examples(dataset.examples)
        self._ensure_dataset_absent(dataset.name)
        self.engine.dataset_store.save_dataset(dataset)
        self.registry.register("dataset", dataset.name, dataset)
        return dataset

    def register_evaluator(self, evaluator: EvaluatorPort) -> None:
        self._validate_identifier("evaluator name", evaluator.name)
        self._ensure_registry_name_absent("evaluator", evaluator.name)
        self.registry.register(
            "evaluator",
            evaluator.name,
            {
                "name": evaluator.name,
                "factory": "builtin",
                "label": evaluator.name.replace("_", " ").title(),
                "description": f"Built-in evaluator {evaluator.name}.",
            },
        )

    def register_runtime_preset(self, name: str, preset: dict[str, Any]) -> None:
        self._validate_identifier("runtime preset name", name)
        self._ensure_registry_name_absent("runtime_preset", name)
        self.registry.register("runtime_preset", name, preset)

    def list_evaluators(self) -> list[dict[str, Any]]:
        payload = []
        for name in self.registry.list("evaluator"):
            evaluator = self.registry.get("evaluator", name)
            if isinstance(evaluator, dict):
                payload.append(
                    {
                        "name": evaluator.get("name", name),
                        "capability_type": "evaluator",
                        "label": evaluator.get("label", name.replace("_", " ").title()),
                        "description": evaluator.get("description", ""),
                    }
                )
            else:
                payload.append(
                    {
                        "name": name,
                        "capability_type": "evaluator",
                        "label": name.replace("_", " ").title(),
                        "description": "",
                    }
                )
        return payload

    def list_runtime_presets(self) -> list[dict[str, Any]]:
        payload = []
        for name in self.registry.list("runtime_preset"):
            preset = self.registry.get("runtime_preset", name)
            payload.append(
                {
                    "name": preset.get("name", name),
                    "capability_type": "runtime_preset",
                    "mode": preset.get("mode", "static"),
                    "label": preset.get("label", name.replace("-", " ").replace("_", " ").title()),
                    "description": preset.get("description", ""),
                }
            )
        return payload

    def submit_run_spec(self, run_spec: RunSpec) -> RunSpec:
        self._validate_identifier("run spec name", run_spec.name)
        self._validate_identifier("dataset name", run_spec.dataset_name)
        self._validate_task(run_spec.task)
        self._validate_release_gates(run_spec.eval_spec.release_gates)
        self.registry.register("run_spec", run_spec.name, run_spec)
        self.registry.register("run_spec_by_id", run_spec.id, run_spec)
        return run_spec

    def run(self, run_spec: RunSpec, executor, evaluators: Sequence[EvaluatorPort], actor: str = "system") -> RunResult:
        self.submit_run_spec(run_spec)
        return self.engine.run(run_spec, executor=executor, evaluators=evaluators, actor=actor)

    def compare_scorecards(self, baseline: Scorecard, candidate: Scorecard) -> ComparisonResult:
        return self.create_comparison(baseline=baseline, candidate=candidate)

    def create_comparison(
        self,
        *,
        baseline: Scorecard | None = None,
        candidate: Scorecard | None = None,
        baseline_run_id: str | None = None,
        candidate_run_id: str | None = None,
        actor: str = "system",
    ) -> ComparisonResult:
        if baseline_run_id and candidate_run_id and baseline_run_id == candidate_run_id:
            raise ValidationIssue("Baseline and candidate runs must be different.")
        if baseline is None:
            if baseline_run_id is None:
                raise ValidationIssue("Baseline or baseline_run_id is required.")
            baseline_payload = self.get_run_scorecard(baseline_run_id)
            if baseline_payload is None:
                raise NotFoundIssue(f"No scorecard found for baseline run {baseline_run_id}.")
            baseline = scorecard_from_dict(baseline_payload)
        if candidate is None:
            if candidate_run_id is None:
                raise ValidationIssue("Candidate or candidate_run_id is required.")
            candidate_payload = self.get_run_scorecard(candidate_run_id)
            if candidate_payload is None:
                raise NotFoundIssue(f"No scorecard found for candidate run {candidate_run_id}.")
            candidate = scorecard_from_dict(candidate_payload)
        existing = self._find_existing_comparison(baseline.run_id, candidate.run_id)
        if existing is not None:
            raise ConflictIssue("A comparison for the selected baseline and candidate already exists.")
        result = self.engine.compare(baseline, candidate)
        self.registry.register("comparison", result.report.id, result.report)
        self.engine.artifact_store.save_artifact(
            ArtifactRecord(
                run_id=result.candidate.run_id,
                kind="comparison_report",
                name=result.report.id,
                payload=serialize(result.report),
            )
        )
        self.engine.audit_sink.record(actor, "comparison.created", result.candidate.run_id, {"comparison_id": result.report.id})
        return result

    def start_run(
        self,
        *,
        run_spec_name: str,
        runtime_name: str,
        evaluator_names: Sequence[str],
        actor: str = "system",
    ) -> RunResult:
        try:
            run_spec_payload = self.registry.get("run_spec", run_spec_name)
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown run spec: {run_spec_name}.") from exc
        from deltaeval.domain.rehydrate import run_spec_from_dict

        run_spec = run_spec_payload if isinstance(run_spec_payload, RunSpec) else run_spec_from_dict(run_spec_payload)
        if not isinstance(run_spec, RunSpec):
            run_spec = run_spec_from_dict(run_spec_payload)
        self._require_dataset(run_spec.dataset_name)
        evaluators = self._resolve_evaluators(evaluator_names)
        try:
            executor = self.execution_backend.create_executor(runtime_name, self.registry)
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown runtime preset: {runtime_name}.") from exc
        queued_run = self.engine.run_store.create_run(
            RunRecord(
                id=new_id("run"),
                run_spec_id=run_spec.id,
                name=run_spec.name,
                dataset_name=run_spec.dataset_name,
                status="queued",
                summary={
                    "environment": run_spec.environment,
                    "model_versions": run_spec.model_versions,
                    "runtime_name": runtime_name,
                    "evaluator_names": list(evaluator_names),
                },
                metadata=run_spec.metadata,
            )
        )
        return self.engine.run(
            run_spec,
            executor=executor,
            evaluators=evaluators,
            actor=actor,
            existing_run=queued_run,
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
    ) -> dict[str, Any]:
        if idempotency_key:
            existing = self.run_job_store.get_job_by_idempotency_key(idempotency_key)
            if existing is not None:
                return {"job": existing, "run": self._require_run(existing.run_id), "idempotent": True}
        self.submit_run_spec(run_spec)
        self._require_dataset(run_spec.dataset_name)
        self._resolve_evaluators(evaluator_names)
        try:
            self.execution_backend.create_executor(runtime_name, self.registry)
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown runtime preset: {runtime_name}.") from exc
        self._validate_run_job_options(idempotency_key=idempotency_key, max_attempts=max_attempts, timeout_seconds=timeout_seconds)
        run = self.engine.run_store.create_run(
            RunRecord(
                id=new_id("run"),
                run_spec_id=run_spec.id,
                name=run_spec.name,
                dataset_name=run_spec.dataset_name,
                status="queued",
                summary={
                    "environment": run_spec.environment,
                    "model_versions": run_spec.model_versions,
                    "runtime_name": runtime_name,
                    "evaluator_names": list(evaluator_names),
                    "run_job": True,
                },
                metadata=run_spec.metadata,
            )
        )
        job = self.run_job_store.create_job(
            RunJobRecord(
                run_id=run.id,
                run_spec_name=run_spec.name,
                runtime_name=runtime_name,
                evaluator_names=tuple(evaluator_names),
                actor=actor,
                max_attempts=max_attempts,
                idempotency_key=idempotency_key,
                timeout_seconds=timeout_seconds,
                metadata=run_spec.metadata,
            )
        )
        self.engine.audit_sink.record(actor, "run_job.enqueued", run.id, {"job_id": job.id, "idempotency_key": idempotency_key})
        return {"job": job, "run": run, "idempotent": False}

    def get_run_job(self, job_id: str) -> RunJobRecord:
        try:
            return self.run_job_store.get_job(job_id)
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown run job: {job_id}.") from exc

    def list_run_jobs(self, status: str | None = None) -> list[RunJobRecord]:
        if status is not None and status not in {"queued", "running", "completed", "failed", "cancelled"}:
            raise ValidationIssue("Run job status is invalid.")
        return self.run_job_store.list_jobs(status=status)

    def cancel_run_job(self, job_id: str, actor: str = "system") -> dict[str, Any]:
        job = self.get_run_job(job_id)
        if job.status != "queued":
            if job.status == "running":
                job = self.run_job_store.request_cancel(job.id)
                self.engine.audit_sink.record(actor, "run_job.cancel_requested", job.run_id, {"job_id": job.id})
                return {"job": job, "run": self._require_run(job.run_id)}
            raise ConflictIssue("Only queued or running run jobs can be cancelled.")
        job.status = "cancelled"
        job.ended_at = datetime.now(UTC)
        self.run_job_store.update_job(job)
        run = self._require_run(job.run_id)
        run.status = "cancelled"
        run.ended_at = job.ended_at
        run.summary = {**(run.summary or {}), "run_job_status": job.status}
        self.engine.run_store.update_run(run)
        self.engine.audit_sink.record(actor, "run_job.cancelled", run.id, {"job_id": job.id})
        return {"job": job, "run": run}

    def retry_run_job(self, job_id: str, actor: str = "system") -> dict[str, Any]:
        job = self.get_run_job(job_id)
        if job.status != "failed":
            raise ConflictIssue("Only failed run jobs can be retried.")
        if job.attempts >= job.max_attempts:
            job.max_attempts = job.attempts + 1
        job.status = "queued"
        job.last_error = None
        job.ended_at = None
        self._clear_job_lease_state(job)
        self.run_job_store.update_job(job)
        run = self._require_run(job.run_id)
        run.status = "queued"
        run.ended_at = None
        run.summary = {**(run.summary or {}), "run_job_status": job.status}
        self.engine.run_store.update_run(run)
        self.engine.audit_sink.record(actor, "run_job.retried", run.id, {"job_id": job.id, "attempts": job.attempts})
        return {"job": job, "run": run}

    def process_next_run_job(self, *, lease_seconds: int = DEFAULT_RUN_JOB_LEASE_SECONDS) -> dict[str, Any]:
        job = self.run_job_store.claim_next_queued(lease_seconds=lease_seconds)
        if job is None:
            return {"processed": False, "job": None, "run": None, "scorecard": None, "gate_report": None, "error": None}
        if job.cancel_requested_at is not None:
            job.status = "cancelled"
            job.ended_at = datetime.now(UTC)
            self.run_job_store.update_job(job)
            run = self._require_run(job.run_id)
            run.status = "cancelled"
            run.ended_at = job.ended_at
            run.summary = {**(run.summary or {}), "run_job_status": job.status, "cancel_requested_at": job.cancel_requested_at.isoformat()}
            self.engine.run_store.update_run(run)
            self.engine.audit_sink.record(job.actor, "run_job.cancelled_before_execution", run.id, {"job_id": job.id})
            return {"processed": True, "job": job, "run": run, "scorecard": None, "gate_report": None, "error": None}
        run = self._require_run(job.run_id)
        run.status = "running"
        run.started_at = job.started_at
        run.summary = {**(run.summary or {}), "run_job_status": job.status, "run_job_attempts": job.attempts}
        self.engine.run_store.update_run(run)
        self.engine.audit_sink.record(job.actor, "run_job.started", run.id, {"job_id": job.id, "attempts": job.attempts})
        try:
            self.run_job_store.heartbeat_job(job.id, lease_seconds=lease_seconds)
            run_spec = self._resolve_run_spec(job.run_spec_name)
            evaluators = self._resolve_evaluators(job.evaluator_names)
            executor = self.execution_backend.create_executor(job.runtime_name, self.registry)
            result = self.engine.run(
                run_spec,
                executor=executor,
                evaluators=evaluators,
                actor=job.actor,
                existing_run=run,
            )
            job = self.run_job_store.heartbeat_job(job.id, lease_seconds=lease_seconds)
        except Exception as exc:
            run = self._require_run(job.run_id)
            now = datetime.now(UTC)
            job.last_error = str(exc)
            job.ended_at = now
            if job.attempts < job.max_attempts:
                job.status = "queued"
                run.status = "queued"
                run.ended_at = None
                self._clear_job_lease_state(job)
                audit_action = "run_job.retry_queued"
            else:
                job.status = "failed"
                run.status = "failed"
                run.ended_at = now
                audit_action = "run_job.failed"
            run.summary = {**(run.summary or {}), "run_job_status": job.status, "run_job_attempts": job.attempts, "last_error": job.last_error}
            self.engine.run_store.update_run(run)
            self.run_job_store.update_job(job)
            self.engine.audit_sink.record(job.actor, audit_action, run.id, {"job_id": job.id, "error": str(exc), "attempts": job.attempts})
            return {"processed": True, "job": job, "run": run, "scorecard": None, "gate_report": None, "error": str(exc)}
        job = self.get_run_job(job.id)
        if job.timeout_seconds is not None and job.claimed_at is not None:
            elapsed = (datetime.now(UTC) - job.claimed_at).total_seconds()
            if elapsed > job.timeout_seconds:
                return self._fail_processed_job(job, "Run job timed out.", actor=job.actor)
        job.status = "completed"
        job.last_error = None
        job.ended_at = datetime.now(UTC)
        self.run_job_store.update_job(job)
        result.run.summary = {**(result.run.summary or {}), "run_job_status": job.status, "run_job_attempts": job.attempts}
        self.engine.run_store.update_run(result.run)
        self.engine.audit_sink.record(job.actor, "run_job.completed", result.run.id, {"job_id": job.id, "scorecard_id": result.scorecard.id})
        return {
            "processed": True,
            "job": job,
            "run": result.run,
            "scorecard": result.scorecard,
            "gate_report": result.gate_report,
            "error": None,
        }

    def recover_stale_run_jobs(self, actor: str = "system") -> dict[str, Any]:
        recovered = self.run_job_store.recover_stale_running_jobs()
        jobs = []
        for job in recovered:
            run = self._require_run(job.run_id)
            run.status = job.status
            run.ended_at = job.ended_at
            run.summary = {**(run.summary or {}), "run_job_status": job.status, "last_error": job.last_error}
            self.engine.run_store.update_run(run)
            self.engine.audit_sink.record(actor, "run_job.recovered_stale", run.id, {"job_id": job.id, "status": job.status})
            jobs.append(serialize(job))
        return {"recovered": len(jobs), "jobs": jobs}

    def _fail_processed_job(self, job: RunJobRecord, error: str, *, actor: str) -> dict[str, Any]:
        run = self._require_run(job.run_id)
        now = datetime.now(UTC)
        job.last_error = error
        job.ended_at = now
        if job.attempts < job.max_attempts:
            job.status = "queued"
            run.status = "queued"
            run.ended_at = None
            self._clear_job_lease_state(job)
            audit_action = "run_job.retry_queued"
        else:
            job.status = "failed"
            run.status = "failed"
            run.ended_at = now
            audit_action = "run_job.failed"
        run.summary = {**(run.summary or {}), "run_job_status": job.status, "run_job_attempts": job.attempts, "last_error": job.last_error}
        self.engine.run_store.update_run(run)
        self.run_job_store.update_job(job)
        self.engine.audit_sink.record(actor, audit_action, run.id, {"job_id": job.id, "error": error, "attempts": job.attempts})
        return {"processed": True, "job": job, "run": run, "scorecard": None, "gate_report": None, "error": error}

    def _clear_job_lease_state(self, job: RunJobRecord) -> None:
        job.claimed_at = None
        job.heartbeat_at = None
        job.lease_expires_at = None

    def list_runs(
        self,
        *,
        environment: str | None = None,
        dataset_name: str | None = None,
        status: str | None = None,
        model_version: str | None = None,
    ) -> list[dict]:
        runs = self.engine.run_store.list_runs()
        filtered = []
        for run in runs:
            if dataset_name and run.dataset_name != dataset_name:
                continue
            if status and run.status != status:
                continue
            summary = run.summary or {}
            if environment and summary.get("environment") != environment:
                continue
            if not summary_matches_model_version(summary, model_version):
                continue
            filtered.append(run)
        payload = []
        for run in filtered:
            row = serialize(run)
            row["artifact_count"] = len(run.artifact_ids)
            row["trace_count"] = len(run.trace_ids)
            row["failure_count"] = (run.summary or {}).get("failure_count", 0)
            row["gate_passed"] = (run.summary or {}).get("gate_passed")
            row["global_score"] = (run.summary or {}).get("global_score")
            payload.append(row)
        return payload

    def get_run_detail(self, run_id: str) -> dict:
        run = self._require_run(run_id)
        scorecard = self.get_run_scorecard(run_id)
        return {
            "run": serialize(run),
            "traces": [serialize(span) for span in self.engine.trace_store.get_spans(run_id)],
            "artifacts": [serialize(item) for item in self.engine.artifact_store.list_artifacts(run_id)],
            "feedback": [serialize(item) for item in self.engine.feedback_store.list_feedback(run_id)],
            "scorecard": serialize(scorecard) if scorecard else None,
        }

    def get_run_scorecard(self, run_id: str) -> dict[str, Any] | None:
        artifacts = self.engine.artifact_store.list_artifacts(run_id)
        for artifact in artifacts:
            if artifact.kind == "scorecard":
                return artifact.payload
        return None

    def get_run_record(self, run_id: str) -> RunRecord:
        return self._require_run(run_id)

    def get_run_traces(self, run_id: str) -> dict[str, Any]:
        spans = self.engine.trace_store.get_spans(run_id)
        span_map = {span.id: {**serialize(span), "children": []} for span in spans}
        roots = []
        for span in spans:
            node = span_map[span.id]
            if span.parent_span_id and span.parent_span_id in span_map:
                span_map[span.parent_span_id]["children"].append(node)
            else:
                roots.append(node)
        return {"run_id": run_id, "spans": roots}

    def list_trace_spans(self, run_id: str, *, kind: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        self._require_run(run_id)
        list_rows = getattr(self.engine.trace_store, "list_span_rows", None)
        if list_rows is not None:
            rows = list_rows(run_id=run_id, kind=kind, status=status)
            if rows:
                return rows
        return [
            serialize(span)
            for span in self.engine.trace_store.get_spans(run_id)
            if (kind is None or span.kind == kind) and (status is None or span.status == status)
        ]

    def list_retrieval_hits(self, run_id: str) -> list[dict[str, Any]]:
        self._require_run(run_id)
        list_rows = getattr(self.engine.trace_store, "list_retrieval_hit_rows", None)
        if list_rows is not None:
            rows = list_rows(run_id=run_id)
            if rows:
                return rows
        hits = []
        for span in self.engine.trace_store.get_spans(run_id):
            for hit in span.retrieval_hits:
                hits.append({**serialize(hit), "run_id": run_id, "span_id": span.id})
        return hits

    def list_tool_calls(self, run_id: str, *, tool_name: str | None = None, success: bool | None = None) -> list[dict[str, Any]]:
        self._require_run(run_id)
        list_rows = getattr(self.engine.trace_store, "list_tool_call_rows", None)
        if list_rows is not None:
            rows = list_rows(run_id=run_id, tool_name=tool_name, success=success)
            if rows:
                return rows
        tools = []
        for span in self.engine.trace_store.get_spans(run_id):
            for tool in span.tool_calls:
                if tool_name is not None and tool.tool_name != tool_name:
                    continue
                if success is not None and tool.success is not success:
                    continue
                tools.append({**serialize(tool), "run_id": run_id, "span_id": span.id})
        return tools

    def list_usage(self, run_id: str) -> list[dict[str, Any]]:
        self._require_run(run_id)
        list_rows = getattr(self.engine.trace_store, "list_usage_rows", None)
        if list_rows is not None:
            rows = list_rows(run_id=run_id)
            if rows:
                return rows
        return [
            {"span_id": span.id, "run_id": run_id, "kind": span.kind, "cost": span.cost, "tokens": span.tokens}
            for span in self.engine.trace_store.get_spans(run_id)
        ]

    def list_judge_decisions(self, run_id: str, *, judge_name: str | None = None) -> list[dict[str, Any]]:
        self._require_run(run_id)
        list_rows = getattr(self.engine.analytics_store, "list_judge_decision_rows", None)
        if list_rows is not None:
            rows = list_rows(run_id=run_id, judge_name=judge_name)
            if rows:
                return rows
        scorecard = self.get_run_scorecard(run_id)
        if not scorecard:
            return []
        return [
            serialize(decision)
            for decision in scorecard_from_dict(scorecard).judge_decisions
            if judge_name is None or decision.judge_name == judge_name
        ]

    def list_datasets(self) -> list[dict]:
        payload = []
        for item in self.engine.dataset_store.list_datasets():
            payload.append(
                {
                    "id": item.id,
                    "name": item.name,
                    "description": item.description,
                    "dataset_kind": item.dataset_kind,
                    "version_label": item.version_label,
                    "example_count": len(item.examples),
                    "parent_dataset_id": item.parent_dataset_id,
                    "metadata": item.metadata,
                }
            )
        return payload

    def get_dataset_detail(self, name: str) -> dict:
        dataset = self._require_dataset(name)
        examples_by_split: dict[str, int] = {}
        for example in dataset.examples:
            examples_by_split[example.split] = examples_by_split.get(example.split, 0) + 1
        return {
            "dataset": serialize(dataset),
            "stats": {
                "example_count": len(dataset.examples),
                "splits": examples_by_split,
                "dataset_kind": dataset.dataset_kind,
                "version_label": dataset.version_label,
            },
        }

    def list_failures(self, *, dataset_name: str | None = None, environment: str | None = None) -> list[dict]:
        failures: dict[str, dict[str, Any]] = {}
        for run in self.engine.run_store.list_runs():
            if dataset_name and run.dataset_name != dataset_name:
                continue
            if environment and (run.summary or {}).get("environment") != environment:
                continue
            scorecard = self.get_run_scorecard(run.id)
            if not scorecard:
                continue
            for failure in scorecard.get("failures", []):
                category = failure.get("category") or "uncategorized"
                bucket = failures.setdefault(
                    category,
                    {"category": category, "count": 0, "run_ids": [], "metrics": set(), "examples": set()},
                )
                bucket["count"] += 1
                bucket["run_ids"].append(run.id)
                if failure.get("metric_name"):
                    bucket["metrics"].add(failure["metric_name"])
                for example_id in failure.get("example_ids", []):
                    bucket["examples"].add(example_id)
        result = []
        for item in failures.values():
            result.append(
                {
                    "category": item["category"],
                    "count": item["count"],
                    "run_ids": item["run_ids"],
                    "metrics": sorted(item["metrics"]),
                    "example_ids": sorted(item["examples"]),
                }
            )
        return sorted(result, key=lambda item: (-item["count"], item["category"]))

    def list_release_gates(self, run_id: str) -> list[dict]:
        scorecard = self.get_run_scorecard(run_id)
        run = self._require_run(run_id)
        if not scorecard:
            return []
        if "gate_evaluations" in run.summary:
            return run.summary["gate_evaluations"]
        return []

    def list_comparisons(self) -> list[dict]:
        list_rows = getattr(self.registry, "list_comparison_rows", None)
        if list_rows is not None:
            rows = list_rows()
            if rows:
                return rows
        payloads = []
        for name in self.registry.list("comparison"):
            payload = self.registry.get("comparison", name)
            report = comparison_report_from_dict(payload) if isinstance(payload, dict) else payload
            payloads.append(serialize(report))
        return payloads

    def get_comparison_detail(self, comparison_id: str) -> dict:
        payload = self.registry.get("comparison", comparison_id)
        report = comparison_report_from_dict(payload) if isinstance(payload, dict) else payload
        return serialize(report)

    def list_comparison_deltas(self, comparison_id: str) -> list[dict[str, Any]]:
        get_rows = getattr(self.registry, "list_comparison_delta_rows", None)
        if get_rows is not None:
            rows = get_rows(comparison_id)
            if rows:
                return rows
        return self.get_comparison_detail(comparison_id).get("deltas", [])

    def list_release_control(self) -> list[dict]:
        payload = []
        for run in self.engine.run_store.list_runs():
            gates = (run.summary or {}).get("gate_evaluations", [])
            gate_passed = (run.summary or {}).get("gate_passed")
            gate_status = "pending" if gate_passed is None else "passed" if gate_passed else "blocked"
            decisions = self.engine.analytics_store.list_release_decisions(run_id=run.id)
            latest_decision = serialize(decisions[0]) if decisions else None
            payload.append(
                {
                    "run_id": run.id,
                    "run_name": run.name,
                    "dataset_name": run.dataset_name,
                    "gate_passed": gate_passed,
                    "gate_status": gate_status,
                    "global_score": (run.summary or {}).get("global_score"),
                    "failure_count": (run.summary or {}).get("failure_count", 0),
                    "gates": gates,
                    "latest_decision": latest_decision,
                }
            )
        return payload

    def list_run_metric_results(
        self,
        run_id: str,
        *,
        metric_name: str | None = None,
        severity: str | None = None,
        passed: bool | None = None,
    ) -> list[dict[str, Any]]:
        self._require_run(run_id)
        metrics = self.engine.analytics_store.list_metric_results(
            run_id=run_id,
            metric_name=metric_name,
            severity=severity,
            passed=passed,
        )
        if not metrics:
            scorecard = self.get_run_scorecard(run_id)
            if scorecard:
                metrics = [
                    item
                    for item in scorecard_from_dict(scorecard).metric_results
                    if (metric_name is None or item.metric_name == metric_name)
                    and (severity is None or item.severity == severity)
                    and (passed is None or item.passed is passed)
                ]
        return [serialize(metric) for metric in metrics]

    def list_run_failure_modes(
        self,
        run_id: str,
        *,
        category: str | None = None,
        severity: str | None = None,
        metric_name: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_run(run_id)
        failures = self.engine.analytics_store.list_failure_modes(
            run_id=run_id,
            category=category,
            severity=severity,
            metric_name=metric_name,
        )
        if not failures:
            scorecard = self.get_run_scorecard(run_id)
            if scorecard:
                failures = [
                    item
                    for item in scorecard_from_dict(scorecard).failures
                    if (category is None or item.category == category)
                    and (severity is None or item.severity == severity)
                    and (metric_name is None or item.metric_name == metric_name)
                ]
        return [serialize(failure) for failure in failures]

    def create_release_decision(
        self,
        *,
        run_id: str,
        decision: str,
        actor: str = "system",
        scorecard_id: str | None = None,
        policy_version: str = "v1",
        reviewer: str | None = None,
        notes: str = "",
        override_reason: str = "",
    ) -> ReleaseDecisionRecord:
        run = self._require_run(run_id)
        if decision not in {"approved", "blocked", "override"}:
            raise ValidationIssue("Release decision must be approved, blocked, or override.")
        if decision == "override" and not override_reason.strip():
            raise ValidationIssue("Override release decisions require an override_reason.")
        self._validate_text("release decision notes", notes, MAX_NOTES_LENGTH)
        self._validate_text("release decision override reason", override_reason, MAX_NOTES_LENGTH)
        gate_report = {
            "passed": (run.summary or {}).get("gate_passed"),
            "evaluations": (run.summary or {}).get("gate_evaluations", []),
        }
        record = ReleaseDecisionRecord(
            run_id=run.id,
            scorecard_id=scorecard_id or run.scorecard_id,
            decision=decision,
            policy_version=policy_version or "v1",
            reviewer=reviewer or actor,
            notes=notes,
            override_reason=override_reason,
            gate_passed=(run.summary or {}).get("gate_passed"),
            gate_report=gate_report,
        )
        created = self.engine.analytics_store.create_release_decision(record)
        self.engine.audit_sink.record(actor, "release_decision.created", run.id, {"decision_id": created.id, "decision": created.decision})
        return created

    def list_release_decisions(self, *, run_id: str | None = None, decision: str | None = None) -> list[dict[str, Any]]:
        if run_id is not None:
            self._require_run(run_id)
        if decision is not None and decision not in {"approved", "blocked", "override"}:
            raise ValidationIssue("Release decision filter is invalid.")
        return [serialize(item) for item in self.engine.analytics_store.list_release_decisions(run_id=run_id, decision=decision)]

    def get_release_decision(self, decision_id: str) -> dict[str, Any]:
        try:
            return serialize(self.engine.analytics_store.get_release_decision(decision_id))
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown release decision: {decision_id}.") from exc

    def submit_feedback(self, feedback: FeedbackRecord, actor: str = "system") -> FeedbackRecord:
        self._require_run(feedback.run_id)
        self._validate_identifier("feedback label", feedback.label)
        self._validate_text("feedback notes", feedback.notes, MAX_NOTES_LENGTH)
        if feedback.severity not in VALID_SEVERITIES:
            raise ValidationIssue("Feedback severity is invalid.")
        if len(feedback.tags) > MAX_TAGS:
            raise ValidationIssue(f"Feedback tags cannot exceed {MAX_TAGS}.")
        if self._feedback_exists(feedback):
            raise ConflictIssue("An identical feedback record already exists for this run.")
        created = self.engine.ingest_feedback(feedback)
        self.engine.audit_sink.record(actor, "feedback.created", feedback.run_id, {"feedback_id": created.id})
        return created

    def ingest_production_trace(self, ingest: ProductionTraceIngest, actor: str = "system") -> dict:
        if not ingest.trace:
            raise ValidationIssue("At least one span is required to ingest a production trace.")
        self._validate_text("production trace source", ingest.source, MAX_NAME_LENGTH)
        if len(ingest.trace) > MAX_TRACE_SPANS:
            raise ValidationIssue(f"Production trace span count cannot exceed {MAX_TRACE_SPANS}.")
        for span in ingest.trace:
            self._validate_identifier("trace run id", span.run_id)
            self._validate_text("trace span name", span.name, MAX_NAME_LENGTH)
            if len(span.tool_calls) > MAX_TOOL_CALLS_PER_SPAN:
                raise ValidationIssue(f"Tool call count per span cannot exceed {MAX_TOOL_CALLS_PER_SPAN}.")
            if len(span.retrieval_hits) > MAX_RETRIEVAL_HITS_PER_SPAN:
                raise ValidationIssue(f"Retrieval hit count per span cannot exceed {MAX_RETRIEVAL_HITS_PER_SPAN}.")
            self._validate_metadata_size(span.input_payload)
            self._validate_metadata_size(span.output_payload)
        self.registry.register("production_trace", ingest.id, ingest)
        self.engine.trace_store.save_spans(ingest.trace)
        self.engine.audit_sink.record(actor, "trace.ingested", ingest.id, {"source": ingest.source, "span_count": len(ingest.trace)})
        return {"ingested": len(ingest.trace), "source": ingest.source}

    def materialize_dataset_from_production(
        self,
        *,
        source_trace_ids: Sequence[str],
        name: str,
        parent_dataset_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        actor: str = "system",
    ) -> DatasetSpec:
        self._validate_identifier("dataset name", name)
        self._ensure_dataset_absent(name)
        if not source_trace_ids:
            raise ValidationIssue("At least one source trace id is required.")
        examples = []
        for run_id in source_trace_ids:
            spans = self.engine.trace_store.get_spans(run_id)
            if not spans:
                raise NotFoundIssue(f"Unknown source trace id: {run_id}.")
            for span in spans:
                if span.kind != "run":
                    continue
                examples.append(
                    DatasetExample(
                        input=span.input_payload,
                        expected_output=span.output_payload,
                        labels={"source_run_id": run_id, "materialized_from": "production_trace"},
                        split="shadow",
                    )
                )
        if not examples:
            raise ValidationIssue("Materialization produced no runnable examples.")
        dataset = DatasetSpec(
            name=name,
            description="Materialized from production traces.",
            input_schema={},
            output_schema={},
            examples=examples,
            source_provenance={"type": "production_trace", "source_trace_ids": list(source_trace_ids)},
            dataset_kind="production_derived",
            version_label="shadow-v1",
            parent_dataset_id=parent_dataset_id,
            metadata=dict(metadata or {}),
        )
        self.register_dataset(dataset)
        self.engine.audit_sink.record(actor, "dataset.materialized", dataset.id, {"dataset_name": dataset.name, "source_trace_ids": list(source_trace_ids)})
        return dataset

    def start_shadow_eval(
        self,
        *,
        source_trace_ids: Sequence[str],
        dataset_name: str,
        run_spec_name: str,
        runtime_name: str,
        evaluator_names: Sequence[str],
        actor: str = "system",
    ) -> dict[str, Any]:
        dataset = self.materialize_dataset_from_production(source_trace_ids=source_trace_ids, name=dataset_name, actor=actor)
        run_spec_payload = self.registry.get("run_spec", run_spec_name)
        from deltaeval.domain.rehydrate import run_spec_from_dict

        run_spec = run_spec_payload if isinstance(run_spec_payload, RunSpec) else run_spec_from_dict(run_spec_payload)
        derived_run_spec = RunSpec(
            name=f"{run_spec.name}-shadow",
            task=run_spec.task,
            dataset_name=dataset.name,
            eval_spec=run_spec.eval_spec,
            pipeline=run_spec.pipeline,
            agent=run_spec.agent,
            environment=run_spec.environment,
            seed=run_spec.seed,
            model_versions=run_spec.model_versions,
            input_overrides=run_spec.input_overrides,
        )
        self.submit_run_spec(derived_run_spec)
        result = self.start_run(
            run_spec_name=derived_run_spec.name,
            runtime_name=runtime_name,
            evaluator_names=evaluator_names,
            actor=actor,
        )
        return {
            "dataset": serialize(dataset),
            "run": serialize(result.run),
            "scorecard": serialize(result.scorecard),
            "gate_report": result.gate_report,
        }

    def replay_run(
        self,
        *,
        baseline: Scorecard,
        run_spec: RunSpec,
        executor,
        evaluators: Sequence[EvaluatorPort],
        actor: str = "system",
    ) -> dict[str, Any]:
        result = self.run(run_spec, executor=executor, evaluators=evaluators, actor=actor)
        comparison = self.create_comparison(baseline=baseline, candidate=result.scorecard, actor=actor)
        return {
            "run": serialize(result.run),
            "scorecard": serialize(result.scorecard),
            "comparison": serialize(comparison.report),
            "gate_report": result.gate_report,
        }

    def start_replay(
        self,
        *,
        baseline_run_id: str,
        run_spec_name: str,
        runtime_name: str,
        evaluator_names: Sequence[str],
        actor: str = "system",
    ) -> dict[str, Any]:
        baseline_payload = self.get_run_scorecard(baseline_run_id)
        if baseline_payload is None:
            raise NotFoundIssue(f"No scorecard found for baseline run {baseline_run_id}.")
        result = self.start_run(
            run_spec_name=run_spec_name,
            runtime_name=runtime_name,
            evaluator_names=evaluator_names,
            actor=actor,
        )
        comparison = self.create_comparison(
            baseline=scorecard_from_dict(baseline_payload),
            candidate=result.scorecard,
            actor=actor,
        )
        return {
            "run": serialize(result.run),
            "scorecard": serialize(result.scorecard),
            "comparison": serialize(comparison.report),
            "gate_report": result.gate_report,
        }

    def _resolve_evaluators(self, evaluator_names: Sequence[str]) -> list[EvaluatorPort]:
        if not evaluator_names:
            raise ValidationIssue("At least one evaluator is required.")
        evaluators: list[EvaluatorPort] = []
        for name in dict.fromkeys(evaluator_names):
            try:
                evaluator = self.registry.get("evaluator", name)
            except KeyError as exc:
                raise NotFoundIssue(f"Unknown evaluator: {name}.") from exc
            if isinstance(evaluator, dict):
                factory_name = evaluator.get("factory", "builtin")
                if factory_name == "configured_llm_judge":
                    if self.llm_judge_settings is None or not self.llm_judge_settings.configured:
                        configuration_error = self.llm_judge_settings.configuration_error() if self.llm_judge_settings is not None else None
                        if configuration_error:
                            raise ValidationIssue(configuration_error)
                        raise ValidationIssue(
                            "llm_judge_score is registered but the external LLM judge is not configured. "
                            "Set DELTAEVAL_LLM_JUDGE_ENABLED=true, DELTAEVAL_LLM_JUDGE_BASE_URL, "
                            "DELTAEVAL_LLM_JUDGE_API_KEY, and DELTAEVAL_LLM_JUDGE_MODEL."
                        )
                    try:
                        evaluator = JudgeEvaluator(HTTPChatJudge(settings=self.llm_judge_settings), metric_name="llm_judge_score")
                    except LLMJudgeConfigError as exc:
                        raise ValidationIssue(str(exc)) from exc
                    evaluators.append(evaluator)
                    continue
                if factory_name != "builtin":
                    raise ValidationIssue(f"Unsupported evaluator factory: {factory_name}.")
                evaluators.append(create_builtin_evaluator(evaluator.get("name", name)))
                continue
            if not isinstance(evaluator, EvaluatorPort):
                raise ValidationIssue(f"Registry entry {name} is not a valid evaluator.")
            evaluators.append(evaluator)
        return evaluators

    def _resolve_run_spec(self, run_spec_name: str) -> RunSpec:
        try:
            run_spec_payload = self.registry.get("run_spec", run_spec_name)
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown run spec: {run_spec_name}.") from exc
        from deltaeval.domain.rehydrate import run_spec_from_dict

        if isinstance(run_spec_payload, RunSpec):
            return run_spec_payload
        return run_spec_from_dict(run_spec_payload)

    def list_feedback(self, run_id: str) -> list[dict[str, Any]]:
        self._require_run(run_id)
        return [serialize(item) for item in self.engine.feedback_store.list_feedback(run_id)]

    def list_rag_gold_candidates(
        self,
        run_id: str,
        *,
        example_id: str | None = None,
        min_score: float = 0.0,
    ) -> list[dict[str, Any]]:
        run = self._require_run(run_id)
        if min_score < 0:
            raise ValidationIssue("min_score cannot be negative.")
        try:
            source_examples = {example.id: example for example in self._require_dataset(run.dataset_name).examples}
        except NotFoundIssue:
            source_examples = {}
        spans = self.engine.trace_store.get_spans(run_id)
        if not spans:
            raise NotFoundIssue(f"No traces found for run: {run_id}.")
        retrieval_by_parent: dict[str, list[Any]] = {}
        for span in spans:
            if span.parent_span_id and span.retrieval_hits:
                retrieval_by_parent.setdefault(span.parent_span_id, []).extend(span.retrieval_hits)
        feedback_by_example = self._feedback_by_example(run_id)
        candidates = []
        for span in spans:
            if span.kind != "run":
                continue
            span_example_id = self._span_example_id(span)
            if example_id and span_example_id != example_id:
                continue
            expected_terms = self._candidate_expected_terms(span, source_examples.get(span_example_id or ""))
            hits = list(span.retrieval_hits) or retrieval_by_parent.get(span.id, [])
            for hit in sorted(hits, key=lambda item: item.rank):
                if hit.score < min_score:
                    continue
                supporting_terms = sorted(expected_terms & self._content_terms(hit.text))
                selected = hit.attributed or bool(supporting_terms)
                candidates.append(
                    {
                        "run_id": run_id,
                        "example_id": span_example_id,
                        "span_id": span.id,
                        "candidate_id": f"{span_example_id or span.id}:{hit.document_id}:{hit.chunk_id or hit.rank}",
                        "selected": selected,
                        "selection_reason": "attributed" if hit.attributed else "term_overlap" if supporting_terms else "unselected",
                        "supporting_terms": supporting_terms,
                        "hit": serialize(hit),
                        "feedback": [serialize(item) for item in feedback_by_example.get(span_example_id or "", [])],
                    }
                )
        return candidates

    def materialize_rag_gold_dataset(
        self,
        *,
        run_id: str,
        name: str,
        include_attributed_only: bool = False,
        min_score: float = 0.0,
        parent_dataset_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        actor: str = "system",
    ) -> DatasetSpec:
        run = self._require_run(run_id)
        self._validate_identifier("dataset name", name)
        self._ensure_dataset_absent(name)
        source_dataset = self._require_dataset(run.dataset_name)
        candidates = self.list_rag_gold_candidates(run_id, min_score=min_score)
        selected_by_example: dict[str, list[dict[str, Any]]] = {}
        for candidate in candidates:
            if include_attributed_only and candidate["selection_reason"] != "attributed":
                continue
            if not candidate["selected"]:
                continue
            candidate_example_id = candidate.get("example_id")
            if candidate_example_id:
                selected_by_example.setdefault(candidate_example_id, []).append(candidate["hit"])
        feedback_by_example = self._feedback_by_example(run_id)
        examples = []
        for example in source_dataset.examples:
            gold_chunks = selected_by_example.get(example.id, [])
            if not gold_chunks:
                continue
            expected_output = dict(example.expected_output)
            for feedback in feedback_by_example.get(example.id, []):
                override = dict(feedback.gold_override)
                if isinstance(override.get("expected_output"), dict):
                    expected_output.update(override["expected_output"])
                else:
                    expected_output.update(override)
            labels = {
                **example.labels,
                "gold_chunks": gold_chunks,
                "source_run_id": run_id,
                "source_dataset_name": source_dataset.name,
                "materialized_from": "rag_gold_curation",
                "curation_feedback_ids": [feedback.id for feedback in feedback_by_example.get(example.id, [])],
            }
            examples.append(
                DatasetExample(
                    input=dict(example.input),
                    expected_output=expected_output,
                    labels=labels,
                    split=example.split,
                )
            )
        if not examples:
            raise ValidationIssue("RAG gold materialization produced no examples with selected retrieval evidence.")
        dataset = DatasetSpec(
            name=name,
            description=f"RAG gold dataset curated from run {run_id}.",
            input_schema=dict(source_dataset.input_schema),
            output_schema=dict(source_dataset.output_schema),
            examples=examples,
            source_provenance={
                "type": "rag_gold_curation",
                "source_run_id": run_id,
                "source_dataset_name": source_dataset.name,
                "include_attributed_only": include_attributed_only,
                "min_score": min_score,
            },
            dataset_kind="gold",
            version_label=f"rag-gold-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}",
            parent_dataset_id=parent_dataset_id or source_dataset.id,
            metadata=dict(metadata or {}),
        )
        self.register_dataset(dataset)
        self.engine.audit_sink.record(actor, "dataset.rag_gold_materialized", dataset.id, {"dataset_name": dataset.name, "run_id": run_id, "example_count": len(examples)})
        return dataset

    def paginate_items(self, items: Sequence[dict[str, Any]], *, limit: int = 50, offset: int = 0, sort: str | None = None) -> dict[str, Any]:
        if limit < 1 or limit > MAX_PAGE_LIMIT:
            raise ValidationIssue(f"Limit must be between 1 and {MAX_PAGE_LIMIT}.")
        if offset < 0:
            raise ValidationIssue("Offset must be greater than or equal to 0.")
        ordered = list(items)
        if sort:
            reverse = sort.startswith("-")
            sort_key = sort[1:] if reverse else sort
            ordered.sort(key=lambda item: str(item.get(sort_key, "")), reverse=reverse)
        total = len(ordered)
        page_items = ordered[offset : offset + limit]
        next_offset = offset + limit if offset + limit < total else None
        return {
            "items": page_items,
            "page": {
                "limit": limit,
                "offset": offset,
                "total": total,
                "next_offset": next_offset,
            },
        }

    def _validate_identifier(self, field_name: str, value: str) -> None:
        if not value or not value.strip():
            raise ValidationIssue(f"{field_name.capitalize()} is required.")
        if len(value) > MAX_NAME_LENGTH:
            raise ValidationIssue(f"{field_name.capitalize()} exceeds the maximum length of {MAX_NAME_LENGTH}.")
        if not SAFE_IDENTIFIER.match(value):
            raise ValidationIssue(f"{field_name.capitalize()} contains unsupported characters.")

    def _validate_text(self, field_name: str, value: str | None, limit: int) -> None:
        if value is None:
            return
        if len(value) > limit:
            raise ValidationIssue(f"{field_name.capitalize()} exceeds the maximum length of {limit}.")

    def _validate_dataset_examples(self, examples: Sequence[DatasetExample]) -> None:
        if not examples:
            raise ValidationIssue("At least one dataset example is required.")
        if len(examples) > MAX_DATASET_EXAMPLES:
            raise ValidationIssue(f"Dataset example count cannot exceed {MAX_DATASET_EXAMPLES}.")
        for example in examples:
            self._validate_metadata_size(example.input)
            self._validate_metadata_size(example.expected_output)
            self._validate_metadata_size(example.labels)

    def _validate_task(self, task) -> None:
        self._validate_identifier("task name", task.name)
        self._validate_text("task description", task.description, MAX_DESCRIPTION_LENGTH)
        if not task.input_keys or not task.output_keys:
            raise ValidationIssue("Task input_keys and output_keys are required.")

    def _validate_release_gates(self, gates: Sequence[ReleaseGate]) -> None:
        for gate in gates:
            self._validate_identifier("release gate metric name", gate.metric_name)
            if gate.minimum is None and gate.maximum is None:
                raise ValidationIssue("Release gates require a minimum or maximum threshold.")
            if gate.minimum is not None and gate.maximum is not None and gate.minimum > gate.maximum:
                raise ValidationIssue("Release gate minimum cannot be greater than maximum.")
            if gate.severity not in VALID_GATE_SEVERITIES:
                raise ValidationIssue("Release gate severity is invalid.")
            self._validate_text("release gate description", gate.description, MAX_DESCRIPTION_LENGTH)

    def _validate_metadata_size(self, payload: dict[str, Any] | None) -> None:
        if payload is None:
            return
        if len(payload) > MAX_METADATA_KEYS:
            raise ValidationIssue(f"Metadata objects cannot exceed {MAX_METADATA_KEYS} top-level keys.")

    def _feedback_by_example(self, run_id: str) -> dict[str, list[FeedbackRecord]]:
        grouped: dict[str, list[FeedbackRecord]] = {}
        for feedback in self.engine.feedback_store.list_feedback(run_id):
            if feedback.example_id:
                grouped.setdefault(feedback.example_id, []).append(feedback)
        return grouped

    @staticmethod
    def _span_example_id(span: Any) -> str | None:
        for event in span.events:
            if event.get("example_id"):
                return str(event["example_id"])
        if isinstance(span.name, str) and span.name.startswith("example:"):
            return span.name.split(":", 1)[1]
        return None

    @staticmethod
    def _content_terms(text: str) -> set[str]:
        stopwords = {"a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was", "with"}
        normalized = "".join(char.lower() if char.isalnum() else " " for char in text)
        return {token for token in normalized.split() if token not in stopwords and len(token) > 2}

    @classmethod
    def _flatten_candidate_text(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, (int, float, bool)):
            return [str(value)]
        if isinstance(value, dict):
            return [item for nested in value.values() for item in cls._flatten_candidate_text(nested)]
        if isinstance(value, (list, tuple, set)):
            return [item for nested in value for item in cls._flatten_candidate_text(nested)]
        return [str(value)]

    def _candidate_expected_terms(self, span: Any, source_example: DatasetExample | None = None) -> set[str]:
        signal_payload = {
            key: value
            for key, value in span.output_payload.items()
            if key not in {"retrieval_hits", "evidence", "contexts", "tool_calls", "events", "judge_decisions"}
        }
        texts = self._flatten_candidate_text(signal_payload)
        if source_example is not None:
            texts.extend(self._flatten_candidate_text(source_example.expected_output))
        return self._content_terms(" ".join(texts))

    def _validate_run_job_options(self, *, idempotency_key: str | None, max_attempts: int, timeout_seconds: int | None = None) -> None:
        if idempotency_key is not None:
            self._validate_identifier("idempotency key", idempotency_key)
        if max_attempts < 1 or max_attempts > 10:
            raise ValidationIssue("Run job max_attempts must be between 1 and 10.")
        if timeout_seconds is not None and (timeout_seconds < 1 or timeout_seconds > 86400):
            raise ValidationIssue("Run job timeout_seconds must be between 1 and 86400.")

    def _ensure_dataset_absent(self, name: str) -> None:
        try:
            self.engine.dataset_store.get_dataset(name)
        except KeyError:
            return
        raise ConflictIssue(f"Dataset {name} already exists.")

    def _ensure_registry_name_absent(self, kind: str, name: str) -> None:
        if name in set(self.registry.list(kind)):
            raise ConflictIssue(f"{kind.replace('_', ' ').title()} {name} already exists.")

    def _require_dataset(self, name: str) -> DatasetSpec:
        try:
            return self.engine.dataset_store.get_dataset(name)
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown dataset: {name}.") from exc

    def _require_run(self, run_id: str) -> RunRecord:
        try:
            return self.engine.run_store.get_run(run_id)
        except KeyError as exc:
            raise NotFoundIssue(f"Unknown run: {run_id}.") from exc

    def _find_existing_comparison(self, baseline_run_id: str, candidate_run_id: str) -> dict[str, Any] | None:
        for comparison_id in self.registry.list("comparison"):
            payload = self.registry.get("comparison", comparison_id)
            report = comparison_report_from_dict(payload) if isinstance(payload, dict) else payload
            if report.baseline_run_id == baseline_run_id and report.candidate_run_id == candidate_run_id:
                return serialize(report)
        return None

    def _feedback_exists(self, feedback: FeedbackRecord) -> bool:
        for item in self.engine.feedback_store.list_feedback(feedback.run_id):
            if (
                item.label == feedback.label
                and item.notes == feedback.notes
                and item.severity == feedback.severity
                and item.span_id == feedback.span_id
                and item.example_id == feedback.example_id
                and tuple(item.tags) == tuple(feedback.tags)
            ):
                return True
        return False

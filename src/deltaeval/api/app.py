"""Optional FastAPI application factory."""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Any, Callable

from deltaeval.api.security import ApiAuthConfig, ApiAuthError, resolve_security_scope
from deltaeval.capabilities.judges import LLMJudgeSettings
from deltaeval.services.app import ApplicationService
from deltaeval.services.app import CapabilityModeIssue, ConflictIssue, NotFoundIssue, ServiceError, ValidationIssue
from deltaeval.services.app import summary_matches_model_version

try:
    from fastapi import FastAPI, HTTPException, Query, Request
    from starlette.middleware.cors import CORSMiddleware
    from deltaeval.api.models import (
        ComparisonRequest,
        ComparisonReportModel,
        DatasetCreateRequest,
        DatasetDetailModel,
        ErrorResponseModel,
        EvaluatorRegistrationRequest,
        EvaluatorSummaryModel,
        FailureClusterModel,
        FeedbackRequest,
        MaterializeDatasetRequest,
        PaginatedResponseModel,
        ProductionTraceIngestRequest,
        RagGoldDatasetRequest,
        ReplayRequest,
        ReleaseDecisionModel,
        ReleaseDecisionRequest,
        ReleaseControlRowModel,
        RunDetailModel,
        RunJobModel,
        RunJobProcessResultModel,
        RunJobRecoverResultModel,
        RunJobSubmissionRequest,
        RunSubmissionRequest,
        RunSummaryModel,
        RuntimePresetSummaryModel,
        RuntimePresetRequest,
        ScorecardDetailModel,
        TraceTreeModel,
        V1RunDetailModel,
    )
except Exception:  # pragma: no cover - optional dependency
    FastAPI = None
    HTTPException = RuntimeError
    Query = None
    Request = Any
    CORSMiddleware = None
    ComparisonRequest = DatasetCreateRequest = DatasetDetailModel = ErrorResponseModel = EvaluatorRegistrationRequest = EvaluatorSummaryModel = dict
    FailureClusterModel = FeedbackRequest = MaterializeDatasetRequest = ProductionTraceIngestRequest = RagGoldDatasetRequest = dict
    PaginatedResponseModel = dict
    ReplayRequest = ReleaseDecisionModel = ReleaseDecisionRequest = ReleaseControlRowModel = RunDetailModel = RunSubmissionRequest = RunSummaryModel = RuntimePresetRequest = RuntimePresetSummaryModel = TraceTreeModel = dict
    ComparisonReportModel = ScorecardDetailModel = V1RunDetailModel = dict
    RunJobModel = RunJobProcessResultModel = RunJobRecoverResultModel = RunJobSubmissionRequest = dict

from deltaeval.domain.base import serialize
from deltaeval.domain.schemas import (
    DatasetExample,
    DatasetSpec,
    EvalSpec,
    FeedbackRecord,
    ProductionTraceIngest,
    ReleaseGate,
    AgentStateTransition,
    RetrievalHit,
    RunSpec,
    TaskSpec,
    ToolCall,
    TraceSpan,
)


def create_app(
    service: ApplicationService,
    *,
    bootstrap_mutations_enabled: bool | None = None,
    api_auth_config: ApiAuthConfig | None = None,
    cors_origins: tuple[str, ...] | list[str] = (),
    demo_mutations_enabled: bool = False,
    demo_seed_callback: Callable[[], dict[str, Any]] | None = None,
    llm_judge_settings: LLMJudgeSettings | None = None,
):
    if FastAPI is None:  # pragma: no cover - optional dependency
        raise RuntimeError("FastAPI is not installed. Install deltaeval[api] to enable the HTTP API.")

    if bootstrap_mutations_enabled is not None:
        service.bootstrap_mutations_enabled = bootstrap_mutations_enabled

    app = FastAPI(title="DeltaEval API", version="0.1.0")
    auth_config = api_auth_config or ApiAuthConfig()
    if auth_config.enabled:
        sync_api_key_roles(auth_config, service)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    logger = logging.getLogger("deltaeval.api")
    resolved_llm_judge_settings = llm_judge_settings or LLMJudgeSettings()
    service.llm_judge_settings = resolved_llm_judge_settings
    if resolved_llm_judge_settings.configured and "llm_judge_score" not in service.registry.list("evaluator"):
        service.registry.register(
            "evaluator",
            "llm_judge_score",
            {
                "name": "llm_judge_score",
                "factory": "configured_llm_judge",
                "label": "LLM Judge Score",
                "description": "External HTTP Chat Completions-compatible judge configured on the API server.",
            },
        )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 3)
            logger.exception(
                json.dumps(
                    {
                        "event": "api_request_failed",
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": 500,
                        "duration_ms": duration_ms,
                    },
                    sort_keys=True,
                )
            )
            raise
        duration_ms = round((time.perf_counter() - started) * 1000, 3)
        logger.info(
            json.dumps(
                {
                    "event": "api_request",
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
                sort_keys=True,
            )
        )
        return response

    def raise_api_error(exc: Exception) -> None:
        if isinstance(exc, ApiAuthError):
            raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc
        if isinstance(exc, ValidationIssue):
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc
        if isinstance(exc, ConflictIssue):
            raise HTTPException(status_code=409, detail={"code": exc.code, "message": exc.message}) from exc
        if isinstance(exc, CapabilityModeIssue):
            raise HTTPException(status_code=403, detail={"code": exc.code, "message": exc.message}) from exc
        if isinstance(exc, NotFoundIssue):
            raise HTTPException(status_code=404, detail={"code": exc.code, "message": exc.message}) from exc
        if isinstance(exc, ServiceError):
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc
        raise HTTPException(status_code=500, detail={"code": "internal_error", "message": "Internal server error."}) from exc

    def require_api(request: Request, action: str, resource: str) -> str:
        try:
            principal = auth_config.resolve_principal(request.headers)
        except ApiAuthError as exc:
            if auth_config.enabled:
                service.engine.audit_sink.record(
                    "anonymous",
                    "auth.failed",
                    resource,
                    {"action": action, "code": exc.code, "path": str(request.url.path)},
                )
            raise
        try:
            scope = resolve_security_scope(principal, request.headers) if auth_config.enabled else {"tenant_id": None, "project_id": None}
        except ApiAuthError as exc:
            service.engine.audit_sink.record(
                principal.actor,
                "auth.scope_denied",
                resource,
                {
                    "action": action,
                    "code": exc.code,
                    "key_id": principal.key_id,
                    "tenant_id": principal.tenant_id,
                    "project_ids": sorted(principal.project_ids),
                    "path": str(request.url.path),
                },
            )
            raise
        auth_metadata = {
            "action": action,
            "key_id": principal.key_id,
            "tenant_id": scope["tenant_id"],
            "project_id": scope["project_id"],
            "allowed_project_ids": sorted(principal.project_ids),
            "path": str(request.url.path),
        }
        sync_principal_roles(principal.actor, principal.roles, service)
        if auth_config.enabled and not service.engine.authz_service.authorize(principal.actor, action, resource):
            service.engine.audit_sink.record(principal.actor, "authz.denied", resource, auth_metadata)
            raise ApiAuthError("forbidden", "Actor is not authorized for this action.", status_code=403)
        if auth_config.enabled:
            request.state.deltaeval_principal = principal
            request.state.deltaeval_scope = scope
            service.engine.audit_sink.record(principal.actor, "auth.allowed", resource, auth_metadata)
        return principal.actor

    def current_security_scope(request: Request) -> dict[str, str | None]:
        return getattr(request.state, "deltaeval_scope", {"tenant_id": None, "project_id": None})

    def scope_metadata(request: Request) -> dict[str, Any]:
        scope = current_security_scope(request)
        return {"security_scope": {"tenant_id": scope.get("tenant_id"), "project_id": scope.get("project_id")}}

    def apply_scope_metadata(entity: Any, request: Request) -> Any:
        if not auth_config.enabled:
            return entity
        entity.metadata = {**getattr(entity, "metadata", {}), **scope_metadata(request)}
        return entity

    def scoped_metadata_for_request(request: Request) -> dict[str, Any] | None:
        return scope_metadata(request) if auth_config.enabled else None

    def apply_scope_to_trace_span(span: TraceSpan, request: Request) -> TraceSpan:
        if not auth_config.enabled:
            return span
        span.metadata = {**getattr(span, "metadata", {}), **scope_metadata(request)}
        return span

    def payload_visible_in_scope(payload: dict[str, Any], request: Request) -> bool:
        if not auth_config.enabled:
            return True
        principal = getattr(request.state, "deltaeval_principal", None)
        if principal is None or (principal.tenant_id is None and not principal.project_ids):
            return True
        item_scope = (payload.get("metadata") or {}).get("security_scope") or {}
        if principal.tenant_id is not None and item_scope.get("tenant_id") != principal.tenant_id:
            return False
        selected_project = current_security_scope(request).get("project_id")
        if principal.project_ids and item_scope.get("project_id") != selected_project:
            return False
        return True

    def ensure_payload_visible(payload: dict[str, Any], request: Request, resource: str) -> None:
        if not payload_visible_in_scope(payload, request):
            service.engine.audit_sink.record(
                getattr(getattr(request.state, "deltaeval_principal", None), "actor", "anonymous"),
                "auth.scope_denied",
                resource,
                {**scope_metadata(request)["security_scope"], "reason": "resource_scope_mismatch"},
            )
            raise ApiAuthError("scope_forbidden", "Actor is not authorized for this resource scope.", status_code=403)

    def ensure_run_visible(run_id: str, request: Request, resource: str) -> None:
        ensure_payload_visible(serialize(service.get_run_record(run_id)), request, resource)

    def ensure_trace_source_visible(source_id: str, request: Request, resource: str) -> None:
        if not auth_config.enabled:
            return
        try:
            ensure_run_visible(source_id, request, resource)
            return
        except NotFoundIssue:
            pass
        spans = service.engine.trace_store.get_spans(source_id)
        if not spans:
            raise NotFoundIssue(f"Unknown source trace id: {source_id}.")
        for span in spans:
            ensure_payload_visible(serialize(span), request, resource)

    def filter_failure_clusters_for_scope(items: list[dict[str, Any]], request: Request) -> list[dict[str, Any]]:
        filtered = []
        for item in items:
            run_ids = [
                run_id
                for run_id in item.get("run_ids", [])
                if payload_visible_in_scope(serialize(service.get_run_record(run_id)), request)
            ]
            if run_ids:
                filtered.append({**item, "run_ids": run_ids, "count": len(run_ids)})
        return filtered

    def scope_filter_kwargs(request: Request) -> dict[str, str]:
        if not auth_config.enabled:
            return {}
        principal = getattr(request.state, "deltaeval_principal", None)
        if principal is None or (principal.tenant_id is None and not principal.project_ids):
            return {}
        scope = current_security_scope(request)
        filters = {}
        if scope.get("tenant_id") is not None:
            filters["tenant_id"] = scope["tenant_id"]
        if scope.get("project_id") is not None:
            filters["project_id"] = scope["project_id"]
        return filters

    def list_runs_for_scope(request: Request) -> list[Any]:
        try:
            return service.engine.run_store.list_runs(**scope_filter_kwargs(request))
        except TypeError:
            return service.engine.run_store.list_runs()

    def list_datasets_for_scope(request: Request) -> list[Any]:
        try:
            return service.engine.dataset_store.list_datasets(**scope_filter_kwargs(request))
        except TypeError:
            return service.engine.dataset_store.list_datasets()

    def list_jobs_for_scope(request: Request, status: str | None = None) -> list[Any]:
        try:
            return service.run_job_store.list_jobs(status=status, **scope_filter_kwargs(request))
        except TypeError:
            return service.run_job_store.list_jobs(status=status)

    @app.get("/health", tags=["operations"], summary="Process liveness probe")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", tags=["operations"], summary="Dependency readiness probe")
    async def ready() -> dict[str, Any]:
        try:
            service.engine.run_store.list_runs()
            service.engine.dataset_store.list_datasets()
            tuple(service.registry.list("evaluator"))
            return {"status": "ready"}
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "not_ready", "message": "DeltaEval dependencies are not ready."},
            ) from exc

    @app.get("/metrics", tags=["operations"], summary="JSON operational counters")
    async def metrics() -> dict[str, Any]:
        try:
            runs = service.engine.run_store.list_runs()
            datasets = service.engine.dataset_store.list_datasets()
            run_jobs_by_status: dict[str, int] = {}
            stale_running_jobs = 0
            leases_expiring = 0
            now = time.time()
            if service.run_job_store is not None:
                for job in service.run_job_store.list_jobs():
                    run_jobs_by_status[job.status] = run_jobs_by_status.get(job.status, 0) + 1
                    if job.status == "running" and job.lease_expires_at is not None:
                        lease_timestamp = job.lease_expires_at.timestamp()
                        if lease_timestamp <= now:
                            stale_running_jobs += 1
                        elif lease_timestamp - now <= 60:
                            leases_expiring += 1
            analytics_counts = {
                "metric_results": _safe_count(getattr(service.engine.analytics_store, "list_metric_results", None)),
                "failure_modes": _safe_count(getattr(service.engine.analytics_store, "list_failure_modes", None)),
                "release_decisions": _safe_count(getattr(service.engine.analytics_store, "list_release_decisions", None)),
                "trace_spans": _safe_count(getattr(service.engine.trace_store, "list_span_rows", None)),
                "retrieval_hits": _safe_count(getattr(service.engine.trace_store, "list_retrieval_hit_rows", None)),
                "tool_calls": _safe_count(getattr(service.engine.trace_store, "list_tool_call_rows", None)),
                "span_usage": _safe_count(getattr(service.engine.trace_store, "list_usage_rows", None)),
                "judge_decisions": _safe_count(getattr(service.engine.analytics_store, "list_judge_decision_rows", None)),
                "comparison_reports": _safe_count(getattr(service.registry, "list_comparison_rows", None)),
                "comparison_deltas": _comparison_delta_count(),
            }
            return {
                "status": "ok",
                "runs": len(runs),
                "datasets": len(datasets),
                "run_jobs": run_jobs_by_status,
                "stale_running_jobs": stale_running_jobs,
                "running_leases_expiring_soon": leases_expiring,
                "analytics": analytics_counts,
            }
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "metrics_unavailable", "message": "DeltaEval metrics are not available."},
            ) from exc

    @app.get("/demo/status", tags=["operations"], summary="Product demo readiness diagnostics")
    async def demo_status() -> dict[str, Any]:
        return {
            "status": "ok",
            "auth_enabled": auth_config.enabled,
            "auth_mode": "api_key" if auth_config.enabled else "disabled",
            "bootstrap_mutations_enabled": service.bootstrap_mutations_enabled,
            "demo_mutations_enabled": demo_mutations_enabled,
            "demo_seed_configured": demo_seed_callback is not None,
            "cors_origins": list(cors_origins),
            "llm_judge": resolved_llm_judge_settings.status(),
        }

    @app.get("/llm-judge/status", tags=["operations"], summary="External LLM judge configuration status")
    async def llm_judge_status() -> dict[str, Any]:
        return resolved_llm_judge_settings.status()

    @app.post("/demo/seed", tags=["operations"], summary="Seed the product demo when explicitly enabled")
    async def seed_product_demo(http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "run.manage", "demo:seed")
            if not demo_mutations_enabled:
                raise CapabilityModeIssue("Demo seeding from the API is disabled. Set DELTAEVAL_DEMO_MUTATIONS=true for local walkthroughs.")
            if demo_seed_callback is None:
                raise ServiceError("Demo seeding is not configured for this API process.")
            summary = demo_seed_callback()
            service.engine.audit_sink.record(actor, "demo.seeded", "demo", {"summary": summary})
            return {"seeded": True, "summary": summary}
        except Exception as exc:
            raise_api_error(exc)

    def _safe_count(list_fn: Any) -> int:
        if list_fn is None:
            return 0
        try:
            return len(list_fn())
        except TypeError:
            return 0

    def _comparison_delta_count() -> int:
        list_reports = getattr(service.registry, "list_comparison_rows", None)
        list_deltas = getattr(service.registry, "list_comparison_delta_rows", None)
        if list_reports is None or list_deltas is None:
            return 0
        return sum(len(list_deltas(item["id"])) for item in list_reports())

    @app.post("/runtime-presets")
    async def register_runtime_preset(request: RuntimePresetRequest, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "capability.register", "runtime_preset")
            if not service.bootstrap_mutations_enabled:
                raise CapabilityModeIssue("Bootstrap mutations are disabled in operator mode.")
            validate_runtime_preset_request(request)
            service.register_runtime_preset(request.name, request.model_dump())
            service.engine.audit_sink.record(actor, "runtime_preset.registered", request.name, {"mode": request.mode})
            return {"name": request.name, "status": "registered"}
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/runtime-presets")
    async def list_runtime_presets(http_request: Request) -> list[RuntimePresetSummaryModel]:
        require_api(http_request, "api.read", "runtime_presets")
        return [RuntimePresetSummaryModel(**item) for item in service.list_runtime_presets()]

    @app.post("/evaluators")
    async def register_evaluator(request: EvaluatorRegistrationRequest, http_request: Request) -> dict[str, Any]:
        from deltaeval.capabilities.factory import create_builtin_evaluator

        try:
            actor = require_api(http_request, "capability.register", "evaluator")
            if not service.bootstrap_mutations_enabled:
                raise CapabilityModeIssue("Bootstrap mutations are disabled in operator mode.")
            validate_name("evaluator name", request.name)
            if request.name == "llm_judge_score":
                if not service.llm_judge_settings or not service.llm_judge_settings.configured:
                    detail = service.llm_judge_settings.configuration_error() if service.llm_judge_settings else None
                    raise ValidationIssue(
                        detail
                        or "LLM judge is not configured. Configure server-side DELTAEVAL_LLM_JUDGE_* settings or do not register llm_judge_score."
                    )
                descriptor = {
                    "name": "llm_judge_score",
                    "factory": "configured_llm_judge",
                    "label": "LLM Judge Score",
                    "description": "Opt-in external LLM-as-judge evaluator resolved from server-side configuration.",
                }
                existing_names = set(service.registry.list("evaluator"))
                if "llm_judge_score" not in existing_names:
                    service.registry.register("evaluator", "llm_judge_score", descriptor)
                service.engine.audit_sink.record(actor, "evaluator.registered", "llm_judge_score", {"factory": "configured_llm_judge"})
                return {"name": "llm_judge_score", "status": "registered"}
            evaluator = create_builtin_evaluator(request.name)
            service.register_evaluator(evaluator)
            service.engine.audit_sink.record(actor, "evaluator.registered", evaluator.name, {"factory": "builtin"})
            return {"name": evaluator.name, "status": "registered"}
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/evaluators")
    async def list_evaluators(http_request: Request) -> list[EvaluatorSummaryModel]:
        require_api(http_request, "api.read", "evaluators")
        return [EvaluatorSummaryModel(**item) for item in service.list_evaluators()]

    @app.post("/datasets")
    async def create_dataset(request: DatasetCreateRequest, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "dataset.write", "dataset")
            validate_dataset_request(request)
            dataset = service.create_dataset(
                apply_scope_metadata(
                    DatasetSpec(
                    name=request.name,
                    description=request.description,
                    input_schema=request.input_schema,
                    output_schema=request.output_schema,
                    examples=[
                        DatasetExample(
                            input=item.input,
                            expected_output=item.expected_output,
                            labels=item.labels,
                            split=item.split,
                        )
                        for item in request.examples
                    ],
                    source_provenance=request.source_provenance,
                    dataset_kind=request.dataset_kind,
                    version_label=request.version_label,
                    parent_dataset_id=request.parent_dataset_id,
                    ),
                    http_request,
                )
            )
            service.engine.audit_sink.record(actor, "dataset.created", dataset.id, {"dataset_name": dataset.name})
            return dataset.to_dict()
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/runs")
    async def create_run(request: RunSubmissionRequest, http_request: Request) -> dict[str, Any]:
        try:
            request_actor = require_api(http_request, "run.execute", f"dataset:{request.dataset_name}")
            validate_run_submission_request(request)
            run_spec = service.submit_run_spec(
                apply_scope_metadata(
                    RunSpec(
                    name=request.name,
                    task=TaskSpec(
                        name=request.task.name,
                        description=request.task.description,
                        input_keys=tuple(request.task.input_keys),
                        output_keys=tuple(request.task.output_keys),
                        constraints=request.task.constraints,
                        tags=tuple(request.task.tags),
                    ),
                    dataset_name=request.dataset_name,
                    eval_spec=EvalSpec(
                        evaluators=tuple(request.evaluator_names),
                        thresholds=request.thresholds,
                        release_gates=tuple(
                            ReleaseGate(
                                metric_name=item.metric_name,
                                minimum=item.minimum,
                                maximum=item.maximum,
                                severity=item.severity,
                                description=item.description,
                            )
                            for item in request.release_gates
                        ),
                    ),
                    environment=request.environment,
                    seed=request.seed,
                    model_versions=request.model_versions,
                    input_overrides=request.input_overrides,
                    ),
                    http_request,
                )
            )
            result = service.start_run(
                run_spec_name=run_spec.name,
                runtime_name=request.runtime_name,
                evaluator_names=request.evaluator_names,
                actor=request_actor,
            )
            return {
                "run": result.run.to_dict(),
                "scorecard": result.scorecard.to_dict(),
                "gate_report": result.gate_report,
            }
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/run-jobs")
    async def enqueue_run_job(request: RunJobSubmissionRequest, http_request: Request) -> dict[str, Any]:
        try:
            request_actor = require_api(http_request, "run.execute", f"dataset:{request.dataset_name}")
            validate_run_job_submission_request(request)
            run_spec = apply_scope_metadata(RunSpec(
                name=request.name,
                task=TaskSpec(
                    name=request.task.name,
                    description=request.task.description,
                    input_keys=tuple(request.task.input_keys),
                    output_keys=tuple(request.task.output_keys),
                    constraints=request.task.constraints,
                    tags=tuple(request.task.tags),
                ),
                dataset_name=request.dataset_name,
                eval_spec=EvalSpec(
                    evaluators=tuple(request.evaluator_names),
                    thresholds=request.thresholds,
                    release_gates=tuple(
                        ReleaseGate(
                            metric_name=item.metric_name,
                            minimum=item.minimum,
                            maximum=item.maximum,
                            severity=item.severity,
                            description=item.description,
                        )
                        for item in request.release_gates
                    ),
                ),
                environment=request.environment,
                seed=request.seed,
                model_versions=request.model_versions,
                input_overrides=request.input_overrides,
            ), http_request)
            result = service.enqueue_run_job(
                run_spec,
                runtime_name=request.runtime_name,
                evaluator_names=request.evaluator_names,
                actor=request_actor,
                idempotency_key=request.idempotency_key,
                max_attempts=request.max_attempts,
                timeout_seconds=request.timeout_seconds,
            )
            return {
                "job": serialize(result["job"]),
                "run": serialize(result["run"]),
                "idempotent": result["idempotent"],
            }
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/run-jobs/process-next")
    async def process_next_run_job(http_request: Request) -> RunJobProcessResultModel:
        try:
            require_api(http_request, "run.execute", "run_jobs")
            return RunJobProcessResultModel(**serialize(service.process_next_run_job()))
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/run-jobs/recover-stale")
    async def recover_stale_run_jobs(http_request: Request) -> RunJobRecoverResultModel:
        try:
            actor = require_api(http_request, "run.manage", "run_jobs")
            return RunJobRecoverResultModel(**service.recover_stale_run_jobs(actor=actor))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/run-jobs")
    async def list_run_jobs(http_request: Request, status: str | None = Query(default=None)) -> list[RunJobModel]:
        try:
            require_api(http_request, "api.read", "run_jobs")
            items = [normalize_run_job_payload(serialize(item)) for item in list_jobs_for_scope(http_request, status=status)]
            return [RunJobModel(**item) for item in items if payload_visible_in_scope(item, http_request)]
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/run-jobs/{job_id}")
    async def get_run_job(job_id: str, http_request: Request) -> RunJobModel:
        try:
            require_api(http_request, "api.read", f"run_job:{job_id}")
            item = normalize_run_job_payload(serialize(service.get_run_job(job_id)))
            ensure_payload_visible(item, http_request, f"run_job:{job_id}")
            return RunJobModel(**item)
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/run-jobs/{job_id}/cancel")
    async def cancel_run_job(job_id: str, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "run.manage", f"run_job:{job_id}")
            ensure_payload_visible(normalize_run_job_payload(serialize(service.get_run_job(job_id))), http_request, f"run_job:{job_id}")
            result = service.cancel_run_job(job_id, actor=actor)
            return {"job": serialize(result["job"]), "run": serialize(result["run"])}
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/run-jobs/{job_id}/retry")
    async def retry_run_job(job_id: str, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "run.manage", f"run_job:{job_id}")
            ensure_payload_visible(normalize_run_job_payload(serialize(service.get_run_job(job_id))), http_request, f"run_job:{job_id}")
            result = service.retry_run_job(job_id, actor=actor)
            return {"job": serialize(result["job"]), "run": serialize(result["run"])}
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/v1/traces/ingest")
    @app.post("/production-traces")
    async def create_production_trace(request: ProductionTraceIngestRequest, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "trace.ingest", "production_traces")
            validate_production_trace_request(request)
            for item in request.trace:
                try:
                    ensure_run_visible(item.run_id, http_request, f"production_trace:{item.run_id}")
                except NotFoundIssue:
                    for existing_span in service.engine.trace_store.get_spans(item.run_id):
                        ensure_payload_visible(serialize(existing_span), http_request, f"production_trace:{item.run_id}")
            ingest = ProductionTraceIngest(
                source=request.source,
                environment=request.environment,
                trace=[
                    apply_scope_to_trace_span(
                        TraceSpan(
                            run_id=item.run_id,
                            parent_span_id=item.parent_span_id,
                            name=item.name,
                            kind=item.kind,
                            started_at=parse_optional_datetime(item.started_at),
                            ended_at=parse_optional_datetime(item.ended_at),
                            status=item.status,
                            input_payload=item.input_payload,
                            output_payload=item.output_payload,
                            events=item.events,
                            tool_calls=[
                                ToolCall(
                                    tool_name=tool.get("tool_name", ""),
                                    arguments=tool.get("arguments", {}),
                                    output=tool.get("output", {}),
                                    latency_ms=float(tool.get("latency_ms", 0.0)),
                                    success=tool.get("success", True),
                                )
                                for tool in item.tool_calls
                            ],
                            state_transitions=[
                                AgentStateTransition(
                                    from_state=transition.get("from_state", transition.get("from", "")),
                                    to_state=transition.get("to_state", transition.get("to", "")),
                                    action=transition.get("action", ""),
                                    reason=transition.get("reason", ""),
                                    success=transition.get("success", True),
                                )
                                for transition in item.state_transitions
                            ],
                            retrieval_hits=[
                                RetrievalHit(
                                    document_id=hit.get("document_id", hit.get("id", "")),
                                    chunk_id=hit.get("chunk_id", hit.get("id", "")),
                                    text=hit.get("text", ""),
                                    score=float(hit.get("score", 0.0)),
                                    rank=int(hit.get("rank", idx)),
                                    metadata_filters=hit.get("metadata_filters", {}),
                                    attributed=hit.get("attributed", False),
                                )
                                for idx, hit in enumerate(item.retrieval_hits, start=1)
                            ],
                            cost=item.cost,
                            tokens=item.tokens,
                            metadata=item.metadata,
                        ),
                        http_request,
                    )
                    for item in request.trace
                ],
                annotations=request.annotations,
            )
            return service.ingest_production_trace(ingest, actor=actor)
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/datasets/materialize")
    async def materialize_dataset(request: MaterializeDatasetRequest, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "dataset.write", "dataset")
            validate_name("dataset name", request.name)
            if not request.source_trace_ids:
                raise ValidationIssue("At least one source trace id is required.")
            source_trace_ids = tuple(dict.fromkeys(request.source_trace_ids))
            for source_trace_id in source_trace_ids:
                ensure_trace_source_visible(source_trace_id, http_request, f"dataset_materialize:{source_trace_id}")
            dataset = service.materialize_dataset_from_production(
                source_trace_ids=source_trace_ids,
                name=request.name,
                parent_dataset_id=request.parent_dataset_id,
                metadata=scoped_metadata_for_request(http_request),
                actor=actor,
            )
            return dataset.to_dict()
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/replays")
    async def create_replay(request: ReplayRequest, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "run.execute", f"run:{request.baseline_run_id}")
            ensure_run_visible(request.baseline_run_id, http_request, f"run:{request.baseline_run_id}")
            validate_replay_request(request)
            return service.start_replay(
                baseline_run_id=request.baseline_run_id,
                run_spec_name=request.run_spec_name,
                runtime_name=request.runtime_name,
                evaluator_names=request.evaluator_names,
                actor=actor,
            )
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/comparisons")
    async def create_comparison(request: ComparisonRequest, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "comparison.create", "comparison")
            validate_name("baseline run id", request.baseline_run_id)
            validate_name("candidate run id", request.candidate_run_id)
            ensure_run_visible(request.baseline_run_id, http_request, f"run:{request.baseline_run_id}")
            ensure_run_visible(request.candidate_run_id, http_request, f"run:{request.candidate_run_id}")
            comparison = service.create_comparison(
                baseline_run_id=request.baseline_run_id,
                candidate_run_id=request.candidate_run_id,
                actor=actor,
            )
            return comparison.report.to_dict()
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/feedback")
    async def create_feedback(request: FeedbackRequest, http_request: Request) -> dict[str, Any]:
        try:
            actor = require_api(http_request, "feedback.create", f"run:{request.run_id}")
            ensure_run_visible(request.run_id, http_request, f"run:{request.run_id}")
            validate_feedback_request(request)
            feedback = service.submit_feedback(
                FeedbackRecord(
                    run_id=request.run_id,
                    label=request.label,
                    notes=request.notes,
                    severity=request.severity,
                    span_id=request.span_id,
                    example_id=request.example_id,
                    tags=tuple(dict.fromkeys(request.tags)),
                    gold_override=request.gold_override,
                ),
                actor=actor,
            )
            return feedback.to_dict()
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/runs")
    async def list_runs(
        http_request: Request,
        environment: str | None = Query(default=None),
        dataset_name: str | None = Query(default=None),
        status: str | None = Query(default=None),
        model_version: str | None = Query(default=None),
    ) -> list[RunSummaryModel]:
        require_api(http_request, "api.read", "runs")
        runs = list_runs_for_scope(http_request)
        items = []
        for run in runs:
            row = serialize(run)
            row["artifact_count"] = len(run.artifact_ids)
            row["trace_count"] = len(run.trace_ids)
            row["failure_count"] = (run.summary or {}).get("failure_count", 0)
            row["gate_passed"] = (run.summary or {}).get("gate_passed")
            row["global_score"] = (run.summary or {}).get("global_score")
            if dataset_name and run.dataset_name != dataset_name:
                continue
            if status and run.status != status:
                continue
            if environment and (run.summary or {}).get("environment") != environment:
                continue
            if not summary_matches_model_version(run.summary or {}, model_version):
                continue
            items.append(row)
        return [RunSummaryModel(**item) for item in items if payload_visible_in_scope(item, http_request)]

    @app.get("/runs/{run_id}")
    async def get_run(run_id: str, http_request: Request) -> RunDetailModel:
        try:
            require_api(http_request, "api.read", f"run:{run_id}")
            detail = service.get_run_detail(run_id)
            ensure_payload_visible(detail["run"], http_request, f"run:{run_id}")
            return RunDetailModel(**detail)
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/runs/{run_id}/scorecard")
    async def get_run_scorecard(run_id: str, http_request: Request) -> dict[str, Any]:
        require_api(http_request, "api.read", f"scorecard:{run_id}")
        ensure_run_visible(run_id, http_request, f"scorecard:{run_id}")
        scorecard = service.get_run_scorecard(run_id)
        if scorecard is None:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": f"No scorecard found for run {run_id}."})
        return scorecard

    @app.get("/runs/{run_id}/traces")
    async def get_run_traces(run_id: str, http_request: Request) -> TraceTreeModel:
        require_api(http_request, "api.read", f"trace:{run_id}")
        ensure_run_visible(run_id, http_request, f"trace:{run_id}")
        return TraceTreeModel(**service.get_run_traces(run_id))

    @app.get("/datasets")
    async def list_datasets(http_request: Request) -> list[dict[str, Any]]:
        require_api(http_request, "api.read", "datasets")
        items = []
        for dataset in list_datasets_for_scope(http_request):
            items.append(
                {
                    "id": dataset.id,
                    "name": dataset.name,
                    "description": dataset.description,
                    "dataset_kind": dataset.dataset_kind,
                    "version_label": dataset.version_label,
                    "example_count": len(dataset.examples),
                    "parent_dataset_id": dataset.parent_dataset_id,
                    "metadata": dataset.metadata,
                }
            )
        return [item for item in items if payload_visible_in_scope(item, http_request)]

    @app.get("/datasets/{name}")
    async def get_dataset(name: str, http_request: Request) -> DatasetDetailModel:
        require_api(http_request, "api.read", f"dataset:{name}")
        detail = service.get_dataset_detail(name)
        ensure_payload_visible(detail["dataset"], http_request, f"dataset:{name}")
        return DatasetDetailModel(**detail)

    @app.get("/comparisons")
    async def list_comparisons(http_request: Request) -> list[dict[str, Any]]:
        require_api(http_request, "api.read", "comparisons")
        return [
            item
            for item in service.list_comparisons()
            if payload_visible_in_scope(serialize(service.get_run_record(item["baseline_run_id"])), http_request)
            and payload_visible_in_scope(serialize(service.get_run_record(item["candidate_run_id"])), http_request)
        ]

    @app.get("/comparisons/{comparison_id}")
    async def get_comparison(comparison_id: str, http_request: Request) -> dict[str, Any]:
        try:
            require_api(http_request, "api.read", f"comparison:{comparison_id}")
            item = service.get_comparison_detail(comparison_id)
            ensure_run_visible(item["baseline_run_id"], http_request, f"comparison:{comparison_id}")
            ensure_run_visible(item["candidate_run_id"], http_request, f"comparison:{comparison_id}")
            return item
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/failures")
    async def list_failures(
        http_request: Request,
        dataset_name: str | None = Query(default=None),
        environment: str | None = Query(default=None),
    ) -> list[FailureClusterModel]:
        require_api(http_request, "api.read", "failures")
        items = filter_failure_clusters_for_scope(service.list_failures(dataset_name=dataset_name, environment=environment), http_request)
        return [FailureClusterModel(**item) for item in items]

    @app.get("/release-gates/{run_id}")
    async def get_release_gates(run_id: str, http_request: Request) -> list[dict[str, Any]]:
        require_api(http_request, "api.read", f"release_gates:{run_id}")
        ensure_run_visible(run_id, http_request, f"release_gates:{run_id}")
        return service.list_release_gates(run_id)

    @app.get("/release-control")
    async def list_release_control(http_request: Request) -> list[ReleaseControlRowModel]:
        require_api(http_request, "api.read", "release_control")
        items = [item for item in service.list_release_control() if payload_visible_in_scope(serialize(service.get_run_record(item["run_id"])), http_request)]
        return [ReleaseControlRowModel(**item) for item in items]

    @app.get("/feedback")
    async def list_feedback(run_id: str, http_request: Request) -> list[dict[str, Any]]:
        try:
            require_api(http_request, "api.read", f"feedback:{run_id}")
            ensure_run_visible(run_id, http_request, f"feedback:{run_id}")
            return service.list_feedback(run_id)
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs")
    async def list_v1_runs(
        http_request: Request,
        environment: str | None = Query(default=None),
        dataset_name: str | None = Query(default=None),
        status: str | None = Query(default=None),
        model_version: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="created_at"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", "v1:runs")
            items = []
            for run in list_runs_for_scope(http_request):
                if dataset_name and run.dataset_name != dataset_name:
                    continue
                if status and run.status != status:
                    continue
                if environment and (run.summary or {}).get("environment") != environment:
                    continue
                if not summary_matches_model_version(run.summary or {}, model_version):
                    continue
                row = serialize(run)
                row["artifact_count"] = len(run.artifact_ids)
                row["trace_count"] = len(run.trace_ids)
                row["failure_count"] = (run.summary or {}).get("failure_count", 0)
                row["gate_passed"] = (run.summary or {}).get("gate_passed")
                row["global_score"] = (run.summary or {}).get("global_score")
                items.append(row)
            items = [item for item in items if payload_visible_in_scope(item, http_request)]
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}")
    async def get_v1_run(run_id: str, http_request: Request) -> V1RunDetailModel:
        try:
            require_api(http_request, "api.read", f"v1:run:{run_id}")
            detail = dict(service.get_run_detail(run_id))
            ensure_payload_visible(detail["run"], http_request, f"v1:run:{run_id}")
            detail["links"] = {
                "scorecard": f"/v1/runs/{run_id}/scorecard",
                "traces": f"/v1/runs/{run_id}/traces",
                "spans": f"/v1/runs/{run_id}/spans",
                "retrieval_hits": f"/v1/runs/{run_id}/retrieval-hits",
                "tool_calls": f"/v1/runs/{run_id}/tool-calls",
                "usage": f"/v1/runs/{run_id}/usage",
                "judge_decisions": f"/v1/runs/{run_id}/judge-decisions",
                "artifacts": f"/v1/runs/{run_id}/artifacts",
                "metric_results": f"/v1/runs/{run_id}/metric-results",
                "rag_gold_candidates": f"/v1/runs/{run_id}/rag-gold-candidates",
                "feedback": f"/v1/feedback?run_id={run_id}",
            }
            return V1RunDetailModel(**detail)
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/scorecard")
    async def get_v1_run_scorecard(run_id: str, http_request: Request) -> ScorecardDetailModel:
        try:
            require_api(http_request, "api.read", f"v1:scorecard:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:scorecard:{run_id}")
            scorecard = service.get_run_scorecard(run_id)
            if scorecard is None:
                raise NotFoundIssue(f"No scorecard found for run {run_id}.")
            return ScorecardDetailModel(**scorecard)
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/traces")
    async def get_v1_run_traces(run_id: str, http_request: Request) -> TraceTreeModel:
        try:
            require_api(http_request, "api.read", f"v1:trace:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:trace:{run_id}")
            return TraceTreeModel(**service.get_run_traces(run_id))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/spans", tags=["v1 evidence"], summary="List trace spans for a run")
    async def list_v1_run_spans(
        run_id: str,
        http_request: Request,
        kind: str | None = Query(default=None),
        status: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="started_at"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:spans:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:spans:{run_id}")
            items = service.list_trace_spans(run_id, kind=kind, status=status)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/retrieval-hits", tags=["v1 evidence"], summary="List retrieval evidence for a run")
    async def list_v1_run_retrieval_hits(
        run_id: str,
        http_request: Request,
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="rank"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:retrieval_hits:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:retrieval_hits:{run_id}")
            return PaginatedResponseModel(**service.paginate_items(service.list_retrieval_hits(run_id), limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/tool-calls", tags=["v1 evidence"], summary="List tool calls for a run")
    async def list_v1_run_tool_calls(
        run_id: str,
        http_request: Request,
        tool_name: str | None = Query(default=None),
        success: bool | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="tool_name"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:tool_calls:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:tool_calls:{run_id}")
            items = service.list_tool_calls(run_id, tool_name=tool_name, success=success)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/usage", tags=["v1 evidence"], summary="List cost and token usage for a run")
    async def list_v1_run_usage(
        run_id: str,
        http_request: Request,
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="kind"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:usage:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:usage:{run_id}")
            return PaginatedResponseModel(**service.paginate_items(service.list_usage(run_id), limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/judge-decisions", tags=["v1 evidence"], summary="List judge decisions for a run")
    async def list_v1_run_judge_decisions(
        run_id: str,
        http_request: Request,
        judge_name: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="judge_name"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:judge_decisions:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:judge_decisions:{run_id}")
            items = service.list_judge_decisions(run_id, judge_name=judge_name)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/artifacts")
    async def list_v1_run_artifacts(
        run_id: str,
        http_request: Request,
        kind: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="name"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:artifacts:{run_id}")
            detail = service.get_run_detail(run_id)
            ensure_payload_visible(detail["run"], http_request, f"v1:artifacts:{run_id}")
            items = [artifact for artifact in detail["artifacts"] if kind is None or artifact.get("kind") == kind]
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/metric-results")
    async def list_v1_run_metric_results(
        run_id: str,
        http_request: Request,
        metric: str | None = Query(default=None),
        severity: str | None = Query(default=None),
        passed: bool | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="metric_name"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:metric_results:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:metric_results:{run_id}")
            items = service.list_run_metric_results(run_id, metric_name=metric, severity=severity, passed=passed)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/failures")
    async def list_v1_run_failures(
        run_id: str,
        http_request: Request,
        category: str | None = Query(default=None),
        severity: str | None = Query(default=None),
        metric: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="category"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:run_failures:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:run_failures:{run_id}")
            items = service.list_run_failure_modes(run_id, category=category, severity=severity, metric_name=metric)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/runs/{run_id}/rag-gold-candidates")
    async def list_v1_rag_gold_candidates(
        run_id: str,
        http_request: Request,
        example_id: str | None = Query(default=None),
        min_score: float = Query(default=0.0),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="candidate_id"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:rag_gold_candidates:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:rag_gold_candidates:{run_id}")
            items = service.list_rag_gold_candidates(run_id, example_id=example_id, min_score=min_score)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/datasets")
    async def list_v1_datasets(
        http_request: Request,
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="name"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", "v1:datasets")
            items = []
            for dataset in list_datasets_for_scope(http_request):
                items.append(
                    {
                        "id": dataset.id,
                        "name": dataset.name,
                        "description": dataset.description,
                        "dataset_kind": dataset.dataset_kind,
                        "version_label": dataset.version_label,
                        "example_count": len(dataset.examples),
                        "parent_dataset_id": dataset.parent_dataset_id,
                        "metadata": dataset.metadata,
                    }
                )
            items = [item for item in items if payload_visible_in_scope(item, http_request)]
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/datasets/{name}")
    async def get_v1_dataset(name: str, http_request: Request) -> DatasetDetailModel:
        try:
            require_api(http_request, "api.read", f"v1:dataset:{name}")
            detail = service.get_dataset_detail(name)
            ensure_payload_visible(detail["dataset"], http_request, f"v1:dataset:{name}")
            return DatasetDetailModel(**detail)
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/v1/datasets/rag-gold")
    async def create_v1_rag_gold_dataset(request: RagGoldDatasetRequest, http_request: Request) -> DatasetDetailModel:
        try:
            actor = require_api(http_request, "dataset.write", f"v1:dataset:{request.name}")
            validate_name("dataset name", request.name)
            ensure_run_visible(request.run_id, http_request, f"v1:rag_gold_source:{request.run_id}")
            dataset = service.materialize_rag_gold_dataset(
                run_id=request.run_id,
                name=request.name,
                include_attributed_only=request.include_attributed_only,
                min_score=request.min_score,
                parent_dataset_id=request.parent_dataset_id,
                metadata=scoped_metadata_for_request(http_request),
                actor=actor,
            )
            return DatasetDetailModel(**service.get_dataset_detail(dataset.name))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/comparisons")
    async def list_v1_comparisons(
        http_request: Request,
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="id"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", "v1:comparisons")
            items = [
                item
                for item in service.list_comparisons()
                if payload_visible_in_scope(serialize(service.get_run_record(item["baseline_run_id"])), http_request)
                and payload_visible_in_scope(serialize(service.get_run_record(item["candidate_run_id"])), http_request)
            ]
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/comparisons/{comparison_id}")
    async def get_v1_comparison(comparison_id: str, http_request: Request) -> ComparisonReportModel:
        try:
            require_api(http_request, "api.read", f"v1:comparison:{comparison_id}")
            item = service.get_comparison_detail(comparison_id)
            ensure_run_visible(item["baseline_run_id"], http_request, f"v1:comparison:{comparison_id}")
            ensure_run_visible(item["candidate_run_id"], http_request, f"v1:comparison:{comparison_id}")
            return ComparisonReportModel(**item)
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/comparisons/{comparison_id}/deltas", tags=["v1 comparisons"], summary="List metric deltas for a comparison")
    async def list_v1_comparison_deltas(
        comparison_id: str,
        http_request: Request,
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="metric_name"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:comparison_deltas:{comparison_id}")
            item = service.get_comparison_detail(comparison_id)
            ensure_run_visible(item["baseline_run_id"], http_request, f"v1:comparison_deltas:{comparison_id}")
            ensure_run_visible(item["candidate_run_id"], http_request, f"v1:comparison_deltas:{comparison_id}")
            items = service.list_comparison_deltas(comparison_id)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/failures")
    async def list_v1_failures(
        http_request: Request,
        dataset_name: str | None = Query(default=None),
        environment: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="category"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", "v1:failures")
            items = service.list_failures(dataset_name=dataset_name, environment=environment)
            items = filter_failure_clusters_for_scope(items, http_request)
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/release-control")
    async def list_v1_release_control(
        http_request: Request,
        gate_status: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="run_name"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", "v1:release_control")
            items = [
                item
                for item in service.list_release_control()
                if gate_status is None or item.get("gate_status") == gate_status
            ]
            items = [item for item in items if payload_visible_in_scope(serialize(service.get_run_record(item["run_id"])), http_request)]
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/release-decisions")
    async def list_v1_release_decisions(
        http_request: Request,
        run_id: str | None = Query(default=None),
        decision: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="created_at"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", "v1:release_decisions")
            items = service.list_release_decisions(run_id=run_id, decision=decision)
            items = [item for item in items if payload_visible_in_scope(serialize(service.get_run_record(item["run_id"])), http_request)]
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/release-decisions/{decision_id}")
    async def get_v1_release_decision(decision_id: str, http_request: Request) -> ReleaseDecisionModel:
        try:
            require_api(http_request, "api.read", f"v1:release_decision:{decision_id}")
            item = service.get_release_decision(decision_id)
            ensure_run_visible(item["run_id"], http_request, f"v1:release_decision:{decision_id}")
            return ReleaseDecisionModel(**item)
        except Exception as exc:
            raise_api_error(exc)

    @app.post("/v1/release-decisions")
    async def create_v1_release_decision(request: ReleaseDecisionRequest, http_request: Request) -> ReleaseDecisionModel:
        try:
            actor = require_api(http_request, "run.manage", f"run:{request.run_id}")
            ensure_run_visible(request.run_id, http_request, f"run:{request.run_id}")
            if request.decision == "override":
                require_api(http_request, "release.override", f"run:{request.run_id}")
            validate_release_decision_request(request)
            decision = service.create_release_decision(
                run_id=request.run_id,
                scorecard_id=request.scorecard_id,
                decision=request.decision,
                policy_version=request.policy_version,
                reviewer=request.reviewer,
                notes=request.notes,
                override_reason=request.override_reason,
                actor=actor,
            )
            return ReleaseDecisionModel(**serialize(decision))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/run-jobs")
    async def list_v1_run_jobs(
        http_request: Request,
        status: str | None = Query(default=None),
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="created_at"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", "v1:run_jobs")
            items = [normalize_run_job_payload(serialize(item)) for item in list_jobs_for_scope(http_request, status=status)]
            items = [item for item in items if payload_visible_in_scope(item, http_request)]
            return PaginatedResponseModel(**service.paginate_items(items, limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    @app.get("/v1/feedback")
    async def list_v1_feedback(
        http_request: Request,
        run_id: str,
        limit: int = Query(default=50),
        offset: int = Query(default=0),
        sort: str | None = Query(default="created_at"),
    ) -> PaginatedResponseModel:
        try:
            require_api(http_request, "api.read", f"v1:feedback:{run_id}")
            ensure_run_visible(run_id, http_request, f"v1:feedback:{run_id}")
            return PaginatedResponseModel(**service.paginate_items(service.list_feedback(run_id), limit=limit, offset=offset, sort=sort))
        except Exception as exc:
            raise_api_error(exc)

    return app


def validate_name(field_name: str, value: str) -> None:
    if not value or not value.strip():
        raise ValidationIssue(f"{field_name.capitalize()} is required.")


def sync_api_key_roles(auth_config: ApiAuthConfig, service: ApplicationService) -> None:
    """Bridge API-key principals into static authz without changing domain ports."""

    actor_roles = getattr(service.engine.authz_service, "actor_roles", None)
    if actor_roles is None:
        return
    for principal in auth_config.configured_principals():
        actor_roles.setdefault(principal.actor, set()).update(principal.roles)
    key_store = getattr(auth_config, "api_key_store", None)
    list_keys = getattr(key_store, "list_keys", None)
    if list_keys is not None:
        for record in list_keys():
            actor_roles.setdefault(record.actor, set()).update(record.roles)


def sync_principal_roles(actor: str, roles: frozenset[str], service: ApplicationService) -> None:
    actor_roles = getattr(service.engine.authz_service, "actor_roles", None)
    if actor_roles is not None and roles:
        actor_roles.setdefault(actor, set()).update(roles)


def validate_dataset_request(request: DatasetCreateRequest) -> None:
    validate_name("dataset name", request.name)
    if not request.examples:
        raise ValidationIssue("At least one dataset example is required.")


def validate_run_submission_request(request: RunSubmissionRequest) -> None:
    validate_name("run name", request.name)
    validate_name("dataset name", request.dataset_name)
    validate_name("runtime name", request.runtime_name)
    if not request.evaluator_names:
        raise ValidationIssue("At least one evaluator is required.")
    if len(set(request.evaluator_names)) != len(request.evaluator_names):
        raise ValidationIssue("Duplicate evaluator names are not allowed.")
    for gate in request.release_gates:
        if gate.minimum is None and gate.maximum is None:
            raise ValidationIssue("Release gates require a minimum or maximum threshold.")
        if gate.minimum is not None and gate.maximum is not None and gate.minimum > gate.maximum:
            raise ValidationIssue("Release gate minimum cannot be greater than maximum.")
        if gate.severity not in {"low", "medium", "high", "critical"}:
            raise ValidationIssue("Release gate severity is invalid.")


def validate_run_job_submission_request(request: RunJobSubmissionRequest) -> None:
    validate_run_submission_request(request)
    if request.idempotency_key is not None:
        validate_name("idempotency key", request.idempotency_key)
    if request.max_attempts < 1 or request.max_attempts > 10:
        raise ValidationIssue("Run job max_attempts must be between 1 and 10.")
    if request.timeout_seconds is not None and (request.timeout_seconds < 1 or request.timeout_seconds > 86400):
        raise ValidationIssue("Run job timeout_seconds must be between 1 and 86400.")


def validate_production_trace_request(request: ProductionTraceIngestRequest) -> None:
    validate_name("trace source", request.source)
    if not request.trace:
        raise ValidationIssue("At least one span is required to ingest a production trace.")
    for span in request.trace:
        parse_optional_datetime(span.started_at)
        parse_optional_datetime(span.ended_at)


def validate_replay_request(request: ReplayRequest) -> None:
    validate_name("baseline run id", request.baseline_run_id)
    validate_name("run spec name", request.run_spec_name)
    validate_name("runtime name", request.runtime_name)
    if not request.evaluator_names:
        raise ValidationIssue("At least one evaluator is required.")


def validate_feedback_request(request: FeedbackRequest) -> None:
    validate_name("run id", request.run_id)
    validate_name("feedback label", request.label)
    if request.severity not in {"low", "medium", "high", "critical"}:
        raise ValidationIssue("Feedback severity is invalid.")


def validate_release_decision_request(request: ReleaseDecisionRequest) -> None:
    validate_name("run id", request.run_id)
    if request.decision not in {"approved", "blocked", "override"}:
        raise ValidationIssue("Release decision must be approved, blocked, or override.")
    if request.decision == "override" and not request.override_reason.strip():
        raise ValidationIssue("Override release decisions require an override_reason.")


def validate_runtime_preset_request(request: RuntimePresetRequest) -> None:
    validate_name("runtime preset name", request.name)


def parse_optional_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationIssue("Trace span timestamps must be ISO 8601 datetimes.") from exc


def normalize_run_job_payload(payload: dict[str, Any]) -> dict[str, Any]:
    payload = dict(payload)
    payload["evaluator_names"] = list(payload.get("evaluator_names", []))
    payload["summary"] = {
        "created_at": payload.get("created_at"),
        "updated_at": payload.get("updated_at"),
        "schema_version": payload.get("schema_version"),
    }
    return payload

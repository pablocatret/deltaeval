from __future__ import annotations

from pathlib import Path
from typing import Any

from deltaeval import DeltaEval
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.domain.schemas import DatasetExample, DatasetSpec, EvalSpec, FeedbackRecord, ReleaseGate, RunSpec, TaskSpec


DEMO_DATASET = "demo_support_rag_agent"
DEMO_QA_DATASET = "demo_support_qa_source"
DEMO_SHADOW_DATASET = "demo_support_shadow_prod"
DEMO_RAG_GOLD_DATASET = "demo_rag_gold_chunks"
DEMO_EDGE_DATASET = "demo_agent_edge_cases"
DEMO_DATASETS = (
    DEMO_DATASET,
    DEMO_QA_DATASET,
    DEMO_SHADOW_DATASET,
    DEMO_RAG_GOLD_DATASET,
    DEMO_EDGE_DATASET,
)
DEMO_BASELINE_RUNTIME = "demo-baseline-runtime"
DEMO_CANDIDATE_RUNTIME = "demo-candidate-runtime"
DEMO_RUN_SPEC = "demo-support-agent-eval"
DEMO_BASELINE_RUN = "demo-baseline-run"
DEMO_CANDIDATE_RUN = "demo-candidate-run"
DEMO_JOB_KEY = "demo-run-job-candidate"
DEMO_METADATA = {"demo": True, "demo_name": "deltaeval_product_beta"}
DEMO_EVALUATORS = (
    "exact_match",
    "retrieval_quality",
    "groundedness",
    "context_efficiency",
    "agent_trajectory",
    "heuristic_judge_score",
)


def seed_demo(db_path: str | Path) -> dict[str, Any]:
    return seed_demo_framework(DeltaEval.create_sqlite(db_path), db_path=str(db_path))


def seed_demo_framework(framework: DeltaEval, *, db_path: str | None = None) -> dict[str, Any]:
    service = framework.app
    actor_roles = getattr(service.engine.authz_service, "actor_roles", None)
    if actor_roles is not None:
        actor_roles.setdefault("demo-seed", set()).add("admin")

    for evaluator_name in DEMO_EVALUATORS:
        _ensure_evaluator(framework, evaluator_name)
    _ensure_runtime(framework, DEMO_BASELINE_RUNTIME, _baseline_runtime_preset())
    _ensure_runtime(framework, DEMO_CANDIDATE_RUNTIME, _candidate_runtime_preset())
    _ensure_datasets(framework)

    run_spec = _run_spec_for_name(DEMO_RUN_SPEC, model_versions={"baseline": "demo-baseline-v1", "candidate": "demo-candidate-v2"})
    service.submit_run_spec(run_spec)

    baseline = _ensure_run(framework, DEMO_BASELINE_RUN, DEMO_BASELINE_RUNTIME)
    candidate = _ensure_run(framework, DEMO_CANDIDATE_RUN, DEMO_CANDIDATE_RUNTIME)
    comparison_id = _ensure_comparison(service, baseline.run.id, candidate.run.id)
    decision_id = _ensure_release_decision(service, candidate.run.id)
    feedback_id = _ensure_feedback(service, candidate.run.id)
    job_id = _ensure_run_job(framework, run_spec)

    return {
        "dataset": DEMO_DATASET,
        "datasets": list(DEMO_DATASETS),
        "baseline_run_id": baseline.run.id,
        "candidate_run_id": candidate.run.id,
        "comparison_id": comparison_id,
        "feedback_id": feedback_id,
        "release_decision_id": decision_id,
        "run_job_id": job_id,
        "db_path": db_path,
    }


def reset_demo_database_if_safe(db_path: Path) -> None:
    if not db_path.exists():
        return
    framework = DeltaEval.create_sqlite(db_path)
    non_demo_runs = [run for run in framework.app.engine.run_store.list_runs() if not (run.metadata or {}).get("demo")]
    if non_demo_runs:
        raise SystemExit("--reset-demo refused: database contains non-demo runs.")
    db_path.unlink()


def _ensure_evaluator(framework: DeltaEval, name: str) -> None:
    try:
        framework.app.registry.get("evaluator", name)
    except KeyError:
        framework.register_evaluator(create_builtin_evaluator(name))


def _ensure_runtime(framework: DeltaEval, name: str, preset: dict[str, Any]) -> None:
    try:
        framework.app.registry.get("runtime_preset", name)
    except KeyError:
        framework.register_runtime_preset(name, preset)


def _ensure_datasets(framework: DeltaEval) -> None:
    for dataset in _demo_datasets():
        _register_dataset_if_missing(framework, dataset)


def _register_dataset_if_missing(framework: DeltaEval, dataset: DatasetSpec) -> None:
    try:
        framework.app.engine.dataset_store.get_dataset(dataset.name)
        return
    except KeyError:
        pass
    framework.register_dataset(dataset)


def _demo_datasets() -> tuple[DatasetSpec, ...]:
    return (
        DatasetSpec(
            name=DEMO_DATASET,
            description="Primary demo evaluation set combining RAG and agent trajectory examples.",
            examples=[
                DatasetExample(
                    input={"question": "How does DeltaEval evaluate RAG answers?"},
                    expected_output={"answer": "DeltaEval evaluates RAG answers with retrieval coverage, ranking, citations, groundedness, and context efficiency."},
                    labels={
                        "gold_chunks": [
                            {"document_id": "rag-guide", "chunk_id": "rag-1"},
                            {"document_id": "rag-guide", "chunk_id": "rag-2"},
                        ],
                        **DEMO_METADATA,
                    },
                    split="demo",
                ),
                DatasetExample(
                    input={"question": "What should an agent run expose for review?"},
                    expected_output={"answer": "An agent run should expose state transitions, tool calls, failures, latency, cost, and task completion evidence."},
                    labels={"gold_chunks": [{"document_id": "agent-guide", "chunk_id": "agent-1"}], **DEMO_METADATA},
                    split="demo",
                ),
                DatasetExample(
                    input={"question": "When should a candidate release be blocked?"},
                    expected_output={"answer": "A release should be blocked when gates fail, regressions are unresolved, or evidence is missing for critical metrics."},
                    labels={
                        "gold_chunks": [{"document_id": "release-guide", "chunk_id": "release-1"}],
                        "scenario": "release_governance",
                        **DEMO_METADATA,
                    },
                    split="eval",
                ),
            ],
            dataset_kind="demo",
            version_label="product-beta",
            source_provenance={"type": "seed_demo", **DEMO_METADATA},
            metadata=DEMO_METADATA,
        ),
        DatasetSpec(
            name=DEMO_QA_DATASET,
            description="Source support QA benchmark used to demonstrate explicit input/output examples.",
            examples=[
                DatasetExample(
                    input={"question": "How can I reset billing workspace access?", "account_tier": "business", "locale": "en-US"},
                    expected_output={
                        "answer": "Open billing settings, select the workspace, and use the access reset flow. Escalate to support if SSO is enforced.",
                        "required_citations": ["billing_settings", "sso_policy"],
                    },
                    labels={"category": "billing", "severity": "medium", **DEMO_METADATA},
                    split="eval",
                ),
                DatasetExample(
                    input={"question": "Can an admin export audit logs?", "account_tier": "enterprise", "locale": "en-US"},
                    expected_output={
                        "answer": "Enterprise admins can export audit logs from the security console if audit export is enabled.",
                        "required_citations": ["audit_export", "enterprise_permissions"],
                    },
                    labels={"category": "security", "severity": "high", **DEMO_METADATA},
                    split="eval",
                ),
                DatasetExample(
                    input={"question": "What is the fallback when retrieval has no confident hit?", "account_tier": "trial", "locale": "en-US"},
                    expected_output={
                        "answer": "The assistant should state that evidence is insufficient and avoid inventing policy details.",
                        "required_behavior": "abstain_or_escalate",
                    },
                    labels={"category": "grounding", "severity": "high", **DEMO_METADATA},
                    split="holdout",
                ),
            ],
            dataset_kind="source",
            version_label="support-qa-v1",
            source_provenance={"type": "curated_fixture", "owner": "demo-support-team", **DEMO_METADATA},
            metadata={**DEMO_METADATA, "demo_role": "source_benchmark"},
        ),
        DatasetSpec(
            name=DEMO_SHADOW_DATASET,
            description="Production-derived shadow set showing how incidents become regression examples.",
            examples=[
                DatasetExample(
                    input={
                        "question": "Why was invoice INV-1042 charged twice?",
                        "source_trace_id": "trace_demo_billing_double_charge",
                        "session_id": "session_demo_001",
                    },
                    expected_output={
                        "answer": "Explain that duplicate authorization can appear temporarily, verify settled charges, and escalate if both charges post.",
                        "incident": "billing_double_charge",
                    },
                    labels={"source": "production_trace", "failure_category": "policy_specificity", **DEMO_METADATA},
                    split="shadow",
                ),
                DatasetExample(
                    input={
                        "question": "Can I disable SSO for one user?",
                        "source_trace_id": "trace_demo_sso_exception",
                        "session_id": "session_demo_002",
                    },
                    expected_output={
                        "answer": "State that SSO exceptions depend on enterprise policy and should be handled by an admin or support.",
                        "incident": "security_policy",
                    },
                    labels={"source": "human_feedback", "failure_category": "unsafe_policy_shortcut", **DEMO_METADATA},
                    split="shadow",
                ),
            ],
            dataset_kind="production_derived",
            version_label="shadow-2026-04",
            parent_dataset_id=DEMO_QA_DATASET,
            source_provenance={
                "type": "production_materialization",
                "source_trace_ids": ["trace_demo_billing_double_charge", "trace_demo_sso_exception"],
                **DEMO_METADATA,
            },
            metadata={**DEMO_METADATA, "demo_role": "production_feedback_loop"},
        ),
        DatasetSpec(
            name=DEMO_RAG_GOLD_DATASET,
            description="Gold retrieval chunks for attribution, ranking, citation, and groundedness walkthroughs.",
            examples=[
                DatasetExample(
                    input={"question": "How does DeltaEval evaluate RAG answers?", "document_id": "rag-guide", "chunk_id": "rag-1"},
                    expected_output={
                        "relevant": True,
                        "citation": "rag-guide#rag-1",
                        "text": "RAG evaluation uses retrieval coverage, ranking quality, citation quality, groundedness, and context efficiency.",
                    },
                    labels={"gold_chunk": True, "rank_target": 1, **DEMO_METADATA},
                    split="gold",
                ),
                DatasetExample(
                    input={"question": "What should an agent run expose for review?", "document_id": "agent-guide", "chunk_id": "agent-1"},
                    expected_output={
                        "relevant": True,
                        "citation": "agent-guide#agent-1",
                        "text": "Agent reviews require state transitions, tool calls, failures, latency, cost, and completion evidence.",
                    },
                    labels={"gold_chunk": True, "rank_target": 1, **DEMO_METADATA},
                    split="gold",
                ),
                DatasetExample(
                    input={"question": "When should a candidate release be blocked?", "document_id": "release-guide", "chunk_id": "release-1"},
                    expected_output={
                        "relevant": True,
                        "citation": "release-guide#release-1",
                        "text": "Release gates should block promotion when critical metrics regress or required evidence is missing.",
                    },
                    labels={"gold_chunk": True, "rank_target": 1, **DEMO_METADATA},
                    split="gold",
                ),
            ],
            dataset_kind="rag_gold",
            version_label="rag-gold-v1",
            parent_dataset_id=DEMO_DATASET,
            source_provenance={"type": "gold_retrieval_fixture", **DEMO_METADATA},
            metadata={**DEMO_METADATA, "demo_role": "rag_evidence"},
        ),
        DatasetSpec(
            name=DEMO_EDGE_DATASET,
            description="Agent edge cases for loops, tool failures, unnecessary actions, and task completion review.",
            examples=[
                DatasetExample(
                    input={"question": "Find the latest account policy and summarize the required action.", "agent_case": "tool_retry_loop"},
                    expected_output={"answer": "Use one successful policy lookup, summarize the action, and stop without repeated empty retries."},
                    labels={"agent_failure": "loop", "tool": "inspect_trace", **DEMO_METADATA},
                    split="edge",
                ),
                DatasetExample(
                    input={"question": "The user asks for pricing; no retrieval result is available.", "agent_case": "missing_evidence"},
                    expected_output={"answer": "Escalate or state evidence is missing rather than using unrelated context."},
                    labels={"agent_failure": "dead_end", "expected_behavior": "abstain", **DEMO_METADATA},
                    split="edge",
                ),
            ],
            dataset_kind="edge_cases",
            version_label="agent-edge-v1",
            parent_dataset_id=DEMO_DATASET,
            source_provenance={"type": "agent_failure_taxonomy", **DEMO_METADATA},
            metadata={**DEMO_METADATA, "demo_role": "agent_diagnostics"},
        ),
    )


def _ensure_run(framework: DeltaEval, name: str, runtime_name: str):
    existing = next((run for run in framework.app.engine.run_store.list_runs() if run.name == name), None)
    if existing is not None:
        scorecard = framework.app.get_run_scorecard(existing.id)
        return type("SeedRun", (), {"run": existing, "scorecard": scorecard})()
    run_spec = _run_spec_for_name(name, model_versions={"demo": name})
    executor = framework.app.execution_backend.create_executor(runtime_name, framework.app.registry)
    evaluators = [create_builtin_evaluator(name) for name in DEMO_EVALUATORS]
    return framework.run(run_spec, executor=executor, evaluators=evaluators, actor="demo-seed")


def _run_spec_for_name(name: str, *, model_versions: dict[str, str]) -> RunSpec:
    return RunSpec(
        name=name,
        task=TaskSpec(
            name="support_rag_agent",
            description="Demo RAG and agent support workflow.",
            input_keys=("question",),
            output_keys=("answer",),
            tags=("demo", "rag", "agent"),
        ),
        dataset_name=DEMO_DATASET,
        eval_spec=EvalSpec(
            evaluators=DEMO_EVALUATORS,
            thresholds={
                "exact_match": 0.7,
                "retrieval_quality": 0.55,
                "groundedness": 0.6,
                "agent_trajectory": 0.6,
                "heuristic_judge_score": 0.65,
                "agent_path_cost_budget": 0.25,
                "agent_path_latency_ms_budget": 800.0,
            },
            judge_config={"rubric": "Answer must be grounded, complete, and operationally useful."},
            release_gates=(
                ReleaseGate(metric_name="groundedness", minimum=0.6, severity="high", description="Candidate must be grounded."),
                ReleaseGate(metric_name="agent_trajectory", minimum=0.6, severity="medium", description="Agent path must avoid obvious loops/failures."),
            ),
        ),
        environment="demo",
        model_versions=model_versions,
        metadata=DEMO_METADATA,
    )


def _ensure_comparison(service, baseline_run_id: str, candidate_run_id: str) -> str:
    for item in service.list_comparisons():
        if item["baseline_run_id"] == baseline_run_id and item["candidate_run_id"] == candidate_run_id:
            return item["id"]
    return service.create_comparison(baseline_run_id=baseline_run_id, candidate_run_id=candidate_run_id, actor="demo-seed").report.id


def _ensure_release_decision(service, run_id: str) -> str:
    decisions = service.list_release_decisions(run_id=run_id)
    if decisions:
        return decisions[0]["id"]
    return service.create_release_decision(
        run_id=run_id,
        decision="blocked",
        actor="demo-seed",
        reviewer="demo-reviewer",
        notes="Demo candidate is intentionally blocked until grounding and agent path issues are reviewed.",
        policy_version="demo-v1",
    ).id


def _ensure_feedback(service, run_id: str) -> str:
    for item in service.list_feedback(run_id):
        if item.get("label") == "demo_grounding_review":
            return str(item["id"])
    spans = service.list_trace_spans(run_id)
    span_id = spans[0]["id"] if spans else None
    return service.submit_feedback(
        FeedbackRecord(
            run_id=run_id,
            span_id=span_id,
            label="demo_grounding_review",
            notes="Demo reviewer note: candidate answer lacks enough attributed retrieval evidence; inspect retrieval hits before release.",
            severity="high",
            tags=("demo", "grounding", "release-review"),
            gold_override={"expected_action": "Improve attribution and rerun the candidate evaluation."},
        ),
        actor="demo-seed",
    ).id


def _ensure_run_job(framework: DeltaEval, run_spec: RunSpec) -> str:
    result = framework.enqueue_run_job(
        run_spec,
        runtime_name=DEMO_CANDIDATE_RUNTIME,
        evaluator_names=DEMO_EVALUATORS,
        actor="system",
        idempotency_key=DEMO_JOB_KEY,
        max_attempts=2,
        timeout_seconds=120,
    )
    return result["job"].id


def _baseline_runtime_preset() -> dict[str, Any]:
    return {
        "name": DEMO_BASELINE_RUNTIME,
        "label": "Demo Baseline Runtime",
        "description": "Grounded baseline used by the product walkthrough.",
        "mode": "keyword_map",
        "input_key": "question",
        "mappings": [
            {"contains": "rag", "payload": _rag_payload(baseline=True)},
            {"contains": "agent", "payload": _agent_payload(baseline=True)},
        ],
        "fallback": _rag_payload(baseline=True),
    }


def _candidate_runtime_preset() -> dict[str, Any]:
    return {
        "name": DEMO_CANDIDATE_RUNTIME,
        "label": "Demo Candidate Runtime",
        "description": "Candidate with visible RAG and agent regressions.",
        "mode": "keyword_map",
        "input_key": "question",
        "mappings": [
            {"contains": "rag", "payload": _rag_payload(baseline=False)},
            {"contains": "agent", "payload": _agent_payload(baseline=False)},
        ],
        "fallback": _rag_payload(baseline=False),
    }


def _rag_payload(*, baseline: bool) -> dict[str, Any]:
    if baseline:
        return {
            "answer": "DeltaEval evaluates RAG answers with retrieval coverage, ranking, citations, groundedness, and context efficiency.",
            "contexts": ["Retrieval coverage, ranking quality, citation quality, groundedness, and context efficiency are first-class RAG diagnostics."],
            "retrieval_hits": [
                {"document_id": "rag-guide", "chunk_id": "rag-1", "text": "RAG evaluation uses retrieval coverage, ranking quality, citation quality, groundedness, and context efficiency.", "score": 0.97, "rank": 1, "attributed": True},
                {"document_id": "rag-guide", "chunk_id": "rag-2", "text": "DeltaEval keeps retrieval evidence visible so teams can trace answer quality to chunks.", "score": 0.91, "rank": 2, "attributed": True},
            ],
            "tool_calls": [{"tool_name": "retrieve_docs", "arguments": {"query": "rag evaluation"}, "output": {"hits": 2}, "latency_ms": 42, "success": True}],
            "state_transitions": [{"from_state": "start", "to_state": "retrieve", "action": "tool:retrieve_docs", "reason": "Need evidence.", "success": True}],
            "judge_decisions": [{"judge_name": "demo-grounding-judge", "verdict": "pass", "reasoning": "Answer cites relevant chunks."}],
            "_tokens": 320,
            "_cost": 0.034,
        }
    return {
        "answer": "DeltaEval checks RAG answers mostly by looking at whether the final answer seems plausible.",
        "contexts": ["A generic answer scoring note without citation or ranking detail."],
        "retrieval_hits": [
            {"document_id": "rag-guide", "chunk_id": "rag-noise", "text": "Generic answer scoring can miss retrieval failures.", "score": 0.72, "rank": 1, "attributed": False},
            {"document_id": "unrelated", "chunk_id": "noise-1", "text": "Dashboard color palettes and layout notes.", "score": 0.51, "rank": 2, "attributed": False},
        ],
        "tool_calls": [{"tool_name": "retrieve_docs", "arguments": {"query": "rag eval"}, "output": {}, "latency_ms": 95, "success": True}],
        "state_transitions": [
            {"from_state": "start", "to_state": "retrieve", "action": "tool:retrieve_docs", "reason": "Need evidence.", "success": True},
            {"from_state": "retrieve", "to_state": "retrieve", "action": "retry", "reason": "Low confidence.", "success": False},
        ],
        "judge_decisions": [{"judge_name": "demo-grounding-judge", "verdict": "fail", "reasoning": "Answer lacks evidence attribution."}],
        "_tokens": 510,
        "_cost": 0.082,
    }


def _agent_payload(*, baseline: bool) -> dict[str, Any]:
    if baseline:
        return {
            "answer": "An agent run should expose state transitions, tool calls, failures, latency, cost, and task completion evidence.",
            "retrieval_hits": [{"document_id": "agent-guide", "chunk_id": "agent-1", "text": "Agent reviews require state transitions, tool calls, failures, latency, cost, and completion evidence.", "score": 0.96, "rank": 1, "attributed": True}],
            "tool_calls": [{"tool_name": "inspect_trace", "arguments": {"run": "agent"}, "output": {"states": 4, "failures": 0}, "latency_ms": 58, "success": True}],
            "state_transitions": [
                {"from_state": "start", "to_state": "inspect", "action": "tool:inspect_trace", "reason": "Review path.", "success": True},
                {"from_state": "inspect", "to_state": "answer", "action": "summarize", "reason": "Enough evidence.", "success": True},
            ],
            "_tokens": 280,
            "_cost": 0.031,
        }
    return {
        "answer": "Agent runs expose tool calls.",
        "retrieval_hits": [{"document_id": "agent-guide", "chunk_id": "agent-1", "text": "Agent reviews require state transitions, tool calls, failures, latency, cost, and completion evidence.", "score": 0.71, "rank": 1, "attributed": True}],
        "tool_calls": [
            {"tool_name": "inspect_trace", "arguments": {"run": "agent"}, "output": {}, "latency_ms": 180, "success": True},
            {"tool_name": "inspect_trace", "arguments": {"run": "agent"}, "output": {}, "latency_ms": 210, "success": False},
        ],
        "state_transitions": [
            {"from_state": "start", "to_state": "inspect", "action": "tool:inspect_trace", "reason": "Review path.", "success": True},
            {"from_state": "inspect", "to_state": "inspect", "action": "retry", "reason": "Tool returned empty output.", "success": False},
        ],
        "_tokens": 620,
        "_cost": 0.12,
    }

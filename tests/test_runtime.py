from __future__ import annotations

import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval import DeltaEval
from deltaeval.adapters.memory import (
    InMemoryArtifactStore,
    InMemoryAnalyticsStore,
    InMemoryAuditSink,
    InMemoryAuthzService,
    InMemoryDatasetStore,
    InMemoryFeedbackStore,
    InMemoryPolicyEngine,
    InMemoryRunJobStore,
    InMemoryRunStore,
    InMemoryTraceStore,
)
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.capabilities.evaluators import (
    AgentTrajectoryEvaluator,
    ContextEfficiencyEvaluator,
    ExactMatchEvaluator,
    GroundednessEvaluator,
    RetrievalQualityEvaluator,
    SemanticMatchEvaluator,
    StructuredValidationEvaluator,
)
from deltaeval.domain.schemas import (
    AgentStateTransition,
    DatasetExample,
    DatasetSpec,
    EvalSpec,
    FeedbackRecord,
    ProductionTraceIngest,
    ReleaseGate,
    RetrievalHit,
    RunJobRecord,
    RunRecord,
    RunSpec,
    TaskSpec,
    ToolCall,
    TraceSpan,
)
from deltaeval.domain.rehydrate import scorecard_from_dict
from deltaeval.services.app import ConflictIssue, NotFoundIssue, ValidationIssue


class FailingExecutionBackend:
    def create_executor(self, runtime_name, registry):
        def executor(_):
            raise RuntimeError("executor failed")

        return executor


def create_framework() -> DeltaEval:
    return DeltaEval.create_default(
        run_store=InMemoryRunStore(),
        trace_store=InMemoryTraceStore(),
        dataset_store=InMemoryDatasetStore(),
        artifact_store=InMemoryArtifactStore(),
        feedback_store=InMemoryFeedbackStore(),
        policy_engine=InMemoryPolicyEngine(),
        authz_service=InMemoryAuthzService(),
        audit_sink=InMemoryAuditSink(),
    )


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.framework = create_framework()
        self.framework.register_evaluator(create_builtin_evaluator("exact_match"))
        self.framework.register_evaluator(create_builtin_evaluator("groundedness"))
        self.framework.register_runtime_preset(
            "baseline-runtime",
            {
                "name": "baseline-runtime",
                "mode": "keyword_map",
                "mappings": [
                    {
                        "contains": "deltaeval",
                        "payload": {
                            "answer": "DeltaEval is a professional evaluation framework.",
                            "contexts": ["DeltaEval is a professional evaluation framework."],
                        },
                    },
                    {
                        "contains": "evaluate",
                        "payload": {
                            "answer": "It evaluates LLM, RAG, and agent systems.",
                            "contexts": ["It evaluates LLM, RAG, and agent systems."],
                        },
                    },
                ],
                "fallback": {"answer": "unknown", "contexts": ["unknown"]},
            },
        )
        dataset = DatasetSpec(
            name="support_qa",
            input_schema={"question": "string"},
            output_schema={"answer": "string"},
            examples=[
                DatasetExample(
                    input={"question": "What is DeltaEval?"},
                    expected_output={"answer": "DeltaEval is a professional evaluation framework."},
                    labels={"topic": "overview"},
                ),
                DatasetExample(
                    input={"question": "What does it evaluate?"},
                    expected_output={"answer": "It evaluates LLM, RAG, and agent systems."},
                    labels={"topic": "capabilities"},
                ),
            ],
        )
        self.framework.register_dataset(dataset)
        self.run_spec = RunSpec(
            name="baseline",
            task=TaskSpec(name="qa", input_keys=("question",), output_keys=("answer",)),
            dataset_name="support_qa",
            eval_spec=EvalSpec(
                evaluators=(
                    "exact_match",
                    "semantic_match",
                    "structured_validation",
                    "retrieval_quality",
                    "groundedness",
                    "context_efficiency",
                    "agent_trajectory",
                ),
                release_gates=(ReleaseGate(metric_name="exact_match", minimum=0.5),),
            ),
        )
        self.framework.submit_run_spec(self.run_spec)

    def test_run_produces_scorecard_traces_and_artifacts(self) -> None:
        result = self.framework.run(
            self.run_spec,
            executor=lambda example: {
                "answer": (
                    "DeltaEval is a professional evaluation framework."
                    if "DeltaEval" in example["question"]
                    else "It evaluates LLM, RAG, and agent systems."
                ),
                "contexts": [
                    "DeltaEval is a professional evaluation framework for LLM, RAG, and agent systems."
                ],
                "evidence": [
                    {
                        "id": "doc-1",
                        "text": "DeltaEval is a professional evaluation framework for LLM, RAG, and agent systems.",
                    }
                ],
                "tool_calls": [{"tool_name": "search_docs", "arguments": {"q": example["question"]}, "output": {"hits": 1}}],
                "state_transitions": ["start", "retrieve", "answer"],
                "confidence": 0.9,
            },
            evaluators=[
                ExactMatchEvaluator(),
                SemanticMatchEvaluator(),
                StructuredValidationEvaluator(),
                RetrievalQualityEvaluator(),
                GroundednessEvaluator(),
                ContextEfficiencyEvaluator(),
                AgentTrajectoryEvaluator(),
            ],
        )
        self.assertEqual(result.run.status, "completed")
        self.assertGreater(result.scorecard.global_score, 0.6)
        self.assertTrue(result.gate_report["passed"])
        self.assertGreaterEqual(len(result.traces), 4)
        self.assertEqual(len(self.framework.list_runs()), 1)

    def test_rag_retrieval_evaluator_uses_trace_hits_as_first_class_evidence(self) -> None:
        example = DatasetExample(
            input={"question": "What is DeltaEval?"},
            expected_output={"answer": "DeltaEval is a professional evaluation framework."},
            labels={"evidence_keywords": ["professional evaluation framework"]},
        )
        trace = [
            TraceSpan(
                run_id="run_rag",
                name="retrieval",
                kind="retrieval",
                retrieval_hits=[
                    RetrievalHit(
                        document_id="doc-1",
                        chunk_id="c1",
                        text="DeltaEval is a professional evaluation framework for LLM systems.",
                        score=0.99,
                        rank=1,
                        attributed=True,
                    ),
                    RetrievalHit(
                        document_id="doc-noise",
                        chunk_id="c9",
                        text="Weather forecasts discuss tomorrow rain and wind.",
                        score=0.2,
                        rank=2,
                    ),
                ],
            )
        ]
        metrics = RetrievalQualityEvaluator().evaluate(
            example=example,
            prediction={"answer": "DeltaEval is a professional evaluation framework.", "citations": [{"document_id": "doc-1", "chunk_id": "c1"}]},
            trace=trace,
            run_spec=self.run_spec,
        )
        by_name = {metric.metric_name: metric for metric in metrics}
        self.assertEqual(
            set(by_name),
            {"retrieval_coverage", "retrieval_ranking_quality", "citation_precision", "citation_recall", "context_noise", "retrieval_quality"},
        )
        self.assertEqual(by_name["retrieval_coverage"].score, 1.0)
        self.assertEqual(by_name["citation_precision"].score, 1.0)
        self.assertEqual(by_name["citation_recall"].score, 1.0)
        self.assertLess(by_name["context_noise"].score, 1.0)
        self.assertIn("doc-noise:c9", by_name["context_noise"].details["noisy_hit_ids"])
        self.assertEqual(by_name["retrieval_quality"].details["context_source"], "trace.retrieval_hits")
        self.assertEqual(by_name["retrieval_quality"].details["scoring_method"], "term_overlap_retrieval")
        self.assertEqual(by_name["retrieval_quality"].details["ranking_method"], "rank_discounted_term_overlap")
        self.assertIn("component_scores", by_name["retrieval_quality"].details)

    def test_rag_retrieval_evaluator_emits_gold_chunk_ranking_metrics(self) -> None:
        example = DatasetExample(
            input={"question": "What does DeltaEval evaluate?"},
            expected_output={"answer": "DeltaEval evaluates LLM, RAG, and agent systems."},
            labels={"gold_chunks": [{"document_id": "doc-gold", "chunk_id": "c2"}]},
        )
        trace = [
            TraceSpan(
                run_id="run_ranking",
                name="retrieval",
                kind="retrieval",
                retrieval_hits=[
                    RetrievalHit(document_id="doc-noise", chunk_id="c1", text="Weather forecasts discuss rain.", score=0.7, rank=1),
                    RetrievalHit(document_id="doc-gold", chunk_id="c2", text="DeltaEval evaluates LLM, RAG, and agent systems.", score=0.6, rank=2),
                ],
            )
        ]
        metrics = RetrievalQualityEvaluator().evaluate(example=example, prediction={"answer": "DeltaEval evaluates LLM, RAG, and agent systems."}, trace=trace, run_spec=self.run_spec)
        by_name = {metric.metric_name: metric for metric in metrics}
        self.assertIn("retrieval_ndcg", by_name)
        self.assertIn("retrieval_mrr", by_name)
        self.assertAlmostEqual(by_name["retrieval_mrr"].score, 0.5)
        self.assertIn("doc-gold:c2", by_name["retrieval_ndcg"].details["reference_hit_ids"])
        self.assertEqual(by_name["retrieval_ndcg"].details["scoring_method"], "gold_chunk_rank_metric")

    def test_answer_metric_details_expose_heuristic_scoring_methods(self) -> None:
        example = DatasetExample(
            input={"question": "Can support disable SSO?"},
            expected_output={"answer": "Support must not disable SSO."},
        )
        prediction = {"answer": "Support must not disable SSO."}

        semantic = SemanticMatchEvaluator().evaluate(example=example, prediction=prediction, trace=[], run_spec=self.run_spec)[0]
        judge = create_builtin_evaluator("heuristic_judge_score").evaluate(example=example, prediction=prediction, trace=[], run_spec=self.run_spec)[0]
        legacy_judge = create_builtin_evaluator("judge_score").evaluate(example=example, prediction=prediction, trace=[], run_spec=self.run_spec)[0]

        self.assertEqual(semantic.details["scoring_method"], "token_f1")
        self.assertIn("no embeddings", semantic.details["limitations"])
        self.assertIn("external LLM calls", semantic.details["limitations"])
        self.assertEqual(judge.details["scoring_method"], "heuristic_judge_token_f1")
        self.assertEqual(judge.metric_name, "heuristic_judge_score")
        self.assertEqual(legacy_judge.metric_name, "judge_score")
        self.assertEqual(judge.details["judge_name"], "heuristic_judge")
        self.assertIn("no embeddings", judge.details["limitations"])
        self.assertIn("external LLM calls", judge.details["limitations"])

    def test_semantic_match_negation_overlap_is_labeled_as_heuristic(self) -> None:
        example = DatasetExample(
            input={"question": "Can support disable SSO?"},
            expected_output={"answer": "Support must not disable SSO."},
        )
        prediction = {"answer": "Support may disable SSO."}

        metric = SemanticMatchEvaluator().evaluate(example=example, prediction=prediction, trace=[], run_spec=self.run_spec)[0]

        self.assertGreater(metric.score, 0.5)
        self.assertEqual(metric.details["scoring_method"], "token_f1")
        self.assertIn("lexical token-overlap heuristic", metric.details["limitations"])
        self.assertIn("no embeddings", metric.details["limitations"])

    def test_groundedness_and_context_efficiency_use_retrieval_hits_without_contexts(self) -> None:
        example = DatasetExample(
            input={"question": "What does it evaluate?"},
            expected_output={"answer": "It evaluates LLM, RAG, and agent systems."},
        )
        trace = [
            TraceSpan(
                run_id="run_grounded",
                name="retrieval",
                kind="retrieval",
                retrieval_hits=[
                    RetrievalHit(
                        document_id="doc-2",
                        chunk_id="c2",
                        text="DeltaEval evaluates LLM, RAG, and agent systems with traces.",
                        score=0.95,
                        rank=1,
                        attributed=True,
                    )
                ],
            )
        ]
        prediction = {"answer": "It evaluates LLM, RAG, and agent systems."}
        grounded = GroundednessEvaluator().evaluate(example=example, prediction=prediction, trace=trace, run_spec=self.run_spec)
        efficiency = ContextEfficiencyEvaluator().evaluate(example=example, prediction=prediction, trace=trace, run_spec=self.run_spec)[0]
        grounded_by_name = {metric.metric_name: metric for metric in grounded}
        self.assertGreater(grounded_by_name["groundedness"].score, 0.0)
        self.assertIn("doc-2:c2", grounded_by_name["groundedness_by_chunk"].details["chunk_scores"][0]["hit_id"])
        self.assertEqual(efficiency.details["context_source"], "trace.retrieval_hits")

    def test_groundedness_emits_claim_level_support_scores(self) -> None:
        example = DatasetExample(
            input={"question": "What is DeltaEval?"},
            expected_output={"answer": "DeltaEval evaluates RAG systems."},
        )
        trace = [
            TraceSpan(
                run_id="run_claims",
                name="retrieval",
                kind="retrieval",
                retrieval_hits=[
                    RetrievalHit(document_id="doc-claim", chunk_id="c1", text="DeltaEval evaluates RAG systems.", score=0.9, rank=1)
                ],
            )
        ]
        prediction = {"answer": "DeltaEval evaluates RAG systems. It manages weather forecasts."}
        metrics = GroundednessEvaluator().evaluate(example=example, prediction=prediction, trace=trace, run_spec=self.run_spec)
        by_name = {metric.metric_name: metric for metric in metrics}
        self.assertIn("claim_groundedness", by_name)
        self.assertLess(by_name["claim_groundedness"].score, 1.0)
        self.assertEqual(len(by_name["claim_groundedness"].details["claim_scores"]), 2)

    def test_rag_gold_candidates_and_dataset_materialization(self) -> None:
        source_example = self.framework.app.engine.dataset_store.get_dataset("support_qa").examples[0]
        result = self.framework.run(
            self.run_spec,
            executor=lambda _: {
                "answer": "DeltaEval is a professional evaluation framework.",
                "retrieval_hits": [
                    {
                        "document_id": "doc-gold",
                        "chunk_id": "c1",
                        "text": "DeltaEval is a professional evaluation framework.",
                        "score": 0.97,
                        "rank": 1,
                        "attributed": True,
                    },
                    {
                        "document_id": "doc-noise",
                        "chunk_id": "c9",
                        "text": "Weather forecasts discuss tomorrow rain.",
                        "score": 0.2,
                        "rank": 2,
                    },
                ],
            },
            evaluators=[RetrievalQualityEvaluator()],
        )
        self.framework.submit_feedback(
            FeedbackRecord(
                run_id=result.run.id,
                example_id=source_example.id,
                label="gold_override",
                gold_override={"expected_output": {"answer": "DeltaEval is a professional evaluation framework."}},
            )
        )
        candidates = self.framework.app.list_rag_gold_candidates(result.run.id, example_id=source_example.id)
        self.assertTrue(any(item["selection_reason"] == "attributed" for item in candidates))
        self.assertTrue(any(item["selection_reason"] == "unselected" for item in candidates))

        dataset = self.framework.app.materialize_rag_gold_dataset(
            run_id=result.run.id,
            name="support_qa_gold",
            include_attributed_only=True,
            actor="curator",
        )
        self.assertEqual(dataset.dataset_kind, "gold")
        self.assertEqual(dataset.parent_dataset_id, self.framework.app.engine.dataset_store.get_dataset("support_qa").id)
        self.assertEqual(dataset.examples[0].labels["gold_chunks"][0]["document_id"], "doc-gold")
        self.assertEqual(dataset.examples[0].labels["materialized_from"], "rag_gold_curation")

    def test_compare_and_feedback_roundtrip(self) -> None:
        strong = self.framework.run(
            self.run_spec,
            executor=lambda _: {
                "answer": "DeltaEval is a professional evaluation framework.",
                "contexts": ["DeltaEval is a professional evaluation framework."],
                "evidence": [{"id": "doc-1", "text": "DeltaEval is a professional evaluation framework."}],
                "state_transitions": ["start", "answer"],
            },
            evaluators=[ExactMatchEvaluator(), GroundednessEvaluator()],
        )
        weak = self.framework.run(
            self.run_spec,
            executor=lambda _: {
                "answer": "It is a dashboard.",
                "contexts": ["Random context."],
                "evidence": [{"id": "doc-x", "text": "Random context."}],
                "state_transitions": ["start", "loop", "loop"],
            },
            evaluators=[ExactMatchEvaluator(), GroundednessEvaluator(), AgentTrajectoryEvaluator()],
        )
        comparison = self.framework.compare(strong.scorecard, weak.scorecard)
        self.assertGreaterEqual(comparison.report.summary["regression_count"], 1)

        feedback = self.framework.submit_feedback(
            FeedbackRecord(run_id=strong.run.id, label="approved", notes="Looks good.")
        )
        detail = self.framework.get_run_detail(strong.run.id)
        self.assertEqual(detail["feedback"][0]["id"], feedback.id)

    def test_agent_trajectory_evaluator_uses_trace_tools_and_path_diagnostics(self) -> None:
        example = DatasetExample(
            input={"task": "Find the status"},
            expected_output={"answer": "The deployment is healthy."},
        )
        started = datetime.now(UTC)
        trace = [
            TraceSpan(
                run_id="run_agent",
                name="example:agent",
                kind="run",
                started_at=started,
                ended_at=started + timedelta(milliseconds=50),
                tool_calls=[
                    ToolCall(tool_name="search", arguments={"q": "deployment"}, output={"status": "healthy"}, latency_ms=30, success=True),
                    ToolCall(tool_name="search", arguments={"q": "deployment"}, output={}, latency_ms=20, success=True),
                    ToolCall(tool_name="deploy", arguments={"env": "prod"}, output={"error": "denied"}, latency_ms=80, success=False),
                ],
                state_transitions=[
                    AgentStateTransition(from_state="start", to_state="search", action="tool:search", reason="Find deployment state."),
                    AgentStateTransition(from_state="search", to_state="search", action="retry", reason="Repeated empty lookup.", success=False),
                    AgentStateTransition(from_state="search", to_state="deploy", action="tool:deploy", reason="Attempt remediation."),
                ],
                cost=0.2,
                tokens=120,
            ),
            TraceSpan(
                run_id="run_agent",
                name="tool:deploy",
                kind="tool",
                status="failed",
                started_at=started,
                ended_at=started + timedelta(milliseconds=80),
            ),
        ]
        spec = RunSpec(
            name="agent-diagnostics",
            task=TaskSpec(name="agent", input_keys=("task",), output_keys=("answer",)),
            dataset_name="support_qa",
            eval_spec=EvalSpec(
                evaluators=("agent_trajectory",),
                thresholds={"agent_path_cost_budget": 0.1, "agent_path_latency_ms_budget": 100},
            ),
        )
        metrics = AgentTrajectoryEvaluator().evaluate(
            example=example,
            prediction={"answer": "Deployment unknown.", "state_transitions": ["start", "search", "search", "deploy"]},
            trace=trace,
            run_spec=spec,
        )
        by_name = {metric.metric_name: metric for metric in metrics}
        self.assertIn("agent_tool_failure_score", by_name)
        self.assertIn("agent_loop_score", by_name)
        self.assertIn("agent_dead_end_score", by_name)
        self.assertIn("agent_tool_efficiency", by_name)
        self.assertIn("agent_path_cost_efficiency", by_name)
        self.assertIn("agent_task_completion", by_name)
        self.assertLess(by_name["agent_tool_failure_score"].score, 1.0)
        self.assertLess(by_name["agent_loop_score"].score, 1.0)
        self.assertLess(by_name["agent_dead_end_score"].score, 1.0)
        self.assertLess(by_name["agent_path_cost_efficiency"].score, 1.0)
        self.assertEqual(by_name["agent_trajectory"].details["tool_failure_count"], 2)
        self.assertEqual(by_name["agent_trajectory"].details["state_transition_source"], "trace.state_transitions")
        self.assertEqual(by_name["agent_trajectory"].details["failed_transition_count"], 1)
        self.assertIn("search:{'q': 'deployment'}", by_name["agent_trajectory"].details["duplicate_tool_signatures"])
        self.assertEqual(by_name["agent_trajectory"].details["scoring_method"], "trajectory_heuristic")
        self.assertIn("component_scores", by_name["agent_trajectory"].details)

    def test_agent_runtime_persists_queryable_diagnostic_metrics(self) -> None:
        result = self.framework.run(
            self.run_spec,
            executor=lambda _: {
                "answer": "It evaluates LLM, RAG, and agent systems.",
                "tool_calls": [
                    {"tool_name": "search_docs", "arguments": {"q": "agent"}, "output": {"hits": 1}, "latency_ms": 12.0, "success": True}
                ],
                "state_transitions": ["start", "search", "answer"],
            },
            evaluators=[AgentTrajectoryEvaluator()],
        )
        metric_names = {metric.metric_name for metric in result.scorecard.metric_results}
        self.assertIn("agent_tool_failure_score", metric_names)
        self.assertIn("agent_task_completion", metric_names)
        persisted = self.framework.app.list_run_metric_results(result.run.id, metric_name="agent_task_completion")
        self.assertEqual(persisted[0]["metric_name"], "agent_task_completion")

    def test_production_trace_ingest(self) -> None:
        response = self.framework.ingest_production_trace(
            ProductionTraceIngest(
                source="prod-gateway",
                trace=[TraceSpan(run_id="external-run", name="prod-span", kind="run")],
            )
        )
        self.assertEqual(response["ingested"], 1)

    def test_analytical_queries_and_replay_workflow(self) -> None:
        baseline = self.framework.run(
            self.run_spec,
            executor=lambda _: {
                "answer": "DeltaEval is a professional evaluation framework.",
                "contexts": ["DeltaEval is a professional evaluation framework."],
                "retrieval_hits": [{"document_id": "doc-1", "chunk_id": "c1", "text": "DeltaEval is a professional evaluation framework.", "score": 0.9}],
                "judge_decisions": [{"judge_name": "heuristic", "score": 0.8, "verdict": "pass"}],
            },
            evaluators=[ExactMatchEvaluator(), GroundednessEvaluator()],
        )
        tree = self.framework.app.get_run_traces(baseline.run.id)
        self.assertEqual(tree["run_id"], baseline.run.id)
        self.assertGreaterEqual(len(tree["spans"]), 1)

        shadow = self.framework.app.materialize_dataset_from_production(
            source_trace_ids=[baseline.run.id],
            name="shadow_dataset",
        )
        self.assertEqual(shadow.dataset_kind, "production_derived")

        replay_spec = RunSpec(
            name="shadow-replay",
            task=self.run_spec.task,
            dataset_name=shadow.name,
            eval_spec=self.run_spec.eval_spec,
        )
        replay = self.framework.app.replay_run(
            baseline=scorecard_from_dict(self.framework.app.get_run_scorecard(baseline.run.id)),
            run_spec=replay_spec,
            executor=lambda example: {"answer": example.get("answer", ""), "contexts": [example.get("answer", "")]},
            evaluators=[ExactMatchEvaluator(), GroundednessEvaluator()],
        )
        self.assertIn("comparison", replay)
        self.assertIn("gate_report", replay)

    def test_named_runtime_start_run_path(self) -> None:
        result = self.framework.start_run(
            run_spec_name=self.run_spec.name,
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match", "groundedness"],
        )
        self.assertEqual(result.run.status, "completed")
        self.assertEqual(result.run.summary["environment"], "dev")
        self.assertIn("gate_evaluations", result.run.summary)

    def test_duplicate_dataset_and_feedback_are_rejected(self) -> None:
        with self.assertRaises(ConflictIssue):
            self.framework.register_dataset(
                DatasetSpec(
                    name="support_qa",
                    examples=[
                        DatasetExample(
                            input={"question": "duplicate"},
                            expected_output={"answer": "duplicate"},
                        )
                    ],
                )
            )

        result = self.framework.start_run(
            run_spec_name=self.run_spec.name,
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match", "groundedness"],
        )
        feedback = FeedbackRecord(run_id=result.run.id, label="approved", notes="stable")
        self.framework.submit_feedback(feedback)
        with self.assertRaises(ConflictIssue):
            self.framework.submit_feedback(feedback)

    def test_materialize_rejects_unknown_trace_and_empty_examples(self) -> None:
        with self.assertRaises(NotFoundIssue):
            self.framework.app.materialize_dataset_from_production(
                source_trace_ids=["missing-run"],
                name="broken_shadow",
            )

        self.framework.ingest_production_trace(
            ProductionTraceIngest(
                source="prod-gateway",
                trace=[TraceSpan(run_id="trace-without-root", name="tool", kind="tool")],
            )
        )
        with self.assertRaises(ValidationIssue):
            self.framework.app.materialize_dataset_from_production(
                source_trace_ids=["trace-without-root"],
                name="empty_shadow",
            )

    def test_release_control_distinguishes_pending_gate_state(self) -> None:
        self.framework.app.engine.run_store.create_run(
            RunRecord(
                id="run_pending",
                run_spec_id=self.run_spec.id,
                name="pending-run",
                dataset_name="support_qa",
                status="queued",
                summary={},
            )
        )
        control_rows = self.framework.app.list_release_control()
        pending = next(row for row in control_rows if row["run_id"] == "run_pending")
        self.assertEqual(pending["gate_status"], "pending")
        self.assertIsNone(pending["gate_passed"])

    def test_analytics_read_model_and_release_decisions(self) -> None:
        result = self.framework.run(
            RunSpec(
                name="analytics-run",
                task=self.run_spec.task,
                dataset_name=self.run_spec.dataset_name,
                eval_spec=EvalSpec(evaluators=("exact_match",), release_gates=(ReleaseGate(metric_name="exact_match", minimum=1.0),)),
            ),
            executor=lambda _: {"answer": "wrong", "contexts": ["noise"]},
            evaluators=[ExactMatchEvaluator()],
        )
        metrics = self.framework.app.list_run_metric_results(result.run.id, metric_name="exact_match", passed=False)
        self.assertEqual(metrics[0]["metric_name"], "exact_match")
        self.framework.app.engine.analytics_store = InMemoryAnalyticsStore()
        legacy_metrics = self.framework.app.list_run_metric_results(result.run.id, metric_name="exact_match", passed=False)
        self.assertEqual(legacy_metrics[0]["metric_name"], "exact_match")
        failures = self.framework.app.list_run_failure_modes(result.run.id, category="answer_correctness")
        self.assertEqual(failures[0]["probable_cause"], "Candidate answer differs from reference.")
        self.assertEqual(failures[0]["recommended_action"], "Inspect failed examples and update model, prompt, or gold output.")

        blocked = self.framework.app.create_release_decision(run_id=result.run.id, decision="blocked", actor="reviewer")
        self.assertEqual(blocked.reviewer, "reviewer")
        with self.assertRaises(ValidationIssue):
            self.framework.app.create_release_decision(run_id=result.run.id, decision="override", actor="reviewer")
        override = self.framework.app.create_release_decision(
            run_id=result.run.id,
            decision="override",
            actor="admin",
            override_reason="Known acceptable regression.",
        )
        self.assertEqual(self.framework.app.get_release_decision(override.id)["decision"], "override")
        release_row = next(row for row in self.framework.app.list_release_control() if row["run_id"] == result.run.id)
        self.assertEqual(release_row["latest_decision"]["decision"], "override")

    def test_in_memory_run_job_store_claims_oldest_and_enforces_idempotency(self) -> None:
        store = InMemoryRunJobStore()
        first = store.create_job(
            RunJobRecord(
                run_id="run_1",
                run_spec_name="baseline",
                runtime_name="baseline-runtime",
                evaluator_names=("exact_match",),
                idempotency_key="job_1",
            )
        )
        second = store.create_job(
            RunJobRecord(
                run_id="run_2",
                run_spec_name="baseline",
                runtime_name="baseline-runtime",
                evaluator_names=("exact_match",),
            )
        )
        self.assertEqual(store.get_job_by_idempotency_key("job_1").id, first.id)
        with self.assertRaises(ValueError):
            store.create_job(
                RunJobRecord(
                    run_id="run_3",
                    run_spec_name="baseline",
                    runtime_name="baseline-runtime",
                    evaluator_names=("exact_match",),
                    idempotency_key="job_1",
                )
            )

        claimed = store.claim_next_queued()
        self.assertEqual(claimed.id, first.id)
        self.assertEqual(claimed.status, "running")
        self.assertEqual(claimed.attempts, 1)
        self.assertEqual(store.list_jobs(status="queued")[0].id, second.id)

    def test_run_job_enqueue_process_cancel_and_retry(self) -> None:
        queued = self.framework.enqueue_run_job(
            self.run_spec,
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match", "groundedness"],
            idempotency_key="baseline-job",
            max_attempts=2,
        )
        duplicate = self.framework.enqueue_run_job(
            self.run_spec,
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match", "groundedness"],
            idempotency_key="baseline-job",
            max_attempts=2,
        )
        self.assertTrue(duplicate["idempotent"])
        self.assertEqual(duplicate["job"].id, queued["job"].id)

        cancelled = self.framework.app.cancel_run_job(queued["job"].id)
        self.assertEqual(cancelled["job"].status, "cancelled")
        with self.assertRaises(ConflictIssue):
            self.framework.app.cancel_run_job(queued["job"].id)

        runnable = self.framework.enqueue_run_job(
            RunSpec(
                name="job-success",
                task=self.run_spec.task,
                dataset_name=self.run_spec.dataset_name,
                eval_spec=self.run_spec.eval_spec,
            ),
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match", "groundedness"],
        )
        processed = self.framework.process_next_run_job()
        self.assertTrue(processed["processed"])
        self.assertEqual(processed["job"].id, runnable["job"].id)
        self.assertEqual(processed["job"].status, "completed")
        self.assertEqual(processed["run"].status, "completed")

    def test_run_job_failure_requeues_then_manual_retry(self) -> None:
        self.framework.app.execution_backend = FailingExecutionBackend()
        queued = self.framework.enqueue_run_job(
            RunSpec(
                name="job-failure",
                task=self.run_spec.task,
                dataset_name=self.run_spec.dataset_name,
                eval_spec=self.run_spec.eval_spec,
            ),
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match"],
            max_attempts=2,
        )
        first = self.framework.process_next_run_job()
        self.assertEqual(first["job"].status, "queued")
        self.assertIn("executor failed", first["error"])
        second = self.framework.process_next_run_job()
        self.assertEqual(second["job"].status, "failed")
        retried = self.framework.app.retry_run_job(queued["job"].id)
        self.assertEqual(retried["job"].status, "queued")
        self.assertEqual(retried["job"].max_attempts, 3)

    def test_run_job_running_cancel_recovery_and_timeout(self) -> None:
        queued = self.framework.enqueue_run_job(
            RunSpec(
                name="job-running-cancel",
                task=self.run_spec.task,
                dataset_name=self.run_spec.dataset_name,
                eval_spec=self.run_spec.eval_spec,
            ),
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match"],
            max_attempts=2,
            timeout_seconds=1,
        )
        claimed = self.framework.app.run_job_store.claim_next_queued(lease_seconds=1)
        self.assertEqual(claimed.status, "running")
        cancelled = self.framework.app.cancel_run_job(queued["job"].id)
        self.assertIsNotNone(cancelled["job"].cancel_requested_at)
        self.assertEqual(cancelled["job"].status, "running")

        stale = self.framework.app.run_job_store.get_job(queued["job"].id)
        stale.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        self.framework.app.run_job_store.update_job(stale)
        recovered = self.framework.app.recover_stale_run_jobs()
        self.assertEqual(recovered["recovered"], 1)
        self.assertEqual(self.framework.app.get_run_job(queued["job"].id).status, "queued")
        recovered_job = self.framework.app.get_run_job(queued["job"].id)
        recovered_job.status = "cancelled"
        self.framework.app.run_job_store.update_job(recovered_job)

        timeout_job = self.framework.enqueue_run_job(
            RunSpec(
                name="job-timeout",
                task=self.run_spec.task,
                dataset_name=self.run_spec.dataset_name,
                eval_spec=self.run_spec.eval_spec,
            ),
            runtime_name="baseline-runtime",
            evaluator_names=["exact_match"],
            max_attempts=1,
            timeout_seconds=1,
        )
        claimed_timeout = self.framework.app.run_job_store.claim_next_queued(lease_seconds=60)
        claimed_timeout.claimed_at = datetime.now(UTC) - timedelta(seconds=10)
        self.framework.app.run_job_store.update_job(claimed_timeout)
        recovered_timeout = self.framework.app.recover_stale_run_jobs()
        self.assertEqual(recovered_timeout["recovered"], 1)
        self.assertEqual(self.framework.app.get_run_job(timeout_job["job"].id).status, "failed")


if __name__ == "__main__":
    unittest.main()

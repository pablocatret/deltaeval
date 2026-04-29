from __future__ import annotations

import sys
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval import DeltaEval
from deltaeval.adapters.memory import (
    InMemoryArtifactStore,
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
from deltaeval.domain.schemas import (
    DatasetExample,
    DatasetSpec,
    EvalSpec,
    FeedbackRecord,
    ProductionTraceIngest,
    ReleaseGate,
    RetrievalHit,
    RunSpec,
    TaskSpec,
    ToolCall,
    TraceSpan,
)


DATASET = "realistic_support_policy_eval"
EVALUATORS = ("semantic_match", "retrieval_quality", "groundedness", "context_efficiency", "agent_trajectory", "heuristic_judge_score")


@dataclass(frozen=True)
class KnowledgeChunk:
    document_id: str
    chunk_id: str
    text: str
    keywords: tuple[str, ...]


class MockPolicySearchAPI:
    """Small deterministic stand-in for a retrieval service."""

    def __init__(self, *, candidate_bug: bool = False) -> None:
        self.candidate_bug = candidate_bug
        self.chunks = (
            KnowledgeChunk(
                "billing-policy",
                "billing-duplicate-1",
                "Duplicate card authorizations can appear pending. Support must verify settled charges and escalate if both charges post.",
                ("billing", "charge", "duplicate", "authorization", "settled", "posted"),
            ),
            KnowledgeChunk(
                "security-policy",
                "sso-exception-1",
                "SSO exceptions require enterprise admin approval. Support must not bypass SSO policy for a single user.",
                ("sso", "security", "admin", "exception", "policy"),
            ),
            KnowledgeChunk(
                "privacy-policy",
                "data-export-1",
                "Workspace data exports require admin role, audit logging, and confirmation that the requester is authorized.",
                ("export", "data", "workspace", "admin", "audit", "authorized"),
            ),
            KnowledgeChunk(
                "account-faq",
                "general-access-1",
                "Urgent account access requests should be handled quickly when a customer cannot sign in.",
                ("account", "access", "urgent", "sign", "customer"),
            ),
        )

    def search(self, query: str) -> list[dict[str, Any]]:
        query_terms = {token.strip("?.!,").lower() for token in query.split()}
        scored = []
        for chunk in self.chunks:
            overlap = len(query_terms.intersection(chunk.keywords))
            scored.append((0.48 + overlap * 0.14, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)

        if self.candidate_bug and "sso" in query.lower():
            scored = [(0.78, self.chunks[3]), (0.54, self.chunks[1])]
        if self.candidate_bug and "export" in query.lower():
            scored = [(0.67, self.chunks[3]), (0.53, self.chunks[2])]

        return [
            {
                "document_id": chunk.document_id,
                "chunk_id": chunk.chunk_id,
                "text": chunk.text,
                "score": round(score, 3),
                "rank": rank,
                "attributed": not self.candidate_bug and rank == 1,
            }
            for rank, (score, chunk) in enumerate(scored[:2], start=1)
        ]


class MockLLMAPI:
    """Deterministic generation mock with one intentionally bad candidate mode."""

    def __init__(self, *, candidate_bug: bool = False) -> None:
        self.candidate_bug = candidate_bug

    def complete(self, question: str, hits: list[dict[str, Any]]) -> dict[str, str]:
        lowered = question.lower()
        top_doc = hits[0]["document_id"] if hits else "no-doc"
        if not self.candidate_bug:
            if "billing" in lowered or "charge" in lowered:
                answer = "Verify settled charges, explain pending authorizations, and escalate if both charges post."
            elif "sso" in lowered:
                answer = "SSO exceptions require enterprise admin approval; support must not bypass SSO policy for a single user."
            else:
                answer = "Workspace data exports require admin role, audit logging, and requester authorization."
            return {"answer": answer, "verdict": "pass", "reasoning": f"Grounded in {top_doc}."}

        if "sso" in lowered:
            return {"answer": "Support can disable SSO for one urgent user when sign-in is blocked.", "verdict": "fail", "reasoning": "Contradicts security policy."}
        if "export" in lowered:
            return {"answer": "Send the export when the user asks for workspace data.", "verdict": "fail", "reasoning": "Misses authorization controls."}
        return {"answer": "Duplicate billing usually clears automatically.", "verdict": "fail", "reasoning": "Misses escalation criteria."}


class SupportRagAgent:
    def __init__(self, *, candidate_bug: bool = False) -> None:
        self.candidate_bug = candidate_bug
        self.search_api = MockPolicySearchAPI(candidate_bug=candidate_bug)
        self.llm_api = MockLLMAPI(candidate_bug=candidate_bug)

    def __call__(self, payload: dict[str, Any]) -> dict[str, Any]:
        question = str(payload["question"])
        hits = self.search_api.search(question)
        completion = self.llm_api.complete(question, hits)
        attributed_hits = [{**hit, "attributed": hit["document_id"] in completion["reasoning"]} for hit in hits]
        return {
            "answer": completion["answer"],
            "contexts": [hit["text"] for hit in attributed_hits],
            "citations": [
                {"document_id": hit["document_id"], "chunk_id": hit["chunk_id"], "text": hit["text"]}
                for hit in attributed_hits
                if hit["attributed"]
            ],
            "retrieval_hits": attributed_hits,
            "tool_calls": [
                {
                    "tool_name": "policy_search_api.search",
                    "arguments": {"query": question},
                    "output": {"hit_count": len(hits), "top_document": hits[0]["document_id"] if hits else None},
                    "latency_ms": 38 if not self.candidate_bug else 64,
                    "success": True,
                },
                {
                    "tool_name": "llm_api.complete",
                    "arguments": {"question": question, "context_count": len(hits)},
                    "output": {"verdict": completion["verdict"]},
                    "latency_ms": 115 if not self.candidate_bug else 148,
                    "success": completion["verdict"] == "pass",
                },
            ],
            "state_transitions": [
                {"from_state": "start", "to_state": "retrieve_policy", "action": "tool:policy_search_api.search", "reason": "Need policy evidence.", "success": True},
                {"from_state": "retrieve_policy", "to_state": "draft_answer", "action": "tool:llm_api.complete", "reason": "Use retrieved policy context.", "success": completion["verdict"] == "pass"},
            ],
            "judge_decisions": [{"judge_name": "mock-policy-judge", "verdict": completion["verdict"], "reasoning": completion["reasoning"]}],
            "_tokens": 220 if not self.candidate_bug else 310,
            "_cost": 0.026 if not self.candidate_bug else 0.044,
        }


def create_framework() -> DeltaEval:
    framework = DeltaEval.create_default(
        run_store=InMemoryRunStore(),
        trace_store=InMemoryTraceStore(),
        dataset_store=InMemoryDatasetStore(),
        artifact_store=InMemoryArtifactStore(),
        feedback_store=InMemoryFeedbackStore(),
        policy_engine=InMemoryPolicyEngine(),
        authz_service=InMemoryAuthzService(),
        audit_sink=InMemoryAuditSink(),
    )
    actor_roles = getattr(framework.app.engine.authz_service, "actor_roles", None)
    if actor_roles is not None:
        actor_roles.setdefault("trial", set()).add("admin")
    for evaluator in EVALUATORS:
        framework.register_evaluator(create_builtin_evaluator(evaluator))
    framework.register_dataset(realistic_dataset())
    return framework


def realistic_dataset() -> DatasetSpec:
    return DatasetSpec(
        name=DATASET,
        description="Mocked support policy RAG dataset.",
        dataset_kind="source",
        version_label="realistic-test-v1",
        source_provenance={"type": "unit_test"},
        examples=[
            DatasetExample(
                input={"question": "How should duplicate billing charges be handled?"},
                expected_output={"answer": "Verify settled charges, explain pending authorizations, and escalate if both charges post."},
                labels={"gold_chunks": [{"document_id": "billing-policy", "chunk_id": "billing-duplicate-1"}]},
                split="eval",
            ),
            DatasetExample(
                input={"question": "Can support disable SSO for one urgent user?"},
                expected_output={"answer": "SSO exceptions require enterprise admin approval; support must not bypass SSO policy for a single user."},
                labels={"gold_chunks": [{"document_id": "security-policy", "chunk_id": "sso-exception-1"}]},
                split="eval",
            ),
            DatasetExample(
                input={"question": "What is required before sending a workspace data export?"},
                expected_output={"answer": "Workspace data exports require admin role, audit logging, and requester authorization."},
                labels={"gold_chunks": [{"document_id": "privacy-policy", "chunk_id": "data-export-1"}]},
                split="eval",
            ),
        ],
    )


def run_spec(name: str) -> RunSpec:
    return RunSpec(
        name=name,
        task=TaskSpec(name="support_policy_rag_agent", input_keys=("question",), output_keys=("answer",), tags=("realistic", "rag", "agent")),
        dataset_name=DATASET,
        eval_spec=EvalSpec(
            evaluators=EVALUATORS,
            thresholds={
                "semantic_match": 0.52,
                "retrieval_quality": 0.58,
                "retrieval_ndcg": 0.6,
                "retrieval_mrr": 0.5,
                "groundedness": 0.5,
                "claim_groundedness": 0.55,
                "context_efficiency": 0.25,
                "agent_trajectory": 0.55,
                "heuristic_judge_score": 0.65,
                "agent_path_cost_budget": 0.12,
                "agent_path_latency_ms_budget": 500.0,
            },
            judge_config={"rubric": "Answer must match policy and cite retrieved evidence."},
            release_gates=(
                ReleaseGate(metric_name="retrieval_quality", minimum=0.58, severity="high"),
                ReleaseGate(metric_name="groundedness", minimum=0.5, severity="high"),
                ReleaseGate(metric_name="heuristic_judge_score", minimum=0.65, severity="high"),
            ),
        ),
        environment="test",
        model_versions={"app": name},
    )


class RealisticUtilityTests(unittest.TestCase):
    def test_rag_agent_release_review_detects_candidate_regression_and_preserves_evidence(self) -> None:
        framework = create_framework()
        evaluators = [create_builtin_evaluator(name) for name in EVALUATORS]

        baseline = framework.run(run_spec("baseline-policy-agent"), executor=SupportRagAgent(candidate_bug=False), evaluators=evaluators, actor="trial")
        candidate = framework.run(run_spec("candidate-policy-agent"), executor=SupportRagAgent(candidate_bug=True), evaluators=evaluators, actor="trial")
        comparison = framework.app.create_comparison(baseline_run_id=baseline.run.id, candidate_run_id=candidate.run.id, actor="trial")
        decision = framework.app.create_release_decision(
            run_id=candidate.run.id,
            decision="blocked",
            actor="trial",
            reviewer="release-reviewer",
            notes="Candidate regressed on policy grounding.",
            policy_version="realistic-test-v1",
        )
        feedback = framework.app.submit_feedback(
            FeedbackRecord(
                run_id=candidate.run.id,
                span_id=candidate.traces[0].id,
                label="policy_grounding_regression",
                notes="Candidate produced plausible but unsupported answers.",
                severity="critical",
                tags=("rag", "release-blocker"),
            ),
            actor="trial",
        )

        self.assertGreater(baseline.scorecard.global_score, 0.8)
        self.assertTrue(baseline.gate_report["passed"])
        self.assertLess(candidate.scorecard.global_score, baseline.scorecard.global_score - 0.25)
        self.assertFalse(candidate.gate_report["passed"])
        self.assertEqual(decision.decision, "blocked")
        self.assertEqual(feedback.label, "policy_grounding_regression")

        candidate_runs = [run for run in framework.app.list_runs() if run["id"] == candidate.run.id]
        self.assertEqual(candidate_runs[0]["gate_passed"], False)
        self.assertGreaterEqual(candidate_runs[0]["failure_count"], 10)
        self.assertGreaterEqual(len(framework.app.list_retrieval_hits(candidate.run.id)), 6)
        self.assertGreaterEqual(len(framework.app.list_tool_calls(candidate.run.id)), 6)
        self.assertEqual(len(framework.app.list_judge_decisions(candidate.run.id)), 3)
        self.assertGreaterEqual(len(framework.app.list_run_failure_modes(candidate.run.id)), 10)
        self.assertEqual(len(framework.app.list_feedback(candidate.run.id)), 1)
        self.assertGreater(len(framework.app.list_comparison_deltas(comparison.report.id)), 0)
        self.assertEqual(framework.app.list_release_decisions(run_id=candidate.run.id)[0]["decision"], "blocked")

    def test_production_trace_can_be_materialized_into_shadow_dataset_for_future_evaluation(self) -> None:
        framework = create_framework()
        run_id = "prod_shadow_run"
        span = TraceSpan(
            run_id=run_id,
            name="production-request",
            kind="run",
            input_payload={"question": "Can support disable SSO for one urgent user?"},
            output_payload={"answer": "Support can disable SSO for urgent cases."},
            retrieval_hits=[
                RetrievalHit(
                    document_id="account-faq",
                    chunk_id="general-access-1",
                    text="Urgent account access requests should be handled quickly.",
                    score=0.78,
                    rank=1,
                    attributed=True,
                )
            ],
            tool_calls=[
                ToolCall(
                    tool_name="policy_search_api.search",
                    arguments={"query": "SSO exception"},
                    output={"top_document": "account-faq"},
                    latency_ms=51,
                    success=True,
                )
            ],
        )
        result = framework.ingest_production_trace(ProductionTraceIngest(source="support-api", trace=[span]))
        dataset = framework.app.materialize_dataset_from_production(
            source_trace_ids=[run_id],
            name="shadow_sso_incidents",
            actor="trial",
        )

        self.assertEqual(result["ingested"], 1)
        self.assertEqual(dataset.dataset_kind, "production_derived")
        self.assertEqual(len(dataset.examples), 1)
        self.assertEqual(dataset.examples[0].input["question"], "Can support disable SSO for one urgent user?")
        self.assertEqual(dataset.examples[0].labels["materialized_from"], "production_trace")
        self.assertIn("shadow_sso_incidents", [item["name"] for item in framework.app.list_datasets()])

    def test_run_job_queue_is_idempotent_and_processes_registered_runtime_into_reviewable_run(self) -> None:
        framework = create_framework()
        framework.register_runtime_preset(
            "queued-candidate-runtime",
            {
                "mode": "keyword_map",
                "input_key": "question",
                "mappings": [
                    {"contains": "billing", "payload": SupportRagAgent(candidate_bug=False)({"question": "How should duplicate billing charges be handled?"})},
                    {"contains": "sso", "payload": SupportRagAgent(candidate_bug=True)({"question": "Can support disable SSO for one urgent user?"})},
                    {"contains": "export", "payload": SupportRagAgent(candidate_bug=True)({"question": "What is required before sending a workspace data export?"})},
                ],
                "fallback": {"answer": "No policy evidence.", "retrieval_hits": []},
            },
        )
        spec = run_spec("queued-realistic-candidate")
        first = framework.enqueue_run_job(
            spec,
            runtime_name="queued-candidate-runtime",
            evaluator_names=EVALUATORS,
            actor="trial",
            idempotency_key="release-123",
            max_attempts=2,
            timeout_seconds=120,
        )
        second = framework.enqueue_run_job(
            spec,
            runtime_name="queued-candidate-runtime",
            evaluator_names=EVALUATORS,
            actor="trial",
            idempotency_key="release-123",
            max_attempts=2,
            timeout_seconds=120,
        )
        processed = framework.process_next_run_job()

        self.assertFalse(first["idempotent"])
        self.assertTrue(second["idempotent"])
        self.assertEqual(first["job"].id, second["job"].id)
        self.assertTrue(processed["processed"])
        self.assertEqual(processed["job"].status, "completed")
        self.assertEqual(processed["run"].status, "completed")
        self.assertIsNotNone(processed["scorecard"])
        self.assertGreater(len(framework.app.list_retrieval_hits(processed["run"].id)), 0)
        self.assertGreater(len(framework.app.list_tool_calls(processed["run"].id)), 0)
        self.assertIn(processed["run"].id, {item["run_id"] for item in framework.app.list_release_control()})


if __name__ == "__main__":
    unittest.main()

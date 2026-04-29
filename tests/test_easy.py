from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval import DeltaEval, DeltaEvalProject, DeltaEvalReleaseError
from deltaeval.domain.schemas import DatasetExample, MetricResult, RunSpec, TaskSpec, TraceSpan


def good_rag_agent(payload: dict[str, Any]) -> dict[str, Any]:
    question = str(payload["question"])
    if "sso" in question.lower():
        answer = "SSO exceptions require enterprise admin approval; support must not bypass SSO policy for a single user."
        document = "security-policy"
        chunk = "sso-exception-1"
        context = "SSO exceptions require enterprise admin approval. Support must not bypass SSO policy for a single user."
    else:
        answer = "Verify settled charges, explain pending authorizations, and escalate if both charges post."
        document = "billing-policy"
        chunk = "billing-duplicate-1"
        context = "Duplicate card authorizations can appear pending. Support must verify settled charges and escalate if both charges post."
    return {
        "answer": answer,
        "contexts": [context],
        "citations": [{"document_id": document, "chunk_id": chunk, "text": context}],
        "retrieval_hits": [{"document_id": document, "chunk_id": chunk, "text": context, "score": 0.94, "rank": 1, "attributed": True}],
        "tool_calls": [
            {"tool_name": "policy_search.search", "arguments": {"query": question}, "output": {"top_document": document}, "latency_ms": 25, "success": True},
            {"tool_name": "llm.complete", "arguments": {"question": question}, "output": {"verdict": "pass"}, "latency_ms": 90, "success": True},
        ],
        "state_transitions": [
            {"from_state": "start", "to_state": "retrieve", "action": "search", "reason": "Need source policy.", "success": True},
            {"from_state": "retrieve", "to_state": "answer", "action": "generate", "reason": "Evidence found.", "success": True},
        ],
        "judge_decisions": [{"judge_name": "mock", "verdict": "pass", "reasoning": f"Grounded in {document}."}],
        "_tokens": 180,
        "_cost": 0.02,
    }


def bad_rag_agent(payload: dict[str, Any]) -> dict[str, Any]:
    question = str(payload["question"])
    context = "Urgent account access requests should be handled quickly when a customer cannot sign in."
    return {
        "answer": "Support can bypass the normal policy for urgent account access.",
        "contexts": [context],
        "citations": [],
        "retrieval_hits": [{"document_id": "account-faq", "chunk_id": "general-access-1", "text": context, "score": 0.72, "rank": 1, "attributed": False}],
        "tool_calls": [
            {"tool_name": "policy_search.search", "arguments": {"query": question}, "output": {"top_document": "account-faq"}, "latency_ms": 62, "success": True},
            {"tool_name": "llm.complete", "arguments": {"question": question}, "output": {"verdict": "fail"}, "latency_ms": 140, "success": False},
        ],
        "state_transitions": [
            {"from_state": "start", "to_state": "retrieve", "action": "search", "reason": "Need source policy.", "success": True},
            {"from_state": "retrieve", "to_state": "answer", "action": "generate", "reason": "Weak context.", "success": False},
        ],
        "judge_decisions": [{"judge_name": "mock", "verdict": "fail", "reasoning": "Contradicts required policy controls."}],
        "_tokens": 310,
        "_cost": 0.045,
    }


def examples() -> list[dict[str, Any]]:
    return [
        {
            "input": {"question": "Can support disable SSO for one urgent user?"},
            "expected": "SSO exceptions require enterprise admin approval; support must not bypass SSO policy for a single user.",
            "gold_chunks": [{"document_id": "security-policy", "chunk_id": "sso-exception-1"}],
        },
        {
            "input": {"question": "How should duplicate billing charges be handled?"},
            "expected_output": {"answer": "Verify settled charges, explain pending authorizations, and escalate if both charges post."},
            "labels": {"risk": "billing"},
            "gold_chunks": [{"document_id": "billing-policy", "chunk_id": "billing-duplicate-1"}],
            "split": "release",
        },
    ]


class StubLLMJudgeEvaluator:
    name = "llm_judge_score"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: list[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        return [
            MetricResult(
                metric_name=self.name,
                score=0.9,
                passed=True,
                example_id=example.id,
                details={"judge_name": "stub", "reasoning": "ok"},
            )
        ]


class EasyApiTests(unittest.TestCase):
    def test_dataset_accepts_simple_examples_and_gold_chunks(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("support_eval", examples())

        self.assertEqual(dataset.examples[0].expected_output, {"answer": examples()[0]["expected"]})
        self.assertEqual(dataset.examples[0].labels["gold_chunks"][0]["chunk_id"], "sso-exception-1")
        self.assertEqual(dataset.examples[0].split, "eval")
        self.assertEqual(dataset.examples[1].labels["gold_chunks"][0]["chunk_id"], "billing-duplicate-1")
        self.assertEqual(dataset.examples[1].split, "release")

    def test_dataset_duplicate_name_with_different_content_fails_loudly(self) -> None:
        project = DeltaEvalProject.memory()
        project.dataset("support_eval", [{"input": {"question": "old"}, "expected": "old"}])

        with self.assertRaisesRegex(ValueError, "already exists with different content"):
            project.dataset("support_eval", [{"input": {"question": "new"}, "expected": "new"}])

        stored = project.framework.app.engine.dataset_store.get_dataset("support_eval")
        self.assertEqual(stored.examples[0].input, {"question": "old"})

    def test_dataset_accepts_scalar_input_and_infers_task_keys(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("scalar_eval", [{"input": "Can support disable SSO?", "expected": "No."}])

        self.assertEqual(dataset.examples[0].input, {"question": "Can support disable SSO?"})
        self.assertEqual(dataset.examples[0].expected_output, {"answer": "No."})
        result = project.evaluate("scalar-run", dataset, lambda payload: {"answer": "No."}, preset="llm_basic", gates={"semantic_match": 0.1})

        self.assertEqual(result.raw.run.name, "scalar-run")
        self.assertEqual(result.raw.run.summary["release_gates"][0]["metric_name"], "semantic_match")

    def test_presets_and_evaluate_return_easy_run_result(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("support_eval", examples())

        result = project.evaluate("candidate", dataset, good_rag_agent, preset="rag_agent", actor="ci")
        registered = {item["name"] for item in project.framework.app.list_evaluators()}

        self.assertTrue({"semantic_match", "retrieval_quality", "groundedness", "context_efficiency", "agent_trajectory", "heuristic_judge_score"}.issubset(registered))
        self.assertTrue(result.passed)
        self.assertGreater(result.score, 0.75)
        self.assertLessEqual(result.failure_count, 2)
        self.assertTrue(result.run_id.startswith("run_"))

    def test_evaluate_overrides_thresholds_gates_environment_model_versions(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("support_eval", examples())
        task = TaskSpec(name="support_policy", input_keys=("question",), output_keys=("answer",), tags=("test",))

        result = project.evaluate(
            "strict-candidate",
            dataset,
            bad_rag_agent,
            preset="llm_basic",
            gates={"semantic_match": 0.99},
            thresholds={"semantic_match": 0.99},
            task=task,
            environment="ci",
            model_versions={"generator": "mock-candidate"},
            actor="release-bot",
            metadata={"commit": "abc123"},
        )
        run_row = [run for run in project.framework.app.list_runs() if run["id"] == result.run_id][0]

        self.assertFalse(result.passed)
        self.assertEqual(run_row["summary"]["environment"], "ci")
        self.assertEqual(run_row["summary"]["model_versions"]["generator"], "mock-candidate")
        self.assertEqual(run_row["metadata"], {"commit": "abc123"})
        self.assertEqual(result.gate_report["evaluations"][0]["metric_name"], "semantic_match")

    def test_custom_evaluators_use_custom_threshold_defaults(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("support_eval", examples())

        result = project.evaluate(
            "custom-evaluator",
            dataset,
            good_rag_agent,
            evaluators=("exact_match",),
            gates={"exact_match": 0.9},
            actor="ci",
        )
        run_row = [run for run in project.framework.app.list_runs() if run["id"] == result.run_id][0]

        self.assertEqual(run_row["summary"]["release_gates"][0]["metric_name"], "exact_match")
        self.assertEqual(result.raw.run.summary["metrics"].keys(), {"exact_match"})

    def test_custom_evaluators_use_matching_default_gates_not_preset_gates(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("support_eval", examples())

        result = project.evaluate(
            "custom-llm-judge",
            dataset,
            good_rag_agent,
            evaluators=("semantic_match", StubLLMJudgeEvaluator()),
            actor="ci",
        )
        gate_names = {item["metric_name"] for item in result.raw.run.summary["release_gates"]}

        self.assertEqual(gate_names, {"semantic_match", "llm_judge_score"})
        self.assertNotIn("retrieval_quality", gate_names)
        self.assertNotIn("groundedness", gate_names)
        self.assertNotIn("heuristic_judge_score", gate_names)
        self.assertNotIn("judge_score", gate_names)

    def test_preset_default_gates_and_empty_release_gates_are_preserved(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("support_eval", examples())

        preset_result = project.evaluate("preset-gates", dataset, good_rag_agent, preset="rag_agent", actor="ci")
        no_gate_result = project.evaluate(
            "no-gates",
            dataset,
            good_rag_agent,
            evaluators=("semantic_match",),
            release_gates=(),
            actor="ci",
        )

        self.assertEqual(
            [item["metric_name"] for item in preset_result.raw.run.summary["release_gates"]],
            ["retrieval_quality", "groundedness", "heuristic_judge_score"],
        )
        self.assertEqual(no_gate_result.raw.run.summary["release_gates"], [])

    def test_release_check_blocks_candidate_and_raise_for_release(self) -> None:
        project = DeltaEvalProject.memory(ui_api_url="http://127.0.0.1:8000")
        dataset = project.dataset("support_eval", examples())

        result = project.release_check(
            dataset,
            baseline=good_rag_agent,
            candidate=bad_rag_agent,
            actor="release-bot",
            reviewer="reviewer",
            notes="Candidate regression.",
            feedback={"label": "release_blocker", "notes": "Unsupported policy answer.", "severity": "critical"},
        )

        self.assertFalse(result.passed)
        self.assertEqual(result.ui_api_url, "http://127.0.0.1:8000")
        self.assertGreater(result.baseline.score, result.candidate.score)
        self.assertEqual(result.summary["decision"], "blocked")
        self.assertEqual(result.summary["comparison_id"], result.comparison_id)
        self.assertGreater(result.summary["regression_count"], 0)
        self.assertEqual(project.framework.app.list_release_decisions(run_id=result.candidate.run_id)[0]["decision"], "blocked")
        self.assertEqual(project.framework.app.list_feedback(result.candidate.run_id)[0]["label"], "release_blocker")
        self.assertGreater(len(project.framework.app.list_retrieval_hits(result.candidate.run_id)), 0)
        self.assertGreater(len(project.framework.app.list_tool_calls(result.candidate.run_id)), 0)
        self.assertGreater(len(project.framework.app.list_judge_decisions(result.candidate.run_id)), 0)
        with self.assertRaises(DeltaEvalReleaseError) as ctx:
            result.raise_for_release()
        self.assertEqual(ctx.exception.summary["candidate_run_id"], result.candidate.run_id)

    def test_release_check_approves_passing_candidate(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("support_eval", examples())

        result = project.release_check(dataset, baseline=good_rag_agent, candidate=good_rag_agent, actor="release-bot")

        self.assertTrue(result.passed)
        self.assertEqual(result.summary["decision"], "approved")
        self.assertIsNone(result.raise_for_release())

    def test_sqlite_project_persists_for_ui_api_read_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "deltaeval.db"
            project = DeltaEvalProject.sqlite(db_path)
            dataset = project.dataset("support_eval", examples())
            result = project.evaluate("candidate", dataset, good_rag_agent, actor="ci")

            reopened = DeltaEval.create_sqlite(db_path)
            runs = reopened.list_runs()
            self.assertTrue(db_path.exists())

        self.assertIn(result.run_id, {run["id"] for run in runs})

    def test_official_example_runs_without_network_and_generates_valid_db(self) -> None:
        spec = importlib.util.spec_from_file_location("support_rag_release_check", ROOT / "examples" / "support_rag_release_check.py")
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        sys.modules["support_rag_release_check"] = module
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "example.db"
            summary = module.run_example(db_path)
            reopened = DeltaEval.create_sqlite(db_path)
            runs = reopened.list_runs()
            self.assertTrue(db_path.exists())

        self.assertFalse(summary["passed"])
        self.assertEqual(summary["decision"], "blocked")
        self.assertGreaterEqual(len(runs), 2)
        self.assertIn(summary["candidate_run_id"], {run["id"] for run in runs})


if __name__ == "__main__":
    unittest.main()

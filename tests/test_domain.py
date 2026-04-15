from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval.domain.schemas import (
    AgentStateTransition,
    DatasetExample,
    DatasetSpec,
    EvalSpec,
    FailureMode,
    ReleaseDecisionRecord,
    ReleaseGate,
    RunSpec,
    TaskSpec,
    TraceSpan,
)
from deltaeval.domain.rehydrate import (
    dataset_spec_from_dict,
    failure_mode_from_dict,
    release_decision_record_from_dict,
    trace_span_from_dict,
)


class DomainSchemaTests(unittest.TestCase):
    def test_entities_are_serializable_and_versioned(self) -> None:
        dataset = DatasetSpec(
            name="demo",
            input_schema={"question": "string"},
            output_schema={"answer": "string"},
            examples=[
                DatasetExample(
                    input={"question": "What is DeltaEval?"},
                    expected_output={"answer": "A framework."},
                )
            ],
        )
        payload = dataset.to_dict()
        self.assertEqual(payload["schema_version"], "1.0")
        self.assertEqual(payload["name"], "demo")
        self.assertEqual(payload["examples"][0]["expected_output"]["answer"], "A framework.")
        roundtrip = dataset_spec_from_dict(payload)
        self.assertEqual(roundtrip.name, "demo")

    def test_run_spec_keeps_release_gates(self) -> None:
        run_spec = RunSpec(
            name="baseline",
            task=TaskSpec(name="qa", input_keys=("question",), output_keys=("answer",)),
            dataset_name="demo",
            eval_spec=EvalSpec(
                evaluators=("exact_match",),
                release_gates=(ReleaseGate(metric_name="exact_match", minimum=0.5),),
            ),
        )
        self.assertEqual(run_spec.eval_spec.release_gates[0].metric_name, "exact_match")

    def test_dataset_version_semantics_are_preserved(self) -> None:
        dataset = DatasetSpec(name="gold", dataset_kind="gold", version_label="2026.04", parent_dataset_id="dataset_parent")
        self.assertEqual(dataset.dataset_kind, "gold")
        self.assertEqual(dataset.version_label, "2026.04")
        self.assertEqual(dataset.parent_dataset_id, "dataset_parent")

    def test_failure_mode_and_release_decision_roundtrip(self) -> None:
        failure = FailureMode(
            name="groundedness_failures",
            description="Weak grounding.",
            severity="high",
            example_ids=("example_1",),
            span_ids=("span_1",),
            evidence=[{"quote": "context"}],
            probable_cause="Answer was unsupported.",
            recommended_action="Inspect citation coverage.",
            metric_source="groundedness",
            metric_name="groundedness",
            category="grounding",
        )
        failure_roundtrip = failure_mode_from_dict(failure.to_dict())
        self.assertEqual(failure_roundtrip.span_ids, ("span_1",))
        self.assertEqual(failure_roundtrip.evidence[0]["quote"], "context")
        legacy_failure = failure_mode_from_dict({"name": "legacy", "description": "old"})
        self.assertEqual(legacy_failure.span_ids, ())
        self.assertEqual(legacy_failure.recommended_action, "")

        decision = ReleaseDecisionRecord(
            run_id="run_1",
            scorecard_id="scorecard_1",
            decision="override",
            reviewer="alice",
            override_reason="Accepted known issue.",
            gate_passed=False,
            gate_report={"passed": False},
        )
        decision_roundtrip = release_decision_record_from_dict(decision.to_dict())
        self.assertEqual(decision_roundtrip.decision, "override")
        self.assertEqual(decision_roundtrip.reviewer, "alice")

    def test_trace_span_keeps_agent_state_transitions(self) -> None:
        span = TraceSpan(
            run_id="run_agent",
            name="agent-root",
            kind="run",
            state_transitions=[
                AgentStateTransition(
                    from_state="start",
                    to_state="search",
                    action="tool:search",
                    reason="Need external evidence.",
                    success=True,
                )
            ],
        )
        roundtrip = trace_span_from_dict(span.to_dict())
        self.assertEqual(roundtrip.state_transitions[0].from_state, "start")
        self.assertEqual(roundtrip.state_transitions[0].to_state, "search")
        self.assertEqual(roundtrip.state_transitions[0].action, "tool:search")
        self.assertTrue(roundtrip.state_transitions[0].success)

        legacy = trace_span_from_dict({"run_id": "run_legacy", "name": "legacy", "kind": "run"})
        self.assertEqual(legacy.state_transitions, [])


if __name__ == "__main__":
    unittest.main()

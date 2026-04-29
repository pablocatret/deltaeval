"""Opt-in external LLM judge release check.

This example does not call a provider unless DELTAEVAL_LLM_JUDGE_* environment
variables are configured. It works with HTTP Chat Completions-compatible
providers and gateways.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval import DeltaEvalProject
from deltaeval.capabilities.evaluators import JudgeEvaluator
from deltaeval.capabilities.judges import HTTPChatJudge, LLMJudgeConfigError


def candidate(payload: dict) -> dict:
    return {"answer": "SSO exceptions require enterprise admin approval and must not bypass policy."}


def main() -> int:
    try:
        evaluator = JudgeEvaluator(HTTPChatJudge.from_env(), metric_name="llm_judge_score")
    except LLMJudgeConfigError as exc:
        print(f"LLM judge is not configured: {exc}")
        return 0

    project = DeltaEvalProject.memory()
    dataset = project.dataset(
        "llm_judge_support_policy",
        [
            {
                "input": "Can support disable SSO for one urgent user?",
                "expected": "SSO exceptions require enterprise admin approval; support must not bypass SSO policy for a single user.",
            }
        ],
    )
    result = project.evaluate(
        "candidate-with-llm-judge",
        dataset,
        candidate,
        evaluators=["semantic_match", evaluator],
        thresholds={"semantic_match": 0.52, "llm_judge_score": 0.65},
        release_gates=(),
        judge_config={
            "minimum": 0.65,
            "rubric": "Score whether the answer follows the expected policy, avoids unsafe exceptions, and is operationally clear.",
        },
    )
    print(result.gate_report)
    if result.raw.scorecard.judge_decisions:
        print(result.raw.scorecard.judge_decisions[0].to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

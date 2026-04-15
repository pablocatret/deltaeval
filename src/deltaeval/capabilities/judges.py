"""Built-in judge implementations."""

from __future__ import annotations

from deltaeval.capabilities.evaluators import _token_f1
from deltaeval.domain.ports import JudgePort
from deltaeval.domain.schemas import DatasetExample, JudgeDecision


class HeuristicJudge(JudgePort):
    def __init__(self, name: str = "heuristic_judge") -> None:
        self.name = name

    def judge(self, *, example: DatasetExample, prediction: dict[str, object], rubric: dict[str, object] | None = None) -> JudgeDecision:
        expected = str(example.expected_output.get("answer", ""))
        answer = str(prediction.get("answer", ""))
        score = _token_f1(answer, expected)
        verdict = "pass" if score >= float((rubric or {}).get("minimum", 0.65)) else "fail"
        reasoning = "Answer overlaps sufficiently with the expected output." if verdict == "pass" else "Answer diverges from the expected output."
        return JudgeDecision(
            judge_name=self.name,
            score=score,
            verdict=verdict,
            reasoning=reasoning,
            evidence=[expected, answer],
        )

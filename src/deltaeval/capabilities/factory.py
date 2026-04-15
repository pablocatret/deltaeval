"""Factories for built-in capabilities resolved by name."""

from __future__ import annotations

from deltaeval.capabilities.evaluators import (
    AgentTrajectoryEvaluator,
    AggregateConfidenceEvaluator,
    CalibrationEvaluator,
    ExactMatchEvaluator,
    JudgeEvaluator,
    PairwiseComparisonEvaluator,
    RetrievalQualityEvaluator,
    RubricEvaluator,
    SemanticMatchEvaluator,
    StructuredValidationEvaluator,
    GroundednessEvaluator,
    ContextEfficiencyEvaluator,
)
from deltaeval.capabilities.judges import HeuristicJudge
from deltaeval.domain.ports import EvaluatorPort


def create_builtin_evaluator(name: str) -> EvaluatorPort:
    factories = {
        "exact_match": ExactMatchEvaluator,
        "semantic_match": SemanticMatchEvaluator,
        "structured_validation": StructuredValidationEvaluator,
        "rubric_score": RubricEvaluator,
        "pairwise_preference": PairwiseComparisonEvaluator,
        "calibration": CalibrationEvaluator,
        "retrieval_quality": RetrievalQualityEvaluator,
        "groundedness": GroundednessEvaluator,
        "context_efficiency": ContextEfficiencyEvaluator,
        "agent_trajectory": AgentTrajectoryEvaluator,
        "confidence_summary": AggregateConfidenceEvaluator,
        "judge_score": lambda: JudgeEvaluator(HeuristicJudge()),
    }
    try:
        factory = factories[name]
    except KeyError as exc:
        raise KeyError(f"Unknown built-in evaluator: {name}") from exc
    return factory()

"""Execution result models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from deltaeval.domain.schemas import ComparisonReport, MetricResult, RunRecord, Scorecard, TraceSpan


@dataclass(slots=True)
class ExampleExecution:
    example_id: str
    prediction: dict[str, Any]
    trace: list[TraceSpan] = field(default_factory=list)
    metrics: list[MetricResult] = field(default_factory=list)


@dataclass(slots=True)
class RunResult:
    run: RunRecord
    scorecard: Scorecard
    traces: list[TraceSpan]
    example_results: list[ExampleExecution]
    gate_report: dict[str, Any]


@dataclass(slots=True)
class ComparisonResult:
    report: ComparisonReport
    baseline: Scorecard
    candidate: Scorecard


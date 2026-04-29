"""Built-in evaluators for LLM, RAG, and agent systems."""

from __future__ import annotations

import math
from collections import Counter
from statistics import mean
from typing import Any, Sequence

from deltaeval.domain.ports import EvaluatorPort, JudgePort
from deltaeval.domain.schemas import DatasetExample, MetricResult, RunSpec, TraceSpan

_RAG_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "with",
}

_TOKEN_F1_LIMITATION = "Deterministic lexical token-overlap heuristic; no embeddings or external LLM calls."
_HEURISTIC_JUDGE_LIMITATION = "Deterministic heuristic judge using token overlap; no embeddings or external LLM calls."
_RETRIEVAL_LIMITATION = "Deterministic term-overlap and rank-based retrieval heuristic; calibrate with domain gold chunks."
_GROUNDEDNESS_LIMITATION = "Deterministic overlap with supplied context; does not perform semantic entailment."
_CONTEXT_EFFICIENCY_LIMITATION = "Deterministic token-ratio heuristic; does not measure factual correctness."
_TRAJECTORY_LIMITATION = "Deterministic trajectory heuristic over tool calls, states, cost, latency, and answer overlap."
_EXACT_MATCH_LIMITATION = "Deterministic normalized string comparison; does not account for paraphrases."
_STRUCTURED_VALIDATION_LIMITATION = "Deterministic key-presence check; does not validate semantic correctness."
_RUBRIC_LIMITATION = "Deterministic weighted heuristic; not an external rubric judge."
_PAIRWISE_LIMITATION = "Deterministic reference-overlap comparison; not a preference model."
_CALIBRATION_LIMITATION = "Deterministic confidence-error heuristic; requires meaningful confidence outputs."
_CONFIDENCE_LIMITATION = "Deterministic confidence aggregation; depends on caller-provided confidence values."


def _normalize(text: str) -> list[str]:
    return [token for token in "".join(char.lower() if char.isalnum() else " " for char in text).split() if token]


def _content_terms(text: str) -> set[str]:
    return {token for token in _normalize(text) if token not in _RAG_STOPWORDS and len(token) > 2}


def _token_f1(left: str, right: str) -> float:
    left_tokens = _normalize(left)
    right_tokens = _normalize(right)
    if not left_tokens or not right_tokens:
        return 0.0
    left_counts = Counter(left_tokens)
    right_counts = Counter(right_tokens)
    overlap = sum((left_counts & right_counts).values())
    if overlap == 0:
        return 0.0
    precision = overlap / len(left_tokens)
    recall = overlap / len(right_tokens)
    return 2 * precision * recall / (precision + recall)


def _answer_text(example: DatasetExample, prediction: dict[str, Any]) -> tuple[str, str]:
    expected = str(example.expected_output.get("answer", ""))
    actual = str(prediction.get("answer", ""))
    return expected, actual


def _flatten_text_values(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float, bool)):
        return [str(value)]
    if isinstance(value, dict):
        return [item for nested in value.values() for item in _flatten_text_values(nested)]
    if isinstance(value, (list, tuple, set)):
        return [item for nested in value for item in _flatten_text_values(nested)]
    return [str(value)]


def _expected_rag_terms(example: DatasetExample) -> set[str]:
    texts = _flatten_text_values(example.expected_output)
    for label_key in ("evidence_keywords", "expected_terms", "reference_contexts", "gold_contexts", "gold_chunks"):
        texts.extend(_flatten_text_values(example.labels.get(label_key)))
    return _content_terms(" ".join(texts))


def _reference_chunk_keys(example: DatasetExample) -> set[str]:
    keys = set()
    for label_key in ("gold_chunks", "reference_chunks", "reference_contexts", "gold_contexts"):
        raw_items = example.labels.get(label_key, ())
        if isinstance(raw_items, dict):
            raw_items = [raw_items]
        if not isinstance(raw_items, (list, tuple, set)):
            raw_items = [raw_items]
        for item in raw_items:
            if isinstance(item, dict):
                document_id = str(item.get("document_id") or item.get("id") or "")
                chunk_id = str(item.get("chunk_id") or item.get("id") or "")
                if document_id or chunk_id:
                    keys.add(f"{document_id}:{chunk_id}")
                    keys.add(document_id)
                    keys.add(chunk_id)
                if item.get("text"):
                    keys.add("text:" + " ".join(sorted(_content_terms(str(item["text"])))))
            elif item:
                keys.add(str(item))
    return {key for key in keys if key}


def _hit_identity(hit: dict[str, Any]) -> str:
    document_id = str(hit.get("document_id") or hit.get("id") or "")
    chunk_id = str(hit.get("chunk_id") or hit.get("id") or "")
    rank = hit.get("rank", "")
    if document_id or chunk_id:
        return f"{document_id}:{chunk_id or rank}"
    return f"rank:{rank}"


def _hit_payload(hit: Any, idx: int) -> dict[str, Any]:
    def _safe_float(value: Any, fallback: float = 0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return fallback

    def _safe_int(value: Any, fallback: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return fallback

    if hasattr(hit, "document_id"):
        return {
            "document_id": getattr(hit, "document_id", ""),
            "chunk_id": getattr(hit, "chunk_id", ""),
            "text": getattr(hit, "text", ""),
            "score": _safe_float(getattr(hit, "score", 0.0)),
            "rank": _safe_int(getattr(hit, "rank", idx), idx),
            "attributed": bool(getattr(hit, "attributed", False)),
        }
    if isinstance(hit, dict):
        return {
            "document_id": hit.get("document_id", hit.get("id", "")),
            "chunk_id": hit.get("chunk_id", hit.get("id", "")),
            "text": hit.get("text", hit.get("content", "")),
            "score": _safe_float(hit.get("score", 0.0)),
            "rank": _safe_int(hit.get("rank", idx), idx),
            "attributed": bool(hit.get("attributed", False)),
        }
    return {"document_id": "", "chunk_id": "", "text": str(hit), "score": 0.0, "rank": idx, "attributed": False}


def _retrieval_hit_payloads(trace: Sequence[TraceSpan], prediction: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    hits = []
    seen = set()
    for span in trace:
        for idx, hit in enumerate(span.retrieval_hits, start=1):
            payload = _hit_payload(hit, idx)
            key = (_hit_identity(payload), payload["rank"], payload["text"])
            if key not in seen:
                seen.add(key)
                hits.append(payload)
    if hits:
        return sorted(hits, key=lambda item: item["rank"]), "trace.retrieval_hits"

    raw_hits = prediction.get("retrieval_hits", prediction.get("evidence", []))
    hits = [_hit_payload(hit, idx) for idx, hit in enumerate(raw_hits, start=1)]
    if hits:
        return hits, "prediction.retrieval_hits"

    contexts = [{"text": context, "rank": idx, "chunk_id": f"context-{idx}"} for idx, context in enumerate(prediction.get("contexts", []), start=1)]
    return [_hit_payload(hit, idx) for idx, hit in enumerate(contexts, start=1)], "prediction.contexts"


def _citation_keys(prediction: dict[str, Any]) -> set[str]:
    keys = set()
    for item in prediction.get("citations", []):
        if isinstance(item, dict):
            document_id = str(item.get("document_id") or item.get("id") or "")
            chunk_id = str(item.get("chunk_id") or item.get("id") or "")
            if document_id or chunk_id:
                keys.add(f"{document_id}:{chunk_id}")
                keys.add(document_id)
                keys.add(chunk_id)
            if item.get("text"):
                keys.update(_content_terms(str(item["text"])))
        else:
            keys.add(str(item))
    return {key for key in keys if key}


def _attributed_hits(prediction: dict[str, Any], hits: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    citation_keys = _citation_keys(prediction)
    attributed = []
    for hit in hits:
        identity = _hit_identity(hit)
        document_id = str(hit.get("document_id") or "")
        chunk_id = str(hit.get("chunk_id") or "")
        if hit.get("attributed") or identity in citation_keys or document_id in citation_keys or chunk_id in citation_keys:
            attributed.append(hit)
    return attributed


def _score_terms_in_hits(terms: set[str], hits: Sequence[dict[str, Any]]) -> tuple[set[str], set[str]]:
    found = set()
    for hit in hits:
        found.update(terms & _content_terms(str(hit.get("text", ""))))
    return found, terms - found


def _is_reference_hit(hit: dict[str, Any], reference_keys: set[str]) -> bool:
    if not reference_keys:
        return False
    document_id = str(hit.get("document_id") or "")
    chunk_id = str(hit.get("chunk_id") or "")
    text_key = "text:" + " ".join(sorted(_content_terms(str(hit.get("text", "")))))
    return _hit_identity(hit) in reference_keys or document_id in reference_keys or chunk_id in reference_keys or text_key in reference_keys


def _ranking_quality(expected_terms: set[str], hits: Sequence[dict[str, Any]]) -> float:
    if not expected_terms:
        return 1.0
    term_scores = {}
    for hit in hits:
        hit_terms = expected_terms & _content_terms(str(hit.get("text", "")))
        rank = max(int(hit.get("rank", 1)), 1)
        weight = 1 / math.log2(rank + 1)
        for term in hit_terms:
            term_scores[term] = max(term_scores.get(term, 0.0), weight)
    return sum(term_scores.values()) / len(expected_terms)


def _ranking_diagnostics(hits: Sequence[dict[str, Any]], reference_keys: set[str]) -> tuple[float | None, float | None, list[str]]:
    if not reference_keys:
        return None, None, []
    relevance_by_rank = [1 if _is_reference_hit(hit, reference_keys) else 0 for hit in hits]
    reference_hit_ids = [_hit_identity(hit) for hit, relevant in zip(hits, relevance_by_rank, strict=True) if relevant]
    if not relevance_by_rank or not reference_hit_ids:
        return 0.0, 0.0, []
    dcg = sum(relevance / math.log2(rank + 1) for rank, relevance in enumerate(relevance_by_rank, start=1))
    ideal_relevant_count = min(len(reference_hit_ids), len(hits))
    ideal_dcg = sum(1 / math.log2(rank + 1) for rank in range(1, ideal_relevant_count + 1))
    ndcg = dcg / ideal_dcg if ideal_dcg else 0.0
    first_relevant_rank = next((rank for rank, relevance in enumerate(relevance_by_rank, start=1) if relevance), None)
    mrr = 1 / first_relevant_rank if first_relevant_rank else 0.0
    return ndcg, mrr, reference_hit_ids


def _answer_claims(answer: str) -> list[str]:
    normalized = answer.replace("\n", ". ")
    for separator in (";", "!", "?"):
        normalized = normalized.replace(separator, ".")
    return [claim.strip() for claim in normalized.split(".") if _content_terms(claim)]


def _safe_float(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _trace_duration_ms(span: TraceSpan) -> float:
    if span.ended_at is None:
        return 0.0
    return max((span.ended_at - span.started_at).total_seconds() * 1000, 0.0)


def _tool_call_payloads(trace: Sequence[TraceSpan], prediction: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    payloads = []
    for span in trace:
        for tool in span.tool_calls:
            payloads.append(
                {
                    "tool_name": tool.tool_name,
                    "arguments": tool.arguments,
                    "output": tool.output,
                    "latency_ms": tool.latency_ms,
                    "success": tool.success,
                    "span_id": span.id,
                    "span_status": span.status,
                    "source": "trace.tool_calls",
                }
            )
        if span.kind == "tool" and not span.tool_calls:
            payloads.append(
                {
                    "tool_name": span.name.replace("tool:", "", 1),
                    "arguments": span.input_payload,
                    "output": span.output_payload,
                    "latency_ms": _trace_duration_ms(span),
                    "success": span.status == "completed",
                    "span_id": span.id,
                    "span_status": span.status,
                    "source": "trace.tool_spans",
                }
            )
    if payloads:
        return payloads, "trace"
    prediction_tools = [
        {
            "tool_name": item.get("tool_name", f"tool_{idx}"),
            "arguments": item.get("arguments", {}),
            "output": item.get("output", {}),
            "latency_ms": _safe_float(item.get("latency_ms", 0.0)),
            "success": bool(item.get("success", True)),
            "span_id": None,
            "span_status": "completed" if item.get("success", True) else "failed",
            "source": "prediction.tool_calls",
        }
        for idx, item in enumerate(prediction.get("tool_calls", []), start=1)
        if isinstance(item, dict)
    ]
    return prediction_tools, "prediction"


def _tool_signature(tool: dict[str, Any]) -> str:
    return f"{tool.get('tool_name')}:{tool.get('arguments')}"


def _output_has_content(output: Any) -> bool:
    if output is None:
        return False
    if isinstance(output, str):
        return bool(output.strip())
    if isinstance(output, (list, tuple, set, dict)):
        return bool(output)
    return True


def _agent_state_sequence(trace: Sequence[TraceSpan], prediction: dict[str, Any]) -> list[str]:
    structured_states = []
    for span in trace:
        for transition in span.state_transitions:
            if not structured_states:
                structured_states.append(transition.from_state)
            structured_states.append(transition.to_state)
    if structured_states:
        return [state for state in structured_states if state]
    raw_states = prediction.get("state_transitions", [])
    states = []
    if raw_states and all(isinstance(item, dict) for item in raw_states):
        for item in raw_states:
            if not states:
                states.append(str(item.get("from_state", item.get("from", ""))))
            states.append(str(item.get("to_state", item.get("to", ""))))
    else:
        states = [str(item) for item in raw_states]
    if states:
        return [state for state in states if state]
    return [f"{span.kind}:{span.name}:{span.status}" for span in trace]


def _agent_state_transition_payloads(trace: Sequence[TraceSpan], prediction: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    transitions = []
    for span in trace:
        for transition in span.state_transitions:
            transitions.append(
                {
                    "from_state": transition.from_state,
                    "to_state": transition.to_state,
                    "action": transition.action,
                    "reason": transition.reason,
                    "success": transition.success,
                    "span_id": span.id,
                }
            )
    if transitions:
        return transitions, "trace.state_transitions"
    raw = prediction.get("state_transitions", [])
    if raw and all(isinstance(item, dict) for item in raw):
        return [
            {
                "from_state": item.get("from_state", item.get("from", "")),
                "to_state": item.get("to_state", item.get("to", "")),
                "action": item.get("action", ""),
                "reason": item.get("reason", ""),
                "success": item.get("success", True),
                "span_id": None,
            }
            for item in raw
        ], "prediction.state_transitions"
    return [], "none"


class ExactMatchEvaluator(EvaluatorPort):
    name = "exact_match"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        expected, actual = _answer_text(example, prediction)
        passed = expected.strip().lower() == actual.strip().lower()
        return [
            MetricResult(
                metric_name=self.name,
                score=1.0 if passed else 0.0,
                passed=passed,
                example_id=example.id,
                details={
                    "expected": expected,
                    "actual": actual,
                    "scoring_method": "case_insensitive_exact_match",
                    "limitations": _EXACT_MATCH_LIMITATION,
                },
                severity="high",
            )
        ]


class SemanticMatchEvaluator(EvaluatorPort):
    name = "semantic_match"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        expected, actual = _answer_text(example, prediction)
        score = _token_f1(actual, expected)
        threshold = run_spec.eval_spec.thresholds.get(self.name, 0.65)
        return [
            MetricResult(
                metric_name=self.name,
                score=score,
                passed=score >= threshold,
                example_id=example.id,
                details={
                    "threshold": threshold,
                    "scoring_method": "token_f1",
                    "limitations": _TOKEN_F1_LIMITATION,
                },
            )
        ]


class StructuredValidationEvaluator(EvaluatorPort):
    name = "structured_validation"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        required = set(run_spec.task.output_keys)
        present = required.intersection(prediction.keys())
        score = len(present) / len(required) if required else 1.0
        return [
            MetricResult(
                metric_name=self.name,
                score=score,
                passed=score == 1.0,
                example_id=example.id,
                details={
                    "required_keys": sorted(required),
                    "present_keys": sorted(present),
                    "scoring_method": "required_output_key_presence",
                    "limitations": _STRUCTURED_VALIDATION_LIMITATION,
                },
            )
        ]


class RubricEvaluator(EvaluatorPort):
    name = "rubric_score"

    def __init__(self, rubric_weights: dict[str, float] | None = None) -> None:
        self.rubric_weights = rubric_weights or {"accuracy": 0.5, "completeness": 0.3, "clarity": 0.2}

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        expected, actual = _answer_text(example, prediction)
        semantic = _token_f1(actual, expected)
        completeness = min(len(_normalize(actual)) / max(len(_normalize(expected)), 1), 1.0)
        clarity = 1.0 if actual and actual[0].isupper() and actual.endswith(".") else 0.6 if actual else 0.0
        components = {"accuracy": semantic, "completeness": completeness, "clarity": clarity}
        score = sum(components[name] * weight for name, weight in self.rubric_weights.items())
        return [
            MetricResult(
                metric_name=self.name,
                score=score,
                passed=score >= run_spec.eval_spec.thresholds.get(self.name, 0.7),
                example_id=example.id,
                details={
                    "components": components,
                    "scoring_method": "weighted_token_f1_length_clarity_heuristic",
                    "limitations": _RUBRIC_LIMITATION,
                },
            )
        ]


class PairwiseComparisonEvaluator(EvaluatorPort):
    name = "pairwise_preference"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        baseline = str(prediction.get("baseline_answer", ""))
        candidate = str(prediction.get("answer", ""))
        expected = str(example.expected_output.get("answer", ""))
        candidate_score = _token_f1(candidate, expected)
        baseline_score = _token_f1(baseline, expected)
        return [
            MetricResult(
                metric_name=self.name,
                score=1.0 if candidate_score >= baseline_score else 0.0,
                passed=candidate_score >= baseline_score,
                example_id=example.id,
                details={
                    "candidate_score": candidate_score,
                    "baseline_score": baseline_score,
                    "scoring_method": "token_f1_pairwise_reference_overlap",
                    "limitations": _PAIRWISE_LIMITATION,
                },
            )
        ]


class CalibrationEvaluator(EvaluatorPort):
    name = "calibration"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        confidence = float(prediction.get("confidence", 0.5))
        expected, actual = _answer_text(example, prediction)
        correctness = 1.0 if expected.strip().lower() == actual.strip().lower() else 0.0
        score = 1.0 - abs(confidence - correctness)
        return [
            MetricResult(
                metric_name=self.name,
                score=score,
                passed=score >= run_spec.eval_spec.thresholds.get(self.name, 0.5),
                example_id=example.id,
                details={
                    "confidence": confidence,
                    "correctness": correctness,
                    "scoring_method": "absolute_confidence_correctness_error",
                    "limitations": _CALIBRATION_LIMITATION,
                },
            )
        ]


class RetrievalQualityEvaluator(EvaluatorPort):
    name = "retrieval_quality"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        hits, context_source = _retrieval_hit_payloads(trace, prediction)
        expected_terms = _expected_rag_terms(example)
        reference_keys = _reference_chunk_keys(example)
        covered_terms, missing_terms = _score_terms_in_hits(expected_terms, hits)
        attributed_hits = _attributed_hits(prediction, hits)
        attributed_terms, missing_attributed_terms = _score_terms_in_hits(expected_terms, attributed_hits)
        relevant_hits = [hit for hit in hits if not expected_terms or expected_terms & _content_terms(str(hit.get("text", "")))]
        noisy_hits = [hit for hit in hits if expected_terms and hit not in relevant_hits]
        ndcg_score, mrr_score, reference_hit_ids = _ranking_diagnostics(hits, reference_keys)
        coverage_score = len(covered_terms) / len(expected_terms) if expected_terms else 1.0
        ranking_score = _ranking_quality(expected_terms, hits)
        citation_recall = len(attributed_terms) / len(expected_terms) if expected_terms else 1.0
        citation_precision = len([hit for hit in attributed_hits if hit in relevant_hits]) / len(attributed_hits) if attributed_hits else (1.0 if not hits or not expected_terms else 0.0)
        context_signal = len(relevant_hits) / len(hits) if hits and expected_terms else 1.0 if not expected_terms else 0.0
        aggregate_score = mean([coverage_score, ranking_score, context_signal, citation_recall])

        base_details = {
            "scoring_method": "term_overlap_retrieval",
            "ranking_method": "rank_discounted_term_overlap",
            "limitations": _RETRIEVAL_LIMITATION,
            "context_source": context_source,
            "hit_count": len(hits),
            "retrieval_hit_ids": [_hit_identity(hit) for hit in hits],
            "attributed_hit_ids": [_hit_identity(hit) for hit in attributed_hits],
            "relevant_hit_ids": [_hit_identity(hit) for hit in relevant_hits],
            "noisy_hit_ids": [_hit_identity(hit) for hit in noisy_hits],
            "covered_terms": sorted(covered_terms),
            "missing_terms": sorted(missing_terms),
            "reference_hit_ids": reference_hit_ids,
        }
        results = [
            MetricResult(
                metric_name="retrieval_coverage",
                score=coverage_score,
                passed=coverage_score >= run_spec.eval_spec.thresholds.get("retrieval_coverage", 0.6),
                example_id=example.id,
                details={**base_details, "expected_terms": sorted(expected_terms)},
                severity="high",
            ),
            MetricResult(
                metric_name="retrieval_ranking_quality",
                score=ranking_score,
                passed=ranking_score >= run_spec.eval_spec.thresholds.get("retrieval_ranking_quality", 0.5),
                example_id=example.id,
                details=base_details,
                severity="medium",
            ),
            MetricResult(
                metric_name="citation_precision",
                score=citation_precision,
                passed=citation_precision >= run_spec.eval_spec.thresholds.get("citation_precision", 0.6),
                example_id=example.id,
                details=base_details,
                severity="medium",
            ),
            MetricResult(
                metric_name="citation_recall",
                score=citation_recall,
                passed=citation_recall >= run_spec.eval_spec.thresholds.get("citation_recall", 0.5),
                example_id=example.id,
                details={**base_details, "missing_attributed_terms": sorted(missing_attributed_terms)},
                severity="high",
            ),
            MetricResult(
                metric_name="context_noise",
                score=context_signal,
                passed=context_signal >= run_spec.eval_spec.thresholds.get("context_noise", 0.5),
                example_id=example.id,
                details=base_details,
                severity="medium",
            ),
            MetricResult(
                metric_name=self.name,
                score=aggregate_score,
                passed=aggregate_score >= run_spec.eval_spec.thresholds.get(self.name, 0.45),
                example_id=example.id,
                details={
                    **base_details,
                    "component_scores": {
                        "coverage": coverage_score,
                        "ranking": ranking_score,
                        "citation_recall": citation_recall,
                        "context_signal": context_signal,
                    },
                },
                severity="high",
            ),
        ]
        if ndcg_score is not None and mrr_score is not None:
            results.extend(
                [
                    MetricResult(
                        metric_name="retrieval_ndcg",
                        score=ndcg_score,
                        passed=ndcg_score >= run_spec.eval_spec.thresholds.get("retrieval_ndcg", 0.6),
                        example_id=example.id,
                        details={**base_details, "scoring_method": "gold_chunk_rank_metric", "reference_keys": sorted(reference_keys)},
                        severity="high",
                    ),
                    MetricResult(
                        metric_name="retrieval_mrr",
                        score=mrr_score,
                        passed=mrr_score >= run_spec.eval_spec.thresholds.get("retrieval_mrr", 0.5),
                        example_id=example.id,
                        details={**base_details, "scoring_method": "gold_chunk_rank_metric", "reference_keys": sorted(reference_keys)},
                        severity="medium",
                    ),
                ]
            )
        return results


class GroundednessEvaluator(EvaluatorPort):
    name = "groundedness"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        answer = str(prediction.get("answer", ""))
        hits, context_source = _retrieval_hit_payloads(trace, prediction)
        contexts = " ".join(str(hit.get("text", "")) for hit in hits) or " ".join(str(context) for context in prediction.get("contexts", []))
        score = _token_f1(answer, contexts)
        answer_terms = _content_terms(answer)
        claims = _answer_claims(answer)
        chunk_scores = []
        for hit in hits:
            hit_terms = _content_terms(str(hit.get("text", "")))
            chunk_score = len(answer_terms & hit_terms) / len(answer_terms) if answer_terms else 1.0
            chunk_scores.append(
                {
                    "hit_id": _hit_identity(hit),
                    "rank": hit.get("rank"),
                    "score": chunk_score,
                    "attributed": bool(hit.get("attributed")),
                }
            )
        chunk_groundedness = max((item["score"] for item in chunk_scores), default=score)
        claim_scores = []
        for claim in claims:
            claim_terms = _content_terms(claim)
            best_hit = None
            best_score = 0.0
            for hit in hits:
                hit_terms = _content_terms(str(hit.get("text", "")))
                hit_score = len(claim_terms & hit_terms) / len(claim_terms) if claim_terms else 1.0
                if hit_score > best_score:
                    best_score = hit_score
                    best_hit = _hit_identity(hit)
            claim_scores.append({"claim": claim, "score": best_score, "best_hit_id": best_hit})
        claim_groundedness = mean([item["score"] for item in claim_scores]) if claim_scores else score
        details = {
            "scoring_method": "context_token_f1_and_claim_overlap",
            "limitations": _GROUNDEDNESS_LIMITATION,
            "context_source": context_source,
            "context_count": len(hits) or len(prediction.get("contexts", [])),
            "chunk_scores": chunk_scores,
            "claim_scores": claim_scores,
        }
        return [
            MetricResult(
                metric_name=self.name,
                score=score,
                passed=score >= run_spec.eval_spec.thresholds.get(self.name, 0.5),
                example_id=example.id,
                details=details,
                severity="high",
            ),
            MetricResult(
                metric_name="groundedness_by_chunk",
                score=chunk_groundedness,
                passed=chunk_groundedness >= run_spec.eval_spec.thresholds.get("groundedness_by_chunk", 0.5),
                example_id=example.id,
                details=details,
                severity="high",
            ),
            MetricResult(
                metric_name="claim_groundedness",
                score=claim_groundedness,
                passed=claim_groundedness >= run_spec.eval_spec.thresholds.get("claim_groundedness", 0.6),
                example_id=example.id,
                details=details,
                severity="high",
            ),
        ]


class ContextEfficiencyEvaluator(EvaluatorPort):
    name = "context_efficiency"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        hits, context_source = _retrieval_hit_payloads(trace, prediction)
        contexts = [str(item.get("text", "")) for item in hits] or [str(item) for item in prediction.get("contexts", [])]
        answer_tokens = len(_normalize(str(prediction.get("answer", ""))))
        context_tokens = sum(len(_normalize(item)) for item in contexts)
        if context_tokens == 0:
            score = 0.0
        else:
            ratio = answer_tokens / context_tokens
            score = min(ratio * 4, 1.0)
        return [
            MetricResult(
                metric_name=self.name,
                score=score,
                passed=score >= run_spec.eval_spec.thresholds.get(self.name, 0.25),
                example_id=example.id,
                details={
                    "scoring_method": "answer_context_token_ratio",
                    "limitations": _CONTEXT_EFFICIENCY_LIMITATION,
                    "context_source": context_source,
                    "hit_count": len(hits),
                    "context_tokens": context_tokens,
                    "answer_tokens": answer_tokens,
                },
            )
        ]


class AgentTrajectoryEvaluator(EvaluatorPort):
    name = "agent_trajectory"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        tool_calls, tool_source = _tool_call_payloads(trace, prediction)
        state_transitions, state_transition_source = _agent_state_transition_payloads(trace, prediction)
        states = _agent_state_sequence(trace, prediction)
        duplicate_states = max(len(states) - len(set(states)), 0)
        tool_signatures = [_tool_signature(tool) for tool in tool_calls]
        duplicate_tools = max(len(tool_signatures) - len(set(tool_signatures)), 0)
        loop_count = duplicate_states + duplicate_tools
        tool_failures = [tool for tool in tool_calls if not tool.get("success", True) or tool.get("span_status") not in {"completed", "ok", "success"}]
        failed_transitions = [transition for transition in state_transitions if not transition.get("success", True)]
        empty_successful_tools = [tool for tool in tool_calls if tool.get("success", True) and not _output_has_content(tool.get("output"))]
        failed_spans = [span for span in trace if span.status not in {"completed", "ok", "success"}]
        expected, actual = _answer_text(example, prediction)
        completion_score = _token_f1(actual, expected) if expected else (1.0 if actual.strip() else 0.0)
        no_answer_dead_end = 1 if not actual.strip() else 0
        dead_end_count = len(failed_spans) + len(failed_transitions) + no_answer_dead_end
        total_tool_latency_ms = sum(_safe_float(tool.get("latency_ms", 0.0)) for tool in tool_calls)
        total_span_latency_ms = sum(_trace_duration_ms(span) for span in trace)
        total_cost = sum(_safe_float(span.cost) for span in trace)
        total_tokens = sum(int(span.tokens or 0) for span in trace)
        tool_failure_score = 1.0 - (len(tool_failures) / len(tool_calls)) if tool_calls else 1.0
        loop_score = 1.0 - min(loop_count / max(len(states) + len(tool_calls), 1), 1.0)
        dead_end_score = 1.0 - min(dead_end_count / max(len(trace), 1), 1.0)
        unnecessary_tool_count = duplicate_tools + len(empty_successful_tools)
        tool_efficiency_score = 1.0 - min(unnecessary_tool_count / max(len(tool_calls), 1), 1.0) if tool_calls else 1.0
        cost_budget = _safe_float(run_spec.eval_spec.thresholds.get("agent_path_cost_budget", 0.0))
        latency_budget = _safe_float(run_spec.eval_spec.thresholds.get("agent_path_latency_ms_budget", 0.0))
        cost_score = 1.0 if cost_budget <= 0 else max(1.0 - (total_cost / cost_budget), 0.0)
        latency_score = 1.0 if latency_budget <= 0 else max(1.0 - ((total_tool_latency_ms or total_span_latency_ms) / latency_budget), 0.0)
        path_cost_score = min(cost_score, latency_score)
        score = mean([loop_score, dead_end_score, tool_failure_score, tool_efficiency_score, path_cost_score, completion_score])
        details = {
            "scoring_method": "trajectory_heuristic",
            "limitations": _TRAJECTORY_LIMITATION,
            "tool_source": tool_source,
            "state_transition_source": state_transition_source,
            "tool_call_count": len(tool_calls),
            "state_count": len(states),
            "state_transition_count": len(state_transitions),
            "loop_count": loop_count,
            "duplicate_state_count": duplicate_states,
            "duplicate_tool_count": duplicate_tools,
            "tool_failure_count": len(tool_failures),
            "failed_transition_count": len(failed_transitions),
            "dead_end_count": dead_end_count,
            "unnecessary_tool_count": unnecessary_tool_count,
            "empty_successful_tool_count": len(empty_successful_tools),
            "failed_span_ids": [span.id for span in failed_spans],
            "failed_tools": [{"tool_name": tool.get("tool_name"), "span_id": tool.get("span_id"), "status": tool.get("span_status")} for tool in tool_failures],
            "failed_transitions": failed_transitions,
            "duplicate_tool_signatures": sorted(signature for signature, count in Counter(tool_signatures).items() if count > 1),
            "total_tool_latency_ms": total_tool_latency_ms,
            "total_span_latency_ms": total_span_latency_ms,
            "total_cost": total_cost,
            "total_tokens": total_tokens,
            "component_scores": {
                "loop_score": loop_score,
                "dead_end_score": dead_end_score,
                "tool_failure_score": tool_failure_score,
                "tool_efficiency_score": tool_efficiency_score,
                "path_cost_score": path_cost_score,
                "task_completion": completion_score,
            },
        }
        return [
            MetricResult(
                metric_name="agent_loop_score",
                score=loop_score,
                passed=loop_score >= run_spec.eval_spec.thresholds.get("agent_loop_score", 0.8),
                example_id=example.id,
                details=details,
                severity="high",
            ),
            MetricResult(
                metric_name="agent_dead_end_score",
                score=dead_end_score,
                passed=dead_end_score >= run_spec.eval_spec.thresholds.get("agent_dead_end_score", 0.8),
                example_id=example.id,
                details=details,
                severity="high",
            ),
            MetricResult(
                metric_name="agent_tool_failure_score",
                score=tool_failure_score,
                passed=tool_failure_score >= run_spec.eval_spec.thresholds.get("agent_tool_failure_score", 0.8),
                example_id=example.id,
                details=details,
                severity="high",
            ),
            MetricResult(
                metric_name="agent_tool_efficiency",
                score=tool_efficiency_score,
                passed=tool_efficiency_score >= run_spec.eval_spec.thresholds.get("agent_tool_efficiency", 0.7),
                example_id=example.id,
                details=details,
                severity="medium",
            ),
            MetricResult(
                metric_name="agent_path_cost_efficiency",
                score=path_cost_score,
                passed=path_cost_score >= run_spec.eval_spec.thresholds.get("agent_path_cost_efficiency", 0.5),
                example_id=example.id,
                details=details,
                severity="medium",
            ),
            MetricResult(
                metric_name="agent_task_completion",
                score=completion_score,
                passed=completion_score >= run_spec.eval_spec.thresholds.get("agent_task_completion", 0.65),
                example_id=example.id,
                details=details,
                severity="high",
            ),
            MetricResult(
                metric_name=self.name,
                score=score,
                passed=score >= run_spec.eval_spec.thresholds.get(self.name, 0.6),
                example_id=example.id,
                details=details,
                severity="high",
            ),
        ]


class JudgeEvaluator(EvaluatorPort):
    name = "judge_score"

    def __init__(self, judge: JudgePort, *, metric_name: str = "judge_score") -> None:
        self.judge = judge
        self.name = metric_name

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        decision = self.judge.judge(example=example, prediction=prediction, rubric=run_spec.eval_spec.judge_config)
        scoring_method = str(decision.metadata.get("scoring_method", "heuristic_judge_token_f1"))
        limitations = str(decision.metadata.get("limitations", _HEURISTIC_JUDGE_LIMITATION))
        return [
            MetricResult(
                metric_name=self.name,
                score=decision.score,
                passed=decision.score >= run_spec.eval_spec.thresholds.get(self.name, 0.65),
                example_id=example.id,
                details={
                    "verdict": decision.verdict,
                    "reasoning": decision.reasoning,
                    "judge_name": decision.judge_name,
                    "scoring_method": scoring_method,
                    "limitations": limitations,
                    **{
                        key: value
                        for key, value in decision.metadata.items()
                        if key not in {"scoring_method", "limitations"}
                    },
                },
            )
        ]


class AggregateConfidenceEvaluator(EvaluatorPort):
    name = "confidence_summary"

    def evaluate(self, *, example: DatasetExample, prediction: dict[str, Any], trace: Sequence[TraceSpan], run_spec: RunSpec) -> list[MetricResult]:
        values = [float(item) for item in prediction.get("confidence_components", [prediction.get("confidence", 0.5)])]
        score = mean(values) if values else 0.0
        variance = mean([(item - score) ** 2 for item in values]) if values else 0.0
        stability = 1.0 / (1.0 + math.sqrt(variance))
        final_score = score * stability
        return [
            MetricResult(
                metric_name=self.name,
                score=final_score,
                passed=final_score >= run_spec.eval_spec.thresholds.get(self.name, 0.5),
                example_id=example.id,
                details={
                    "mean_confidence": score,
                    "stability": stability,
                    "scoring_method": "mean_confidence_variance_penalty",
                    "limitations": _CONFIDENCE_LIMITATION,
                },
            )
        ]

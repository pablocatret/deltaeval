# Easy API

`deltaeval.easy` is the shortest path for Python applications and CI jobs that need a release check over a small evaluation dataset.

Use it when you want to:

- Register examples from plain Python dictionaries.
- Run baseline and candidate callables.
- Apply release gates.
- Persist scorecards, traces, comparison deltas, feedback, and a release decision.
- Fail CI with `raise_for_release()` when the candidate does not pass.

Use the advanced SDK through `project.framework` when you need custom stores, queued jobs, runtime presets, production-trace ingestion, or direct service-layer APIs.

## Minimal Release Check

```python
from deltaeval import DeltaEvalProject


project = DeltaEvalProject.sqlite(".testdata/release_check.db")

dataset = project.dataset(
    "support_policy_eval",
    [
        {
            "input": "Can support disable SSO for one urgent user?",
            "expected": "SSO exceptions require enterprise admin approval.",
            "gold_chunks": [{"document_id": "security-policy", "chunk_id": "sso-exception-1"}],
        }
    ],
)


def baseline(payload: dict) -> dict:
    return {
        "answer": "SSO exceptions require enterprise admin approval.",
        "judge_decisions": [{"judge_name": "policy-check", "verdict": "pass"}],
    }


def candidate(payload: dict) -> dict:
    return {
        "answer": "SSO exceptions require enterprise admin approval; do not bypass SSO policy.",
        "judge_decisions": [{"judge_name": "policy-check", "verdict": "pass"}],
    }


result = project.release_check(
    dataset,
    baseline=baseline,
    candidate=candidate,
    preset="llm_basic",
    gates={"semantic_match": 0.52, "heuristic_judge_score": 0.65},
    actor="ci",
)

print(result.summary)
result.raise_for_release()
```

If the candidate fails a gate, `raise_for_release()` raises `DeltaEvalReleaseError`. The exception carries the same `summary` dictionary returned in the result. To see a blocked release with saved evidence, run the full example below.

## RAG And Agent Outputs

For RAG or agent checks, return evidence in the prediction dictionary. DeltaEval stores these fields as queryable traces:

```python
def app(payload: dict) -> dict:
    return {
        "answer": "Workspace exports require admin role, audit logging, and requester authorization.",
        "contexts": ["Workspace data exports require admin role, audit logging, and confirmation that the requester is authorized."],
        "citations": [{"document_id": "privacy-policy", "chunk_id": "data-export-1"}],
        "retrieval_hits": [
            {
                "document_id": "privacy-policy",
                "chunk_id": "data-export-1",
                "text": "Workspace data exports require admin role, audit logging, and confirmation that the requester is authorized.",
                "score": 0.94,
                "rank": 1,
                "attributed": True,
            }
        ],
        "tool_calls": [
            {
                "tool_name": "policy_search.search",
                "arguments": {"query": payload["question"]},
                "output": {"top_document": "privacy-policy"},
                "latency_ms": 42,
                "success": True,
            }
        ],
        "state_transitions": [
            {"from_state": "start", "to_state": "retrieve", "action": "search", "success": True},
            {"from_state": "retrieve", "to_state": "answer", "action": "generate", "success": True},
        ],
        "judge_decisions": [{"judge_name": "policy-check", "verdict": "pass", "reasoning": "Answer follows policy."}],
        "_tokens": 220,
        "_cost": 0.026,
    }
```

The default preset is `rag_agent`, which combines answer, retrieval, grounding, context-efficiency, trajectory, and judge metrics.

## Built-in Evaluator Methodology

Built-in evaluators are deterministic local heuristics for regression checks and evidence review. They do not call external LLM judges, embedding models, or provider APIs by default. Use them to catch repeatable regressions, inspect evidence, and gate releases after calibrating thresholds on your own examples.

| Metric | Method | Practical Limit |
| --- | --- | --- |
| `semantic_match` | Token F1 between expected and actual answer text. | Lexical overlap only; it can miss negation and paraphrase meaning. |
| `heuristic_judge_score` | `HeuristicJudge` score based on token F1 against the expected answer. | Not an external LLM judge; no API key or provider configuration is used. |
| `judge_score` | Compatibility alias for `heuristic_judge_score`. | Prefer `heuristic_judge_score` in new code. |
| `llm_judge_score` | Optional HTTP Chat Completions-compatible external judge returning strict JSON. | Opt-in only; non-deterministic, provider-dependent, and may incur cost. |
| `retrieval_quality` | Term overlap across expected outputs, labels, retrieved chunks, citations, and rank-discounted coverage. | Best with domain `gold_chunks`; it is not semantic retrieval relevance. |
| `retrieval_ndcg`, `retrieval_mrr` | Rank metrics over `gold_chunks` or reference chunk IDs when provided. | Only emitted when gold/reference chunks are available. |
| `groundedness` | Token overlap between answer text and supplied contexts, plus chunk and claim overlap diagnostics. | Evidence of lexical support, not formal entailment. |
| `context_efficiency` | Answer-token to context-token ratio. | Measures compactness, not factual correctness. |
| `agent_trajectory` | Heuristic over tool calls, state transitions, loops, dead ends, failures, cost/latency, and task completion overlap. | Requires meaningful tool/state evidence from the application. |

Each built-in `MetricResult.details` includes `scoring_method` and `limitations` so stored scorecards remain self-describing when reviewed later in the API or UI.

## Presets

| Preset | Evaluators |
| --- | --- |
| `llm_basic` | `semantic_match`, `heuristic_judge_score` |
| `rag` | `semantic_match`, `retrieval_quality`, `groundedness`, `context_efficiency`, `heuristic_judge_score` |
| `agent` | `agent_trajectory`, `heuristic_judge_score` |
| `rag_agent` | `semantic_match`, `retrieval_quality`, `groundedness`, `context_efficiency`, `agent_trajectory`, `heuristic_judge_score` |

Default `rag_agent` gates are:

- `retrieval_quality >= 0.58`
- `groundedness >= 0.50`
- `heuristic_judge_score >= 0.65`

Pass `gates={...}` or `release_gates=(...)` to replace them.

## Optional External LLM Judge

`llm_judge_score` is available for calibrated review workflows when the API process has server-side provider settings. It is never part of the default presets and never calls a provider unless selected explicitly.

```bash
DELTAEVAL_LLM_JUDGE_ENABLED=true
DELTAEVAL_LLM_JUDGE_BASE_URL=https://your-compatible-gateway.example.com/v1
DELTAEVAL_LLM_JUDGE_API_KEY=replace-me
DELTAEVAL_LLM_JUDGE_MODEL=judge-model
```

Use it by selecting the evaluator explicitly:

```python
result = project.evaluate(
    "candidate",
    dataset,
    app=candidate_app,
    evaluators=["semantic_match", "llm_judge_score"],
    thresholds={"semantic_match": 0.52, "llm_judge_score": 0.65},
    release_gates=(),
    judge_config={"rubric": "Score correctness, grounding, and policy safety."},
)
```

For local development against an Ollama, vLLM, LM Studio, or similar local gateway, set `DELTAEVAL_LLM_JUDGE_ALLOW_PRIVATE_NETWORK=true`. Keep it `false` for exposed deployments so private-network and metadata targets remain blocked.

## Dataset Rules

`project.dataset()` accepts `DatasetExample` objects or dictionaries with:

- `input`: a mapping, or a string that is normalized to `{"question": value}`.
- `expected` or `expected_output`: a mapping, or a scalar normalized to `{"answer": value}`.
- `labels`: optional metadata.
- `gold_chunks`: optional top-level shortcut copied to `labels.gold_chunks`.
- `split`: optional, defaults to `eval`.

If a dataset with the same name already exists and the content differs, the easy API raises `ValueError`. This prevents running a release check against stale examples. Use a new dataset name, such as `support_policy_eval_v2`, when the examples change.

## Inspecting Evidence

`DeltaEvalProject.sqlite(path)` writes a database that can be opened by the API and UI.

```bash
DELTAEVAL_DB_PATH=.testdata/release_check.db \
DELTAEVAL_AUTH_ENABLED=false \
uvicorn deltaeval.api.asgi:app --host 127.0.0.1 --port 8000
```

Then point the UI Settings page at `http://127.0.0.1:8000`.

For a complete mocked RAG/agent release check, run:

```bash
.venv/bin/python examples/support_rag_release_check.py
```

The example writes `.testdata/examples/support_rag_release_check.db` and prints the run IDs, comparison ID, release decision ID, gate report, score delta, and failure categories.

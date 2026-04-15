<h1 align="center">DeltaEval</h1>

<p align="center">
  <strong>Self-hosted evaluation and observability for LLM, RAG, and agent systems.</strong>
</p>

<p align="center">
  <a href="https://github.com/PabloCatret/deltaeval/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/PabloCatret/deltaeval/ci.yml?branch=main&label=ci&style=flat-square&labelColor=111827"></a>
  <img alt="Status" src="https://img.shields.io/badge/status-technical%20beta-2f6f4e?style=flat-square&labelColor=111827">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12%20%7C%203.13-3776ab?style=flat-square&logo=python&logoColor=white&labelColor=111827">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-MIT-0f766e?style=flat-square&labelColor=111827"></a>
  <img alt="Backend" src="https://img.shields.io/badge/backend-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white&labelColor=111827">
  <img alt="Frontend" src="https://img.shields.io/badge/frontend-React%20%2B%20TypeScript-2563eb?style=flat-square&logo=react&logoColor=white&labelColor=111827">
  <img alt="Deployment" src="https://img.shields.io/badge/deployment-self--hosted-374151?style=flat-square&labelColor=111827">
</p>

<p align="center">
  <img src="docs/assets/deltaeval-hero.png" alt="Run evidence, comparison deltas, and release control" width="960">
</p>

DeltaEval supports reproducible runs, trace evidence, comparisons, failure analysis, and release decisions in local or self-hosted environments. It is a **technical beta**: identity-provider integration and distributed execution remain future work.

Keywords: LLM evaluation, RAG evaluation, agent evaluation, AI observability, self-hosted evals, trace evidence, release gates, FastAPI, React, SQLite.

## What It Does

- Defines stable domain contracts for specs, datasets, runs, traces, metrics, scorecards, comparisons, feedback, release gates, jobs, failures, and release decisions.
- Runs evaluations through a clean ports/adapters architecture with in-memory and SQLite adapters.
- Stores queryable evidence for spans, retrieval hits, tool calls, usage/cost, judge decisions, metrics, failures, comparisons, and release-control workflows.
- Provides `deltaeval.easy` for Python and CI release checks with plain dictionaries, callables, gates, summaries, and `raise_for_release()`.
- Evaluates RAG systems with retrieval evidence as first-class data: coverage, ranking quality, citation precision/recall, chunk/claim groundedness, context noise, and context efficiency.
- Evaluates agent systems as trajectories: tool calls, state transitions, loops, dead ends, failures, unnecessary tools, latency/cost by path, and task completion.
- Built-in evaluators are deterministic local heuristics by default; they do not call external LLM judges or embedding APIs unless you plug in custom evaluators.
- Observability SDK for application traces, spans, retrieval hits, tool calls, usage, cost, deterministic sampling, HTTP ingest, and ASGI middleware.
- FastAPI backend with `/v1` analytical read contracts, optional API-key/RBAC auth, health/readiness, JSON metrics, and an operable run-job queue.
- React UI for Settings, Runs, Run Detail, Evidence, Comparisons, Failures, Datasets, Run Jobs, and Release Control.

## Current Status

DeltaEval is published as a technical beta for local and self-hosted evaluation walkthroughs.

Verified locally in the current baseline:

- Backend unit/integration tests: `93 tests OK`
- Frontend unit tests: `14 tests OK`
- Frontend production build: passing
- Product E2E smoke: passing with Playwright
- Backend release baseline: passing with `make release-check`

Known boundaries:

- SQLite is the default self-hosted persistence path for small deployments.
- Built-in `semantic_match` and `judge_score` use token-overlap heuristics; calibrate gates on representative examples before relying on them for release decisions.
- API-key/RBAC auth exists, but OIDC/SCIM/external policy engines are future work.
- The local queue is operational, but Redis/Celery-style distributed execution is future work.
- The UI is a beta analytical console for evidence, comparisons, failures, datasets, jobs, and release decisions.

## Quickstart

Run a Python release check without the API server:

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
    return {"answer": "SSO exceptions require enterprise admin approval."}


def candidate(payload: dict) -> dict:
    return {"answer": "SSO exceptions require enterprise admin approval; do not bypass SSO policy."}


result = project.release_check(dataset, baseline=baseline, candidate=candidate, preset="llm_basic")
print(result.summary)
result.raise_for_release()
```

Run the mocked RAG/agent tutorial:

```bash
.venv/bin/python examples/support_rag_release_check.py
```

Create the Python environment and run backend checks:

```bash
make install-test
make release-check
```

Start the local API with demo seeding enabled:

```bash
make demo-api
```

In another terminal, start the UI:

```bash
cd web
npm install
npm run dev
```

Open the Settings page in the browser, then:

1. Click `Use Local Demo Defaults`.
2. Click `Save and Check`.
3. Click `Seed Demo From UI`.
4. Open Runs, inspect the candidate run, review evidence, compare deltas, check release control, and view the run job queue.

If port `8000` is already occupied:

```bash
make demo-api PORT=8001
```

Then set the UI API URL to `http://127.0.0.1:8001`.

## Verified Product Demo

Run the complete beta acceptance check:

```bash
make product-check
```

This runs:

- Backend release baseline.
- Frontend unit tests.
- Frontend production build.
- Playwright product smoke that starts a demo API, opens Settings, seeds demo data from the UI, and navigates runs, evidence, comparisons, release control, and jobs.

The Playwright check requires Linux, WSL2, or CI. WSL1 is not supported by the current Node frontend toolchain.

## Python API

For quick release checks, use `deltaeval.easy`:

- `DeltaEvalProject.memory()` for tests.
- `DeltaEvalProject.sqlite(path)` for evidence you want to inspect later.
- `project.dataset(...)` for plain dictionaries or `DatasetExample` objects.
- `project.evaluate(...)` for one callable.
- `project.release_check(...)` for baseline/candidate comparison and a release decision.

The advanced SDK remains available through `DeltaEval` and through `project.framework` for custom stores, runtime presets, queued jobs, production-trace ingestion, and direct service-layer workflows.

## Observability SDK Example

```python
from deltaeval import DeltaEvalObserver

observer = DeltaEvalObserver.for_http(
    "http://localhost:8000",
    api_key="admin-key",
    source="checkout-api",
    environment="prod",
)

trace = observer.start_trace(
    trace_id="request-123",
    session_id="session-42",
    request_id="req-42",
    model="gpt-eval",
    provider="openai",
    pipeline_version="2026.04",
)

with trace.span("agent-root", kind="run", input_payload={"question": "status?"}) as span:
    span.add_tool_call("search", arguments={"q": "status"}, output={"status": "healthy"}, latency_ms=12)
    span.add_retrieval_hit(
        document_id="doc-1",
        chunk_id="chunk-1",
        text="Service is healthy.",
        score=0.91,
        rank=1,
        attributed=True,
    )
    span.add_state_transition("start", "search", action="tool:search", reason="Need evidence.")
    span.set_usage(tokens=120, cost=0.02)
    span.set_output({"answer": "healthy"})

trace.ingest()
```

## Self-Hosted API

The ASGI entrypoint reads environment-backed settings:

```bash
DELTAEVAL_DB_PATH=.testdata/deltaeval_api.db \
DELTAEVAL_AUTH_ENABLED=true \
DELTAEVAL_API_KEYS_JSON='{"admin-key":{"actor":"admin","roles":["admin"]}}' \
DELTAEVAL_DEMO_MUTATIONS=false \
uvicorn deltaeval.api.asgi:app --host 0.0.0.0 --port 8000
```

Containerized local deployment:

```bash
docker compose up --build
curl http://localhost:8000/health
curl http://localhost:8000/ready
curl -i http://localhost:8000/v1/runs
curl -H "Authorization: Bearer local-viewer" http://localhost:8000/v1/runs
```

The keys in `.env.example` are demo credentials only. Replace them before exposing the API.

## Repository Layout

- `src/deltaeval/domain`: stable schemas and ports.
- `src/deltaeval/runtime`: orchestration and execution engine.
- `src/deltaeval/capabilities`: built-in evaluators and judges.
- `src/deltaeval/adapters`: in-memory and SQLite adapters.
- `src/deltaeval/services`: service-layer workflows and analytical queries.
- `src/deltaeval/api`: FastAPI app factory, ASGI entrypoint, settings, and auth boundary.
- `src/deltaeval/observability.py`: application-side trace instrumentation SDK.
- `examples/`: tracked examples that run without network access or API keys.
- `web/`: React analytical UI.
- `docs/`: focused development, security, API, user, readiness, and release-publication docs.
- `scripts/`: smoke tests, demo seed, product E2E runner, and release hygiene checks.

## Documentation

- `docs/development_setup.md`: local setup, demo workflow, and Git guidance.
- `docs/easy_api.md`: Python easy API tutorial for CI and release checks.
- `docs/user_guide.md`: step-by-step user workflow from setup to release review.
- `docs/control_room_api.md`: API surfaces used by the UI.
- `docs/observability_sdk.md`: SDK instrumentation guide.
- `docs/enterprise_security.md`: current auth model and remaining enterprise work.
- `docs/production_readiness.md`: roadmap, supported deployment posture, and verification baseline.
- `docs/release_publication.md`: maintainer checklist for GitHub, PyPI beta, and future Zenodo release work.
- `DISCLAIMER.md`: legal and operational disclaimer.

## Citation

Citation metadata is provided in `CITATION.cff`. A DOI should only be added after the public GitHub repository is connected to Zenodo and a release has been archived.

## Contributing

Read `CONTRIBUTING.md` before opening issues or pull requests. DeltaEval prioritizes reproducibility, evidence visibility, migration discipline, and analytical usefulness over convenience abstractions.

Security guidance is in `SECURITY.md`. The code of conduct is in `CODE_OF_CONDUCT.md`.

## License

DeltaEval is released under the MIT License. See `LICENSE`.

DeltaEval is provided as software tooling, not as legal, compliance, security, medical, or financial advice. Deployment operators are responsible for their own production controls, data-handling policies, and regulatory obligations. See `DISCLAIMER.md`.

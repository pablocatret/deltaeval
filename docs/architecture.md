# Architecture

DeltaEval is organized around stable domain contracts, a service layer, and replaceable adapters. The goal is to keep evaluation evidence auditable while allowing contributors to add storage backends, evaluators, runtimes, and UI workflows without bypassing the core model.

## System Map

- `src/deltaeval/domain`: versioned schemas, ports, and serialization boundaries.
- `src/deltaeval/runtime`: execution engine, result assembly, and runtime backends.
- `src/deltaeval/capabilities`: built-in evaluators, judges, RAG metrics, agent diagnostics, and evaluator factory registration.
- `src/deltaeval/adapters`: in-memory and SQLite implementations for stores, audit, auth, registry, and queues.
- `src/deltaeval/services`: application workflows over the domain model, including comparisons, analytical read models, release decisions, feedback, production trace ingestion, and run jobs.
- `src/deltaeval/api`: FastAPI app factory, ASGI settings, request models, auth, CORS, health/readiness, metrics, and UI-facing routes.
- `src/deltaeval/easy.py`: high-level Python facade for CI release checks and small integrations.
- `src/deltaeval/observability.py`: application-side trace instrumentation and HTTP/local ingestion helpers.
- `web/`: React control room for setup, evidence inspection, comparisons, failures, datasets, jobs, and release review.

## Request And Execution Flow

1. A caller creates a dataset and run specification through `DeltaEvalProject`, the advanced `DeltaEval` SDK, or the HTTP API.
2. The service layer validates the request against domain schemas and registered capabilities.
3. The runtime executes a callable or named runtime preset against dataset examples.
4. Evaluators produce metric results, trace evidence, scorecards, failure modes, and release-gate state.
5. Stores persist the canonical records and queryable analytical read models.
6. The API and UI read those records without reconstructing evidence from opaque artifacts.

For queued execution, `enqueue_run_job` creates a durable job with idempotency metadata. A worker claims the next queued job, heartbeats the lease, runs the registered runtime, stores the result, and marks the job completed or retryable. The packaged CLI entrypoint is:

```bash
deltaeval-worker --once
deltaeval-worker --loop --sleep-seconds 2
```

The module entrypoint remains available:

```bash
python -m deltaeval.worker --once
```

## Extension Points

- Add a built-in evaluator in `src/deltaeval/capabilities`, register it in the evaluator factory, and cover threshold behavior in `tests/test_runtime.py` or `tests/test_easy.py`.
- Add external model-backed judges by implementing `JudgePort`; keep provider credentials in server-side configuration and expose only non-sensitive status through the API/UI.
- Add a persistence adapter by implementing the relevant ports in `src/deltaeval/domain/ports.py`, then add migration/rehydration tests equivalent to the SQLite tests.
- Add API behavior in the service layer first, then expose it through `src/deltaeval/api/app.py` and typed models in `src/deltaeval/api/models.py`.
- Add UI workflows only after the `/v1` read/write contract exists and has backend tests.
- Add observability fields by updating the domain schema, local SDK ingestion, API models, SQLite persistence, and UI evidence views together.

## Design Rules

- Keep retrieval hits, tool calls, state transitions, judge decisions, usage, cost, and feedback as structured evidence.
- Preserve backward-compatible rehydration when stored records gain fields.
- Prefer explicit release gates and failure modes over hidden aggregate scores.
- Keep demo and bootstrap mutations behind configuration flags.
- Treat deterministic heuristic evaluators as transparent baselines; do not imply they are calibrated LLM judges or embedding models.
- Treat external LLM judges as opt-in, non-deterministic, provider-dependent capabilities; store summary evidence and operational metadata, not raw prompts or provider responses by default.

## Verification Expectations

Backend changes should run:

```bash
python -m unittest discover
python scripts/check_release_baseline.py
```

Frontend changes should also run:

```bash
cd web
npm test
npm run build
```

Product workflow changes should run the Playwright smoke through `make product-check` or `python scripts/run_product_e2e.py` on a supported Node/browser environment.

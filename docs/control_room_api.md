# Evaluation Console API Notes

The UI consumes the backend as an analytical evaluation API. These routes define the frontend contract.

## Authentication

Authentication is disabled by default for local UI/SDK workflows.

Production-style callers can pass `ApiAuthConfig` to `create_app`. When auth is enabled, requests must include `Authorization: Bearer <api_key>` or `X-DeltaEval-API-Key`.

The audit actor comes from the API key principal. `X-DeltaEval-Actor` is only honored when API auth is disabled. Scoped keys may also send `X-DeltaEval-Tenant` and `X-DeltaEval-Project`; requests outside the credential scope are rejected before endpoint execution.

The web console reads `VITE_API_BASE_URL` and optionally `VITE_DELTAEVAL_API_KEY`; when the key is present, it sends `Authorization: Bearer <key>` with every request. Operators can override both values in the UI Settings page, which stores them in browser `localStorage` for self-hosted deployments.

## Read surfaces

- `GET /health`
- `GET /ready`
- `GET /metrics`
- `GET /llm-judge/status`
- `GET /demo/status`
- `GET /v1/runs`
- `GET /v1/runs/{run_id}`
- `GET /v1/runs/{run_id}/scorecard`
- `GET /v1/runs/{run_id}/traces`
- `GET /v1/runs/{run_id}/spans`
- `GET /v1/runs/{run_id}/retrieval-hits`
- `GET /v1/runs/{run_id}/tool-calls`
- `GET /v1/runs/{run_id}/usage`
- `GET /v1/runs/{run_id}/judge-decisions`
- `GET /v1/runs/{run_id}/artifacts`
- `GET /v1/runs/{run_id}/metric-results`
- `GET /v1/runs/{run_id}/failures`
- `GET /v1/runs/{run_id}/rag-gold-candidates`
- `GET /v1/datasets`
- `GET /v1/datasets/{name}`
- `GET /v1/comparisons`
- `GET /v1/comparisons/{comparison_id}`
- `GET /v1/comparisons/{comparison_id}/deltas`
- `GET /v1/failures`
- `GET /v1/release-control`
- `GET /v1/release-decisions`
- `GET /v1/release-decisions/{decision_id}`
- `GET /v1/run-jobs`
- `GET /v1/feedback?run_id=...`
- `GET /run-jobs`
- `GET /run-jobs/{job_id}`
- `GET /runs`
- `GET /runs/{run_id}`
- `GET /runs/{run_id}/scorecard`
- `GET /runs/{run_id}/traces`
- `GET /comparisons`
- `GET /comparisons/{comparison_id}`
- `GET /datasets`
- `GET /datasets/{name}`
- `GET /failures`
- `GET /release-gates/{run_id}`
- `GET /release-control`
- `GET /feedback?run_id=...`

## Write surfaces

- `POST /runtime-presets`
- `POST /evaluators`
- `POST /datasets`
- `POST /runs`
- `POST /run-jobs`
- `POST /run-jobs/process-next`
- `POST /run-jobs/recover-stale`
- `POST /run-jobs/{job_id}/cancel`
- `POST /run-jobs/{job_id}/retry`
- `POST /v1/traces/ingest`
- `POST /datasets/materialize`
- `POST /replays`
- `POST /comparisons`
- `POST /feedback`
- `POST /v1/release-decisions`
- `POST /v1/datasets/rag-gold`

## Contract Notes

### Primary `/v1` Reads

- `/v1/*` list endpoints return `{items, page}`.
- Run detail resources expose scorecards, traces, spans, retrieval hits, tool calls, usage, judge decisions, artifacts, metric results, failures, and RAG gold candidates.
- Comparison resources expose summary records and metric deltas.
- Release resources expose gate state, reviewer decisions, override state, and audit attribution.

### UI Routes

- `GET /runs` and `GET /datasets` return compact ledger summaries.
- `GET /runs/{run_id}` and related subresources drive run detail and trace exploration.
- `GET /release-control` feeds the Release Review board; `GET /release-gates/{run_id}` feeds run-level drill-down.
- `GET /comparisons/{comparison_id}` supports comparison deep links.
- `GET /demo/status` exposes Settings readiness: auth mode, CORS origins, bootstrap mode, and demo seed availability.

### Write And Operations

- `/runs` executes synchronously; `/run-jobs` enqueues durable local work.
- `/run-jobs/process-next`, `/run-jobs/recover-stale`, `/run-jobs/{job_id}/cancel`, and `/run-jobs/{job_id}/retry` operate the SQLite queue.
- Cancelling a running job records `cancel_requested_at`; the executor observes that state on its normal path.
- `POST /demo/seed` is available only when `DELTAEVAL_DEMO_MUTATIONS=true`.
- `make seed-demo` creates product walkthrough datasets, runs, trace evidence, feedback, comparison, run job, and release decision.
- `make demo-check` validates seeded data against the API routes used by the UI.
- Write endpoints accept `X-DeltaEval-Actor` for audit attribution only when API auth is disabled. With API auth enabled, actor attribution comes from the API key principal.
- `GET /metrics` returns JSON diagnostics for API operations, job state, stale running jobs, lease expiry risk, and analytics read-model row counts.

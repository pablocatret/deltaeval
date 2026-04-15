# Evaluation Console API Notes

The UI consumes the backend as an analytical evaluation API. These routes are the current frontend contract.

## Authentication

Authentication is disabled by default for local UI/SDK compatibility. Production-style callers can pass `ApiAuthConfig` to `create_app`; when enabled, requests must include `Authorization: Bearer <api_key>` or `X-DeltaEval-API-Key`. The audit actor is resolved from the API key principal, and `X-DeltaEval-Actor` is only honored when API auth is disabled. Scoped keys may also send `X-DeltaEval-Tenant` and `X-DeltaEval-Project`; requests outside the credential scope are rejected before endpoint execution.

The web console reads `VITE_API_BASE_URL` and optionally `VITE_DELTAEVAL_API_KEY`; when the key is present, it sends `Authorization: Bearer <key>` with every request. Operators can override both values in the UI Settings page, which stores them in browser `localStorage` for self-hosted deployments.

## Read surfaces

- `GET /health`
- `GET /ready`
- `GET /metrics`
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
- `POST /production-traces`
- `POST /datasets/materialize`
- `POST /replays`
- `POST /comparisons`
- `POST /feedback`
- `POST /v1/release-decisions`
- `POST /v1/datasets/rag-gold`

## UI expectations

- `/v1/*` list endpoints return `{items, page}` and are the production-oriented contract for new clients.
- `/v1` detail endpoints expose run, trace, span, retrieval, tool, usage, judge, scorecard, artifact, metric, dataset, comparison, and release-control query shapes without changing legacy UI responses.
- `/v1/runs/{run_id}/metric-results`, `/v1/runs/{run_id}/failures`, trace evidence subresources, judge decisions, and comparison deltas prefer queryable analytics/read-model rows and fall back to durable artifacts or trace payloads for legacy runs.
- `/v1/runs/{run_id}/rag-gold-candidates` exposes retrieved chunks that can be promoted into `labels.gold_chunks`; `POST /v1/datasets/rag-gold` materializes the curated gold dataset.
- Release decisions are the initial governance object for release control; `override` requires `release.override` in addition to `run.manage`.
- Legacy list endpoints remain unchanged for the current UI and return arrays directly.
- `GET /runs` returns compact ledger rows, not full run detail payloads.
- `GET /datasets` returns compact dataset summaries, with detail delegated to `GET /datasets/{name}`.
- Release-control views use `GET /release-control` for the aggregate board and `GET /release-gates/{run_id}` for run-level drill-down.
- Trace explorer uses the nested tree returned by `GET /runs/{run_id}/traces`.
- Comparison detail can be deep-linked through `GET /comparisons/{comparison_id}`.
- Operable execution can enqueue work through `/run-jobs`; `/runs` remains the synchronous compatibility path.
- The current UI has a dedicated `/run-jobs` route for enqueue, process-next, recover-stale, cancel, and retry against the local/SQLite queue contract.
- The current UI has a dedicated `/settings` route for local API URL/API key configuration and health/readiness checks.
- `GET /demo/status` exposes local walkthrough readiness for Settings: auth mode, CORS origins, bootstrap mode, and whether UI-triggered demo seeding is enabled.
- `make seed-demo` creates product walkthrough datasets, runs, trace evidence, feedback, comparison, run job, and release decision.
- `POST /demo/seed` can seed the same walkthrough from the UI, but only when the API is explicitly started with `DELTAEVAL_DEMO_MUTATIONS=true`; keep it disabled outside local demos.
- `make demo-check` validates that the seeded walkthrough is visible through `/v1` and operational endpoints used by the UI.
- Run jobs expose lease/heartbeat fields for worker diagnostics; cancelling a running job records `cancel_requested_at` but does not interrupt the executor yet.
- Stale running jobs can be recovered through `/run-jobs/recover-stale`; this is a local/SQLite worker recovery primitive, not a distributed queue substitute.
- Write endpoints accept `X-DeltaEval-Actor` for audit attribution only when API auth is disabled; absence defaults to `system`. With API auth enabled, actor attribution comes from the configured API key principal.
- `GET /metrics` is a minimal JSON diagnostics endpoint, not a stable Prometheus contract; it includes run-job status counts, stale running jobs, and leases close to expiry.

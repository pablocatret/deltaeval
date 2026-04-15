# Production Readiness And Roadmap

DeltaEval is a self-hosted technical beta with a verified local deployment path, reproducible demo data, analytical API contracts, and an evidence-focused UI. Supported posture and remaining work are listed below.

## Current Production Posture

- Backend domain contracts, runtime, SQLite persistence, API routes, and evaluation UI are implemented.
- Backend tests pass with `python3 -m unittest discover` in the current environment.
- SQLite now has an explicit migration ledger, analytical indexes, durable audit events, static role authorization, and a persistent run-job queue for local self-hosted deployments.
- Run jobs support idempotent enqueue, queued/running/completed/failed/cancelled status, retry budgets, manual retry, cancellation of queued work, running-job cancel requests, leases, heartbeats, timeout detection, stale recovery, and explicit worker processing.
- The API now exposes paginated `/v1/*` read endpoints and accepts `X-DeltaEval-Actor` for local audit attribution when API auth is disabled.
- The `/v1` API now includes detail/query surfaces for runs, scorecards, traces, spans, retrieval hits, tool calls, usage/cost, judge decisions, artifacts, metric results, datasets, comparison deltas, failures, release control, run jobs, and feedback.
- SQLite now maintains queryable analytics/read-model tables for metric results, failure modes, release decisions, trace spans, retrieval hits, tool calls, span usage, judge decisions, comparison reports, and comparison deltas while keeping scorecard/comparison artifacts as durable compatibility records.
- RAG evaluation now treats `retrieval_hits` from traces as first-class evidence for coverage, ranking quality, nDCG/MRR with gold chunks, citation precision/recall, chunk/claim-level groundedness, context noise, and context efficiency while keeping legacy scorecard metric names compatible.
- RAG curation now exposes candidate gold chunks from run traces and can materialize a derived `gold` dataset with `labels.gold_chunks` for later nDCG/MRR evaluation.
- Agent evaluation now uses trace/tool-call/state-transition evidence for loop detection, dead ends, tool failures, unnecessary tool use, path cost/latency, and task completion while keeping the legacy `agent_trajectory` aggregate compatible.
- The `deltaeval.easy` API supports synchronous callable-based release checks for Python and CI, including simple dataset registration, built-in evaluator presets, release gates, comparison creation, release decisions, feedback, summaries, and SQLite evidence persistence.
- Observability ingestion now has an application-side SDK for trace/session/request correlation, model/provider and pipeline version metadata, normalized tokens/cost, retrieval/tool/state-transition evidence, deterministic sampling, local/HTTP ingest with retry, batch/background flushing, and ASGI middleware.
- The UI consumes `/v1` for run history and covers run jobs, per-run failure actions, release-control decisions, and optional API-key propagation through `VITE_DELTAEVAL_API_KEY`.
- Local onboarding includes `make seed-demo` and a UI Settings page for API URL/API key configuration.
- The API can now run behind optional API-key authentication with actor resolution, static RBAC checks, durable hashed API keys, revocation/rotation, tenant/project scope enforcement, SQLite scope columns/indexes for runs/datasets/run-jobs, service-layer scoped reads for related analytical resources, and auth audit events while preserving unauthenticated local compatibility by default.
- The API now has an environment-backed ASGI entrypoint, optional CORS configuration, structured request logging, JSON operational metrics, Docker/Compose assets, and a smoke test.
- CI is defined for Python 3.12/3.13 backend tests, Python package validation, and frontend test/build/E2E.

## Roadmap

- Identity and access: OIDC/JWT integration, durable authorization policies, and broader tenant/project query pushdown.
- Execution: cooperative interruption for running jobs, worker isolation, stronger multi-worker tests, and optional external queue adapters.
- Persistence: backup/restore documentation, retention policies, analytical view benchmarks, and larger-dataset query profiling.
- API: richer filters, OpenAPI examples, stable error examples, and deprecation guidance for legacy read endpoints.
- Observability SDK: provider-specific integrations, provider catalog management, and documented production sampling policies.
- Evaluation: calibrated RAG judges, reference chunk review workflows, adversarial retrieval suites, richer agent transition policies, and historical release-gate analysis.
- Operations: secret-management guidance, backup automation, production metrics export, and deployment hardening beyond local Docker Compose.

## Beta Self-Hosted Checklist

- Run `make release-check` from a populated `.venv`; CI runs the same backend baseline with `RUN_PYTHON=python`.
- Run `make product-check` before calling a build beta-usable; it adds frontend unit tests, frontend build, and the Playwright UI walkthrough smoke on top of `make release-check`.
- Confirm `python scripts/check_repo_hygiene.py --include-untracked` before the first commit so generated artifacts are not staged accidentally.
- Use `docker compose up --build` for the local container smoke path; `.env.example` provides demo API keys only and must be replaced for any exposed deployment.
- Run `make seed-demo` before the first product walkthrough to populate RAG/agent runs, evidence, comparison, queued job, and release decision.
- Run `.venv/bin/python examples/support_rag_release_check.py` to verify the easy API path with mocked RAG/agent evidence and a persisted blocked release decision.
- Keep `DELTAEVAL_DEMO_MUTATIONS=false` outside local walkthroughs; UI-triggered demo seeding is a product onboarding aid, not a production mutation surface.
- Verify `GET /health`, `GET /ready`, unauthenticated `GET /v1/runs` returning `401`, and authenticated `GET /v1/runs` returning a paginated payload.
- Keep `DELTAEVAL_BOOTSTRAP_MUTATIONS=false` for operator mode unless intentionally registering bootstrap capabilities.

## Verification Baseline

- Backend: `python3 -m unittest discover`
- Frontend: `npm test` and `npm run build` from `web/`
- Product UI smoke: `python scripts/run_product_e2e.py` from the repo root, or `make product-check` for the full beta acceptance path.
- Health/readiness: `GET /health` verifies process liveness; `GET /ready` verifies service dependency access.
- Operational metrics: `GET /metrics` exposes JSON counts for API diagnostics, including job status counts, stale running jobs, leases close to expiry, and analytics read-model row counts.
- Operable execution: `POST /run-jobs` enqueues work, `POST /run-jobs/process-next` processes one queued job, and `POST /run-jobs/recover-stale` recovers expired running leases.
- Worker CLI: `python -m deltaeval.worker --once` processes one job; `python -m deltaeval.worker --loop --sleep-seconds 2` runs a small local worker loop.
- Paginated API: `GET /v1/runs`, `/v1/datasets`, `/v1/comparisons`, `/v1/failures`, `/v1/release-control`, `/v1/run-jobs`, `/v1/feedback`, and run subresources for spans, retrieval hits, tool calls, usage, judge decisions, artifacts, metric results, failures, and RAG gold candidates.
- Release governance API: `GET /v1/runs/{id}/failures`, `GET /v1/release-decisions`, `GET /v1/release-decisions/{id}`, and `POST /v1/release-decisions`.
- Detail API: `GET /v1/runs/{id}`, `/v1/runs/{id}/scorecard`, `/v1/runs/{id}/traces`, `/v1/datasets/{name}`, `/v1/comparisons/{id}`, and `/v1/comparisons/{id}/deltas`.
- Easy API tutorial: `.venv/bin/python examples/support_rag_release_check.py`
- ASGI entrypoint: `deltaeval.api.asgi:app`
- Smoke test: `python scripts/smoke_api.py`
- Release baseline: `python scripts/check_release_baseline.py`
- CI: `.github/workflows/ci.yml`

If these commands cannot run locally because of WSL/Node/Python mismatch, treat CI as the source of truth and fix the local environment separately rather than weakening the repository contract.

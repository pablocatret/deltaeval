# Production Readiness And Roadmap

DeltaEval is a self-hosted technical beta with a verified local deployment path, reproducible demo data, analytical API contracts, and an evidence-focused UI.

## Supported Posture

### Persistence

SQLite is the supported beta storage path. It includes migrations, analytical indexes, audit events, API-key records, tenant/project scope columns, scorecards, comparison artifacts, and queryable read models for evaluation evidence.

### Execution

Runs can execute synchronously through the SDK/API or asynchronously through the local run-job queue. Jobs support idempotent enqueue, status tracking, retries, cancellation requests, leases, heartbeats, timeout detection, stale recovery, and explicit worker processing.

### API And UI

The FastAPI service exposes health/readiness, JSON metrics, `/v1` analytical reads, and write routes for the main evaluation workflows. Local demo seeding is available behind configuration. The React UI covers setup, run history, run detail, evidence, comparisons, failures, datasets, jobs, and release review.

### Evaluation

The easy API supports callable-based release checks for Python and CI. Built-in evaluators cover answer overlap, retrieval quality, groundedness, context efficiency, agent trajectory diagnostics, and deterministic heuristic judging. Optional `llm_judge_score` calls a server-configured Chat Completions-compatible endpoint and keeps provider secrets out of the UI.

### Observability

The application SDK records traces, spans, retrieval hits, tool calls, state transitions, usage, cost, and sampling decisions. It supports local ingestion, HTTP ingestion with retry, batch/background flushing, and ASGI middleware traces.

### Security And Operations

The API supports environment-backed settings, optional CORS, structured request logging, static API keys, durable hashed API keys, RBAC checks, scoped reads and writes, and auth audit events. The repo includes Docker Compose, smoke tests, and CI for Python 3.12/3.13 plus frontend test/build/E2E.

## Roadmap

- Identity and access: OIDC/JWT integration, durable authorization policies, and broader scoped query pushdown.
- Execution: cooperative interruption for running jobs, worker isolation, multi-worker tests, and optional external queue adapters.
- Persistence: backup/restore documentation, retention policies, analytical benchmarks, and larger-dataset query profiling.
- API: richer filters, OpenAPI examples, and stable error examples.
- Observability SDK: provider-specific integrations, provider catalog management, and documented production sampling policies.
- Evaluation: calibrated RAG judges, reference-chunk review, adversarial retrieval suites, agent policy checks, and release-gate history.
- LLM judging: provider examples, calibration reports, drift monitoring, and external-judge cost dashboards.
- Operations: secret-management guidance, backup automation, metrics export, and deployment hardening beyond local Docker Compose.

## Beta Self-Hosted Checklist

- Run `make release-check` from a populated `.venv`; CI runs the same backend baseline with `RUN_PYTHON=python`.
- Run `make product-check` before calling a build beta-usable; it adds frontend unit tests, frontend build, and the Playwright UI walkthrough smoke on top of `make release-check`.
- Confirm `python scripts/check_repo_hygiene.py --include-untracked` before opening a pull request so generated artifacts are not staged accidentally.
- Use `docker compose up --build` for the local container smoke path; `.env.example` provides demo API keys only and must be replaced for any exposed deployment.
- Run `make seed-demo` before the first product walkthrough to populate RAG/agent runs, evidence, comparison, queued job, and release decision.
- Run `.venv/bin/python examples/support_rag_release_check.py` to verify the easy API path with mocked RAG/agent evidence and a persisted blocked release decision.
- Keep `DELTAEVAL_DEMO_MUTATIONS=false` outside local walkthroughs; UI-triggered demo seeding is a product onboarding aid, not a production mutation surface.
- Keep `DELTAEVAL_LLM_JUDGE_ENABLED=false` unless an operator has configured a trusted Chat Completions-compatible endpoint, reviewed data sharing, and calibrated gates on representative examples.
- Verify `GET /health`, `GET /ready`, unauthenticated `GET /v1/runs` returning `401`, and authenticated `GET /v1/runs` returning a paginated payload.
- Keep `DELTAEVAL_BOOTSTRAP_MUTATIONS=false` for operator mode unless intentionally registering bootstrap capabilities.
- Review `PRIVACY.md` before ingesting personal data, secrets, production traces, or regulated data.

## Verification Baseline

- Backend: `python3 -m unittest discover`
- Frontend: `npm test` and `npm run build` from `web/`
- Product UI smoke: `python scripts/run_product_e2e.py` from the repo root, or `make product-check` for the full beta acceptance path.
- Health/readiness: `GET /health` verifies process liveness; `GET /ready` verifies service dependency access.
- Operational metrics: `GET /metrics` exposes JSON counts for API diagnostics, including job status counts, stale running jobs, leases close to expiry, and analytics read-model row counts.
- Operable execution: `POST /run-jobs` enqueues work, `POST /run-jobs/process-next` processes one queued job, and `POST /run-jobs/recover-stale` recovers expired running leases.
- Worker CLI: `deltaeval-worker --once` processes one job; `deltaeval-worker --loop --sleep-seconds 2` runs a small local worker loop. The module form `python -m deltaeval.worker --once` remains available.
- LLM judge status: `GET /llm-judge/status` reports non-sensitive external judge configuration state; it never returns provider API keys.
- Paginated API: `GET /v1/runs`, `/v1/datasets`, `/v1/comparisons`, `/v1/failures`, `/v1/release-control`, `/v1/run-jobs`, `/v1/feedback`, and run subresources for spans, retrieval hits, tool calls, usage, judge decisions, artifacts, metric results, failures, and RAG gold candidates.
- Release governance API: `GET /v1/runs/{id}/failures`, `GET /v1/release-decisions`, `GET /v1/release-decisions/{id}`, and `POST /v1/release-decisions`.
- Detail API: `GET /v1/runs/{id}`, `/v1/runs/{id}/scorecard`, `/v1/runs/{id}/traces`, `/v1/datasets/{name}`, `/v1/comparisons/{id}`, and `/v1/comparisons/{id}/deltas`.
- Easy API tutorial: `.venv/bin/python examples/support_rag_release_check.py`
- ASGI entrypoint: `deltaeval.api.asgi:app`
- Smoke test: `python scripts/smoke_api.py`
- Release baseline: `python scripts/check_release_baseline.py`
- CI: `.github/workflows/ci.yml`

If these commands cannot run locally because of WSL, Node, or Python environment mismatch, use CI as the verification source and fix the local environment separately.

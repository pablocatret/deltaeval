# Changelog

All notable changes to DeltaEval will be documented here.

The format follows a practical subset of Keep a Changelog, and the project uses semantic versioning.

## [0.1.0b1] - 2026-04-15

### Added

- Domain contracts for specs, datasets, runs, traces, scorecards, comparisons, feedback, release gates, jobs, failures, analytics read models, and release decisions.
- Ports/adapters architecture with in-memory and SQLite implementations.
- SQLite migrations, durable stores, analytical query tables, audit events, API-key stores, tenant/project scope columns, and local queue persistence.
- Runtime execution engine, scorecard generation, comparison reports, release gates, replay/shadow workflows, and persistent run jobs with leases, heartbeats, retries, stale recovery, and cancellation requests.
- Easy Python API for synchronous release checks: `DeltaEvalProject.memory()`, `DeltaEvalProject.sqlite(path)`, simple dictionary datasets, callable evaluation, baseline/candidate comparison, release decisions, CI summaries, and `raise_for_release()`.
- Built-in evaluators for LLM, RAG, and agent workflows, including retrieval-hit evidence metrics and trajectory/tool-call diagnostics.
- Built-in metric results expose `scoring_method` and `limitations` details for deterministic heuristic evaluators.
- Optional `llm_judge_score` evaluator for server-configured HTTP Chat Completions-compatible judges, with provider-neutral settings, response limits, SSRF protections, and no provider secrets stored in the UI.
- Observability SDK for traces, spans, retrieval hits, tool calls, state transitions, usage, cost, sampling, batch ingestion, HTTP ingestion, and ASGI middleware.
- FastAPI app factory, ASGI entrypoint, paginated `/v1` read API, health/readiness, metrics, API-key/RBAC auth, tenant/project-scoped reads and derived writes, and demo seed route guarded by configuration.
- React UI for Settings, Runs, Run Detail, Evidence, Comparisons, Failures, Datasets, Run Jobs, Release Review, local API configuration, LLM judge status, guided tours, and demo onboarding.
- Dockerfile, Docker Compose, CI, smoke tests, release baseline checks, product E2E smoke, and repository hygiene checks.
- Mocked support RAG/agent release-check example at `examples/support_rag_release_check.py`.

### Notes

- This is a self-hosted technical beta focused on local and small self-hosted deployments.
- Distribution and DOI metadata are handled manually for the beta.

# Changelog

All notable changes to DeltaEval will be documented here.

The format follows a practical subset of Keep a Changelog, and the project uses semantic versioning once public releases begin.

## [0.1.0b1] - 2026-04-15

### Added

- Domain contracts for specs, datasets, runs, traces, scorecards, comparisons, feedback, release gates, jobs, failures, analytics read models, and release decisions.
- Ports/adapters architecture with in-memory and SQLite implementations.
- SQLite migrations, durable stores, analytical query tables, audit events, API-key stores, tenant/project scope columns, and local queue persistence.
- Runtime execution engine, scorecard generation, comparison reports, release gates, replay/shadow workflows, and persistent run jobs with leases, heartbeats, retries, stale recovery, and cancellation requests.
- Easy Python API for synchronous release checks: `DeltaEvalProject.memory()`, `DeltaEvalProject.sqlite(path)`, simple dictionary datasets, callable evaluation, baseline/candidate comparison, release decisions, CI summaries, and `raise_for_release()`.
- Built-in evaluators for LLM, RAG, and agent workflows, including retrieval-hit evidence metrics and trajectory/tool-call diagnostics.
- Built-in metric results expose `scoring_method` and `limitations` details for deterministic heuristic evaluators.
- Observability SDK for traces, spans, retrieval hits, tool calls, state transitions, usage, cost, sampling, batch ingestion, HTTP ingestion, and ASGI middleware.
- FastAPI app factory, ASGI entrypoint, paginated `/v1` read API, legacy compatibility routes, health/readiness, metrics, API-key/RBAC auth, and demo seed route guarded by configuration.
- React UI for Settings, Runs, Run Detail, Evidence, Comparisons, Failures, Datasets, Run Jobs, Release Control, local API configuration, guided tours, and demo onboarding.
- Dockerfile, Docker Compose, CI, smoke tests, release baseline checks, product E2E smoke, and repository hygiene checks.
- Mocked support RAG/agent release-check example at `examples/support_rag_release_check.py`.

### Notes

- This is a self-hosted technical beta. Identity-provider integration, external queues, and larger-scale deployment controls remain future work.
- Publication uses the maintainer checklist in `docs/release_publication.md`; release, PyPI upload, and Zenodo DOI assignment are not automated.

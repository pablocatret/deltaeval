# Contributing to DeltaEval

DeltaEval is infrastructure for LLM, RAG, and agent evaluation. Contributions should preserve the domain model, evidence visibility, reproducibility, and self-hosted posture described in the README and focused documents under `docs/`.

## Contribution Standard

Before opening a pull request, make sure the change has a clear domain owner:

- `Spec`: task, pipeline, eval, dataset, and release-gate contracts.
- `Execution`: runs, jobs, workers, replay, and operational state.
- `Evaluation`: metrics, judges, comparisons, failures, and release decisions.
- `Observability`: traces, spans, retrieval hits, tool calls, usage, cost, and feedback.
- `Access/API`: SDK, service layer, HTTP contracts, and UI-facing query shapes.
- `UI`: analytical workflows that expose evidence and decisions.

Avoid changes that hide retrieval evidence, collapse agent trajectories into single text outputs, weaken provenance, or add UI polish without analytical value.

## Local Setup

```bash
make install-test
make release-check
cd web
npm install
npm test
npm run build
```

For the full product walkthrough smoke:

```bash
make product-check
```

The Playwright smoke requires a supported Node environment such as Linux, WSL2, or CI. WSL1 is not supported by the current frontend toolchain.

## Pull Request Expectations

Every meaningful PR should include:

- A short explanation of the domain it changes.
- Tests for new behavior or a clear reason tests are not needed.
- Documentation updates when public behavior, setup, APIs, or workflows change.
- Backward-compatible migrations or rehydration behavior for stored records.
- No generated artifacts, local databases, caches, build outputs, or dependency directories.

Run before requesting review:

```bash
make release-check
cd web && npm test && npm run build
python scripts/check_repo_hygiene.py --include-untracked
git diff --check
```

## Design And Documentation Bar

Use direct technical language. Do not add vague product copy, demo-only abstractions, hidden defaults, or broad claims that are not backed by code and tests.

The README is the public entry point. The `docs/` directory should hold focused workflow and design documents. Tests remain the executable source of truth.

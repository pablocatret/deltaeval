# Development Setup

Target runtime: Python 3.12+. Local generated artifacts are ignored through `.gitignore`.

## Python environment

If `python3.12 -m venv .venv` fails because `ensurepip` is missing, install the OS venv package once:

```bash
sudo apt-get update
sudo apt-get install -y python3.12-venv
```

Create or refresh the local environment:

```bash
rm -rf .venv
make install-test
make check
```

If you only need the core package without FastAPI extras, use `make install`. If you need the API runtime but not tests, use `make install-api`.

Before a beta/self-hosted snapshot, run the stricter baseline:

```bash
make release-check
```

`make release-check` runs compileall, backend tests, API smoke, repository hygiene, `pip check`, and deployment-file validation with the active virtualenv.

## Easy API release check

Use the easy API for synchronous Python checks while developing application changes:

```python
from deltaeval import DeltaEvalProject

project = DeltaEvalProject.memory()
dataset = project.dataset("smoke_eval", [{"input": "status?", "expected": "healthy"}])

result = project.release_check(
    dataset,
    baseline=lambda payload: {"answer": "healthy"},
    candidate=lambda payload: {"answer": "healthy"},
    preset="llm_basic",
)

result.raise_for_release()
```

Use `DeltaEvalProject.sqlite(".testdata/release_check.db")` when you want to inspect the saved runs through the API/UI. The easy API refuses to reuse a dataset name with different content, so change the dataset name when the examples change.

Run the tracked tutorial:

```bash
.venv/bin/python examples/support_rag_release_check.py
```

It uses mocked retrieval and generation, writes a SQLite database, creates a blocked release decision, and prints IDs that can be opened through the API/UI.

## Product walkthrough

Seed the local SQLite database with a reproducible RAG/agent demo:

```bash
make seed-demo
```

The seed creates five example datasets, registered evaluators, baseline/candidate runs, trace evidence, queryable failures, feedback, a comparison report, a queued run job, and a release decision. It is idempotent: running it again returns the same resource IDs rather than duplicating the walkthrough.

Validate the complete walkthrough:

```bash
make demo-check
```

The check covers the API contracts used by the UI: Runs, Run Detail, trace evidence, usage, judge decisions, feedback, Datasets, Failures, Comparisons, Run Jobs, Release Control, and `/metrics`.
It also covers the browser seed path by calling `POST /demo/seed` with an admin demo key and confirming a viewer key cannot trigger it.

Run the full beta product acceptance check:

```bash
make product-check
```

The target runs backend release checks, frontend unit tests, frontend build, and a Playwright browser smoke. The browser smoke starts a temporary demo API, opens Settings, uses local demo defaults, seeds demo data from the UI, and visits run evidence, comparisons, release control, and run jobs.

Generate local product screenshots for repository or release review:

```bash
make showcase
```

The showcase flow starts an isolated demo API, opens the UI, seeds the product demo, captures Settings, Runs, Run Detail, Comparisons, Release Control, and Run Jobs, then renders the hero image from those screenshots. Outputs are written to `.showcase/`, which is ignored by Git. Review and move only selected final assets manually if you decide to publish them.

Start the API and UI:

```bash
make demo-api
cd web
npm run dev
```

If Vite fails with `Cannot find module @rollup/rollup-linux-x64-gnu`, the frontend dependencies were installed for Windows but are being executed from WSL/Linux. Reinstall them from the same environment where you run Vite:

```bash
cd web
mv node_modules node_modules.win-broken
npm install
npm run dev
```

Do not alternate between Windows Node and WSL Node with the same `web/node_modules` directory. Rollup installs platform-specific optional packages, so the install and `npm run dev` must happen on the same OS side.

Open the UI Settings page and use:

- Click `Use Local Demo Defaults`
- Click `Save and Check`
- Click `Seed Demo From UI`

If you want to trigger the seed visually from Settings instead of the CLI, start the API with `DELTAEVAL_DEMO_MUTATIONS=true` and use `local-admin`. The button is intentionally disabled by backend configuration unless that flag is set.

For local unauthenticated walkthroughs, `make demo-api` starts the API with demo seeding and local Vite CORS enabled for the usual Vite origins on `localhost` and `127.0.0.1` ports `5173` through `5175`, plus Vite preview port `4173`. Then open the UI Settings page, leave API Key empty, and click `Seed Demo From UI`.

If port `8000` is already occupied by an older API process, start the demo API on another port and use that exact URL in Settings:

```bash
make demo-api PORT=8001
```

Then set:

- API URL: `http://127.0.0.1:8001`
- API Key: leave empty

Expected walkthrough:

- Settings reports `Start Here` with API reachable, ready, demo seed, demo data, UI origin, auth mode, and CORS status.
- Runs ledger contains `demo-baseline-run`, `demo-candidate-run`, and a queued demo job.
- Datasets contains source QA, production-derived shadow, RAG gold, agent edge-case, and primary RAG/agent demo datasets.
- Run detail contains the trace tree plus Retrieval Hits, Tool Calls, Usage, and Judge Decisions evidence tables.
- Feedback is already attached to the demo candidate run so the review section is not empty.
- Comparisons contains the demo baseline/candidate metric deltas.
- Release Control marks the candidate as blocked with a recorded decision.

WSL1 cannot run the current Node frontend toolchain reliably. Use WSL2, native Windows Node, Linux, or CI for `npm test`, `npm run build`, and `npm run e2e`.

## Git Hygiene

Before publishing or opening a pull request, confirm that generated artifacts remain ignored and only source, documentation, tests, configuration, and selected assets are staged:

```bash
python scripts/check_repo_hygiene.py --include-untracked
git status --short --ignored
git add .
python scripts/check_repo_hygiene.py
```

Ignored local artifacts include `.venv/`, `.testdata/`, Python caches, `web/node_modules/`, `web/dist/`, and TypeScript build info.

For the public repository snapshot, also confirm that Playwright artifacts such as `web/test-results/`, `web/playwright-report/`, and `web/blob-report/` are ignored:

```bash
python scripts/check_repo_hygiene.py --include-untracked
git diff --check
```

## Packaging

Before publishing a PyPI beta, install development dependencies and validate the generated package:

```bash
make install-test
.venv/bin/pip install -e ".[dev]"
make package-check
```

`make package-check` builds the source distribution and wheel in `dist/` using the active virtualenv, then validates them with `twine check`. The `dist/` directory is ignored and must not be committed.

## Self-hosted container

`docker-compose.yml` reads `.env.example` for local defaults. The included API keys are demo credentials and must be replaced before exposing the API.

```bash
docker compose up --build
curl http://localhost:8000/health
curl http://localhost:8000/ready
curl -i http://localhost:8000/v1/runs
curl -H "Authorization: Bearer local-viewer" http://localhost:8000/v1/runs
```

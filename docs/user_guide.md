# DeltaEval User Guide

Run a Python release check, start the API, open the UI, seed demo data, inspect evaluation evidence, review a comparison, and check release review.

## 1. Prerequisites

Use a supported environment:

- Python 3.12 or 3.13.
- Node 22 for the frontend.
- Linux, WSL2, macOS, or CI for frontend tests and Playwright.
- Docker is optional for the container path.

WSL1 is not recommended for the frontend toolchain because Rollup and Node optional dependencies are platform-specific.

## 2. Install And Verify The Backend

From the repository root:

```bash
make install-test
make release-check
```

Expected result:

- Python modules compile.
- Backend tests pass.
- API smoke passes.
- Demo walkthrough check passes.
- Repository hygiene check passes.
- `pip check` reports no broken requirements.

If this fails, fix the failing check before using the UI. The UI depends on the same API contracts covered by this baseline.

## 3. Run A Python Release Check

Use the easy API when you want a local or CI release check without starting the API server:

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

Expected behavior:

- The baseline and candidate runs are stored.
- A comparison is created.
- A release decision is recorded as `approved` or `blocked`.
- `raise_for_release()` raises `DeltaEvalReleaseError` when the candidate gates fail.

For a fuller RAG/agent walkthrough with mocked retrieval, tool calls, state transitions, usage, feedback, and a blocked release decision:

```bash
.venv/bin/python examples/support_rag_release_check.py
```

The example writes `.testdata/examples/support_rag_release_check.db`. You can inspect that database with the API and UI by setting `DELTAEVAL_DB_PATH` to the generated path.

See `docs/easy_api.md` for presets, dataset rules, gates, and the prediction dictionary fields used for RAG and agent evidence.

## 4. Start A Local Demo API

Use the demo API target:

```bash
make demo-api
```

This starts FastAPI on `http://127.0.0.1:8000` with:

- SQLite database at `.testdata/deltaeval_api.db`.
- Authentication disabled for local walkthroughs.
- Demo seed mutations enabled.
- CORS enabled for common Vite local origins.

If port `8000` is busy:

```bash
make demo-api PORT=8001
```

Then use `http://127.0.0.1:8001` in the UI Settings page.

## 5. Start The UI

In a second terminal:

```bash
cd web
npm install
npm run dev
```

Open the URL printed by Vite. Usually this is one of:

- `http://localhost:5173`
- `http://127.0.0.1:5173`

If dependencies were previously installed on the Windows side and you are now using WSL/Linux, reinstall them from the same environment where you run Vite. Do not share one `node_modules` directory between Windows Node and WSL Node.

## 6. Configure The UI

Open `Settings`.

Use this sequence:

1. Click `Use Local Demo Defaults`.
2. Confirm `API Base URL` points to your running API, for example `http://127.0.0.1:8000`.
3. Leave `API Key` empty when using `make demo-api`.
4. Click `Save and Check`.

Expected result:

- `Connection ready` appears.
- `Start Here` shows API reachable and ready.
- Demo seed is available.
- CORS status matches the current UI origin.

If connection fails:

- Confirm the API terminal is still running.
- Confirm the port matches the UI setting.
- Confirm the browser origin is included in `DELTAEVAL_CORS_ORIGINS`.
- If auth is enabled, use a key with the right role.

## 7. Seed Demo Data From The UI

In `Settings`, click `Seed Demo From UI`.

Expected result:

- `Demo ready` appears.
- `Product Walkthrough` links appear.
- Runs, datasets, comparisons, release decisions, evidence rows, and a run job are created or reused idempotently.

The seed is intentionally guarded by `DELTAEVAL_DEMO_MUTATIONS=true`. Keep that flag disabled outside local demos.

## 8. Inspect Runs

Open `Runs`.

What to look for:

- Baseline and candidate demo runs.
- Dataset, environment, model, score, status, and gate status.
- Start-run form for synchronous execution.
- Run-job form for durable queued execution.

Use Runs when you want to answer:

- Which candidate version was evaluated?
- Which dataset and runtime were used?
- Did the run complete?
- Did the release gates pass?

## 9. Inspect Run Detail And Evidence

Open the candidate run from Runs or from the Settings walkthrough.

Key sections:

- `Diagnosis Summary`: top failure category, worst metric, retrieval evidence count, tool failure rate, tokens, cost, and next action.
- `Span Tree`: execution structure and selected span details.
- `Queryable Evidence`: retrieval hits, tool calls, usage, and judge decisions.
- `Failure Actions`: failure modes with evidence and recommended actions.
- `RAG Gold Curation`: candidate chunks that can become reference evidence.
- `Artifacts and Feedback`: stored scorecards, outputs, and human review notes.

Use Run Detail to answer:

- What failed?
- Was the issue retrieval, generation, tool use, or judging?
- Which evidence supports the conclusion?
- What should be reviewed next?

## 10. Review Comparisons

Open `Comparisons`.

What to look for:

- Baseline/candidate run pair.
- Metric deltas.
- Regressions and improvements.
- Gate impact.

Use Comparisons when you want to answer:

- Did the candidate improve over the baseline?
- Which metrics regressed?
- Is the regression meaningful enough to block release?

## 11. Review Release Review

Open `Release Review`.

What to look for:

- Candidate run status.
- Gate result.
- Latest release decision.
- Compare-before-release affordances.
- Decision notes and override status when present.
- Reminder that release decisions are audit records, not safety, security, or compliance certifications.

Use Release Review when you want to answer:

- Should a reviewer accept this candidate for promotion?
- Which gate blocked it?
- Was there a reviewer decision?
- Is an override justified?

## 12. Review Run Jobs

Open `Run Jobs`.

What to look for:

- Queued, running, completed, failed, or cancelled jobs.
- Attempts and retry budget.
- Idempotency key.
- Timeout and lease-related state.
- Worker action to process the next job.

Use Run Jobs when you want to answer:

- Is evaluation work queued?
- Did a worker process it?
- Did retries or cancellation happen?
- Is a job stale or blocked?

## 13. Optional Container Path

Use Docker Compose for a self-hosted API smoke:

```bash
docker compose up --build
curl http://localhost:8000/health
curl http://localhost:8000/ready
curl -H "Authorization: Bearer local-viewer" http://localhost:8000/v1/runs
```

The keys in `.env.example` are demo keys. Replace them before exposing the API.

## 14. Full Verification

Before sharing a demo or relying on a local setup:

```bash
make product-check
python scripts/check_repo_hygiene.py --include-untracked
git diff --check
```

Expected result:

- Backend release baseline passes.
- Frontend tests pass.
- Frontend build passes.
- Playwright product smoke passes.
- Generated artifacts are ignored.
- No whitespace errors are present.

## 15. What DeltaEval Is Not

DeltaEval is software tooling, not legal, compliance, security, medical, financial, or professional advice. Operators use it at their own risk and remain responsible for data-handling policies, production controls, provider choices, human review, and regulatory obligations.

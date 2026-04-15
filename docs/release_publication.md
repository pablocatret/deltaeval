# Release Publication Checklist

Maintainer checklist for a public release. Publication is manual.

## 1. Local Verification

Run the full local baseline from a clean virtual environment:

```bash
make install-test
.venv/bin/pip install -e ".[dev]"
make release-check
.venv/bin/python examples/support_rag_release_check.py
cd web && npm test && npm run build
cd ..
.venv/bin/python scripts/run_product_e2e.py
make package-check
.venv/bin/python scripts/check_repo_hygiene.py --include-untracked
git diff --check
git status --short --ignored
```

Only public source files, documentation, tests, configuration, and selected assets should be staged. Do not stage `.venv/`, `.testdata/`, `.showcase/`, `dist/`, `web/dist/`, `web/node_modules/`, Playwright artifacts, caches, local databases, logs, or secrets. The package build uses the active virtualenv, so install `.[dev]` before running `make package-check`.

## 2. GitHub

1. Create a release commit after reviewing the full staged diff.
2. Push to GitHub.
3. Confirm GitHub Actions passes on the default branch.
4. Create tag `v0.1.0b1` only after CI is green.
5. Create a GitHub release marked as pre-release.

## 3. PyPI

Before publishing, confirm that the `deltaeval` project name is available or controlled by the maintainer account.

Recommended order:

```bash
make package-check
.venv/bin/python -m twine upload --repository testpypi dist/*
```

Install from TestPyPI in a clean environment and run a minimal import/API smoke. Publish to real PyPI only after TestPyPI, GitHub CI, and local package checks pass:

```bash
.venv/bin/python -m twine upload dist/*
```

The first public package version is `0.1.0b1`.

## 4. Zenodo

Zenodo DOI assignment should happen only after the GitHub repository is public and connected to Zenodo. Do not add DOI badges or DOI references until Zenodo has archived a real GitHub release.

## 5. Post-Publication Checks

After publication:

- Confirm the README renders correctly on GitHub and PyPI.
- Confirm `pip install deltaeval==0.1.0b1` works in a clean environment.
- Confirm `import deltaeval` works.
- Confirm `from deltaeval import DeltaEvalProject` works and the easy API tutorial can run from a checkout without network or API keys.
- Confirm issue templates, security policy, citation metadata, and license are visible on GitHub.
- Confirm no ignored local artifacts were uploaded.

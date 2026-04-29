.PHONY: venv install install-api install-test test compile smoke hygiene pip-check package-check check release-check seed-demo demo-check demo-api showcase product-demo product-check clean-pyc

PYTHON ?= python3.12
VENV ?= .venv
VENV_PYTHON := $(VENV)/bin/python
VENV_PIP := $(VENV)/bin/pip
RUN_PYTHON ?= $(VENV_PYTHON)
HOST ?= 127.0.0.1
PORT ?= 8000
UI_ORIGINS ?= http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:5175,http://127.0.0.1:5175,http://localhost:4173,http://127.0.0.1:4173

venv:
	$(PYTHON) -m venv $(VENV)

install: venv
	$(VENV_PIP) install -e .

install-api: venv
	$(VENV_PIP) install -e ".[api]"

install-test: venv
	$(VENV_PIP) install -e ".[api,test]"

test:
	$(RUN_PYTHON) -m unittest discover

compile:
	$(RUN_PYTHON) -m compileall -q src tests scripts

smoke:
	$(RUN_PYTHON) scripts/smoke_api.py

hygiene:
	$(RUN_PYTHON) scripts/check_repo_hygiene.py

pip-check:
	$(RUN_PYTHON) -m pip check

package-check:
	$(RUN_PYTHON) -c "import pathlib, shutil; [shutil.rmtree(pathlib.Path(path), ignore_errors=True) for path in ('build', 'dist', 'src/deltaeval.egg-info')]"
	$(RUN_PYTHON) -m build --sdist --wheel --no-isolation
	$(RUN_PYTHON) -m twine check dist/*

check: compile test smoke hygiene

release-check:
	$(RUN_PYTHON) scripts/check_release_baseline.py

seed-demo:
	$(RUN_PYTHON) scripts/seed_demo.py --db-path .testdata/deltaeval_api.db

demo-check:
	$(RUN_PYTHON) scripts/check_demo_walkthrough.py --db-path .testdata/demo_walkthrough.db --reset-demo

demo-api:
	DELTAEVAL_DB_PATH=.testdata/deltaeval_api.db DELTAEVAL_AUTH_ENABLED=false DELTAEVAL_BOOTSTRAP_MUTATIONS=true DELTAEVAL_DEMO_MUTATIONS=true DELTAEVAL_CORS_ORIGINS=$(UI_ORIGINS) $(RUN_PYTHON) -m uvicorn deltaeval.api.asgi:app --host $(HOST) --port $(PORT)

showcase:
	$(RUN_PYTHON) scripts/run_showcase.py

product-demo:
	@printf '%s\n' 'Terminal 1: make demo-api PORT=8000' 'Terminal 2: cd web && npm run dev' 'Open http://localhost:5173/settings, click Use Local Demo Defaults, Save and Check, then Seed Demo From UI.'

product-check: release-check
	cd web && npm test
	cd web && npm run build
	$(RUN_PYTHON) scripts/run_product_e2e.py

clean-pyc:
	find src tests scripts -type d -name __pycache__ -prune -exec rm -rf {} +

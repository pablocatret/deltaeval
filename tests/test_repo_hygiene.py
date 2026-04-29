from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_release_baseline
import check_repo_hygiene


class RepoHygieneTests(unittest.TestCase):
    def test_generated_artifact_detection_covers_common_outputs(self) -> None:
        paths = [
            "src/deltaeval/__pycache__/sdk.cpython-312.pyc",
            "web/dist/index.html",
            "web/test-results/product-demo/error-context.md",
            "web/playwright-report/index.html",
            "web/blob-report/report.zip",
            "web/.playwright/chromium/state.json",
            ".showcase/deltaeval-hero.png",
            ".showcase/screenshots/03-run-detail-evidence.png",
            "build/lib/deltaeval/sdk.py",
            "dist/deltaeval-0.1.0b1.tar.gz",
            "web/tsconfig.app.tsbuildinfo",
            ".testdata/demo.sqlite",
            "local-prod.db",
            "secrets/private.pem",
            "certs/public.crt",
            "src/deltaeval.egg-info/PKG-INFO",
            "src/deltaeval/sdk.py",
        ]
        self.assertEqual(
            check_repo_hygiene.find_generated_artifacts(paths),
            [
                ".showcase/deltaeval-hero.png",
                ".showcase/screenshots/03-run-detail-evidence.png",
                ".testdata/demo.sqlite",
                "build/lib/deltaeval/sdk.py",
                "certs/public.crt",
                "dist/deltaeval-0.1.0b1.tar.gz",
                "local-prod.db",
                "secrets/private.pem",
                "src/deltaeval.egg-info/PKG-INFO",
                "src/deltaeval/__pycache__/sdk.cpython-312.pyc",
                "web/.playwright/chromium/state.json",
                "web/blob-report/report.zip",
                "web/dist/index.html",
                "web/playwright-report/index.html",
                "web/test-results/product-demo/error-context.md",
                "web/tsconfig.app.tsbuildinfo",
            ],
        )

    def test_release_baseline_validation_requires_deploy_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "Dockerfile").write_text(
                'RUN python -m pip install --no-cache-dir ".[api]"\n'
                "USER deltaeval\n"
                'CMD ["uvicorn", "deltaeval.api.asgi:app"]\n',
                encoding="utf-8",
            )
            (root / "docker-compose.yml").write_text(
                "env_file:\n"
                "  - .env.example\n"
                "volumes:\n"
                "  - deltaeval-data:/data\n",
                encoding="utf-8",
            )
            (root / ".env.example").write_text(
                "DELTAEVAL_DB_PATH=/data/deltaeval.db\n"
                "DELTAEVAL_AUTH_ENABLED=true\n"
                "DELTAEVAL_API_KEYS_JSON={}\n"
                "DELTAEVAL_BOOTSTRAP_MUTATIONS=false\n"
                "DELTAEVAL_DEMO_MUTATIONS=false\n"
                "DELTAEVAL_CORS_ORIGINS=\n"
                "DELTAEVAL_LLM_JUDGE_ENABLED=false\n"
                "DELTAEVAL_LLM_JUDGE_BASE_URL=\n"
                "DELTAEVAL_LLM_JUDGE_API_KEY=\n"
                "DELTAEVAL_LLM_JUDGE_MODEL=\n"
                "DELTAEVAL_LLM_JUDGE_MAX_RESPONSE_BYTES=65536\n",
                encoding="utf-8",
            )
            for name in (
                ".dockerignore",
                ".gitignore",
                "LICENSE",
                "README.md",
                "CONTRIBUTING.md",
                "SECURITY.md",
                "CODE_OF_CONDUCT.md",
                "CHANGELOG.md",
                "CITATION.cff",
                "DISCLAIMER.md",
                "PRIVACY.md",
                "llms.txt",
            ):
                (root / name).write_text("", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "architecture.md").write_text("", encoding="utf-8")
            (root / "docs" / "user_guide.md").write_text("", encoding="utf-8")
            (root / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True)
            (root / ".github" / "PULL_REQUEST_TEMPLATE.md").write_text("", encoding="utf-8")
            for name in ("bug_report.yml", "feature_request.yml", "evaluation_case.yml"):
                (root / ".github" / "ISSUE_TEMPLATE" / name).write_text("", encoding="utf-8")

            check_release_baseline.validate_release_files(root)

    def test_package_check_cleans_local_build_artifacts_before_importing_build_module(self) -> None:
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        package_check = makefile.split("package-check:", 1)[1].split("\ncheck:", 1)[0]

        self.assertIn("shutil.rmtree", package_check)
        self.assertIn("'build'", package_check)
        self.assertIn("'dist'", package_check)
        self.assertIn("'src/deltaeval.egg-info'", package_check)
        self.assertLess(package_check.index("shutil.rmtree"), package_check.index("-m build"))


if __name__ == "__main__":
    unittest.main()

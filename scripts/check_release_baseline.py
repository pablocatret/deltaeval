from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    validate_release_files(ROOT)
    commands = [
        [sys.executable, "-m", "compileall", "-q", "src", "tests", "scripts"],
        [sys.executable, "-m", "unittest", "discover"],
        [sys.executable, "scripts/smoke_api.py"],
        [sys.executable, "scripts/check_demo_walkthrough.py", "--db-path", ".testdata/demo_walkthrough.db", "--reset-demo"],
        [sys.executable, "scripts/check_repo_hygiene.py"],
        [sys.executable, "-m", "pip", "check"],
    ]
    for command in commands:
        print(f"+ {' '.join(command)}", flush=True)
        subprocess.run(command, cwd=ROOT, check=True)


def validate_release_files(root: Path) -> None:
    required_files = [
        root / "Dockerfile",
        root / "docker-compose.yml",
        root / ".env.example",
        root / ".dockerignore",
        root / ".gitignore",
        root / "LICENSE",
        root / "README.md",
        root / "CONTRIBUTING.md",
        root / "SECURITY.md",
        root / "CODE_OF_CONDUCT.md",
        root / "CHANGELOG.md",
        root / "CITATION.cff",
        root / "DISCLAIMER.md",
        root / "PRIVACY.md",
        root / "llms.txt",
        root / "docs" / "architecture.md",
        root / "docs" / "user_guide.md",
        root / ".github" / "PULL_REQUEST_TEMPLATE.md",
        root / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml",
        root / ".github" / "ISSUE_TEMPLATE" / "feature_request.yml",
        root / ".github" / "ISSUE_TEMPLATE" / "evaluation_case.yml",
    ]
    missing = [str(path.relative_to(root)) for path in required_files if not path.exists()]
    if missing:
        raise SystemExit(f"Missing release baseline files: {', '.join(missing)}")

    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    if "pip install --no-cache-dir" not in dockerfile or "-e " in dockerfile:
        raise SystemExit("Dockerfile must install the package normally, not as an editable install.")
    if "USER deltaeval" not in dockerfile:
        raise SystemExit("Dockerfile must run the API as the non-root deltaeval user.")
    if "deltaeval.api.asgi:app" not in dockerfile:
        raise SystemExit("Dockerfile must keep deltaeval.api.asgi:app as the ASGI entrypoint.")

    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
    if ".env.example" not in compose:
        raise SystemExit("docker-compose.yml must reference .env.example for local self-hosted defaults.")
    if "deltaeval-data:/data" not in compose:
        raise SystemExit("docker-compose.yml must persist SQLite data in the deltaeval-data volume.")

    env_example = (root / ".env.example").read_text(encoding="utf-8")
    for key in (
        "DELTAEVAL_DB_PATH=",
        "DELTAEVAL_AUTH_ENABLED=",
        "DELTAEVAL_API_KEYS_JSON=",
        "DELTAEVAL_BOOTSTRAP_MUTATIONS=",
        "DELTAEVAL_DEMO_MUTATIONS=",
        "DELTAEVAL_CORS_ORIGINS=",
        "DELTAEVAL_LLM_JUDGE_ENABLED=",
        "DELTAEVAL_LLM_JUDGE_BASE_URL=",
        "DELTAEVAL_LLM_JUDGE_API_KEY=",
        "DELTAEVAL_LLM_JUDGE_MODEL=",
        "DELTAEVAL_LLM_JUDGE_MAX_RESPONSE_BYTES=",
    ):
        if key not in env_example:
            raise SystemExit(f".env.example must define {key.rstrip('=')}.")


if __name__ == "__main__":
    main()

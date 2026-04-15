from __future__ import annotations

import argparse
import subprocess
import sys


BLOCKED_PREFIXES = (
    ".testdata/",
    ".showcase/",
    ".venv/",
    "build/",
    "dist/",
    "web/node_modules/",
    "web/node_modules.",
    "web/dist/",
    "web/test-results/",
    "web/playwright-report/",
    "web/blob-report/",
    "web/.playwright/",
)
BLOCKED_SUFFIXES = (
    ".pyc",
    ".pyo",
    ".tsbuildinfo",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".pem",
    ".key",
    ".crt",
    ".p12",
    ".pfx",
)
BLOCKED_PARTS = (
    "/__pycache__/",
    ".egg-info/",
)


def is_generated_artifact(path: str) -> bool:
    normalized = path.strip().replace("\\", "/")
    if not normalized:
        return False
    return (
        normalized.startswith(BLOCKED_PREFIXES)
        or normalized.endswith(BLOCKED_SUFFIXES)
        or any(part in normalized for part in BLOCKED_PARTS)
    )


def find_generated_artifacts(paths: list[str]) -> list[str]:
    return sorted({path.strip().replace("\\", "/") for path in paths if is_generated_artifact(path)})


def git_paths(*, include_untracked: bool = False) -> list[str]:
    commands = [
        ["git", "ls-files"],
        ["git", "diff", "--name-only", "--cached"],
    ]
    if include_untracked:
        commands.append(["git", "ls-files", "--others", "--exclude-standard"])
    paths: list[str] = []
    for command in commands:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        paths.extend(result.stdout.splitlines())
    return paths


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Fail if generated artifacts are candidates for version control.")
    parser.add_argument(
        "--include-untracked",
        action="store_true",
        help="Also validate untracked, non-ignored files. Useful before the first repository snapshot.",
    )
    args = parser.parse_args(argv)

    offenders = find_generated_artifacts(git_paths(include_untracked=args.include_untracked))
    if offenders:
        print("Generated artifacts are tracked or staged and must be removed from Git:", file=sys.stderr)
        for path in offenders:
            print(f"- {path}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()

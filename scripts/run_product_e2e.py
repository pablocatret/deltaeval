from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TESTDATA = ROOT / ".testdata"


def main() -> None:
    api_port = int(os.environ.get("DELTAEVAL_E2E_API_PORT", "8765"))
    ui_port = int(os.environ.get("DELTAEVAL_E2E_UI_PORT", "4173"))
    api_url = f"http://127.0.0.1:{api_port}"
    ui_origin = f"http://127.0.0.1:{ui_port}"
    db_path = TESTDATA / "product_e2e.db"
    log_path = TESTDATA / "product_e2e_api.log"
    TESTDATA.mkdir(exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    env = os.environ.copy()
    env.update(
        {
            "DELTAEVAL_DB_PATH": str(db_path),
            "DELTAEVAL_AUTH_ENABLED": "false",
            "DELTAEVAL_BOOTSTRAP_MUTATIONS": "true",
            "DELTAEVAL_DEMO_MUTATIONS": "true",
            "DELTAEVAL_CORS_ORIGINS": f"{ui_origin},http://localhost:{ui_port}",
        }
    )
    with log_path.open("w", encoding="utf-8") as log_file:
        api_process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "deltaeval.api.asgi:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(api_port),
            ],
            cwd=ROOT,
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        try:
            wait_for_health(f"{api_url}/health", api_process, log_path)
            e2e_env = os.environ.copy()
            e2e_env.update(
                {
                    "VITE_API_BASE_URL": api_url,
                    "DELTAEVAL_E2E_API_PORT": str(api_port),
                    "DELTAEVAL_E2E_UI_PORT": str(ui_port),
                }
            )
            subprocess.run([npm_command(), "run", "e2e"], cwd=WEB, env=e2e_env, check=True)
        finally:
            api_process.terminate()
            try:
                api_process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                api_process.kill()
                api_process.wait(timeout=5)


def wait_for_health(url: str, process: subprocess.Popen[bytes], log_path: Path) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(f"API process exited early with code {process.returncode}. See {log_path}.")
        try:
            with urllib.request.urlopen(url, timeout=1.5) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.35)
    raise SystemExit(f"Timed out waiting for {url}. See {log_path}.")


def npm_command() -> str:
    command = shutil.which("npm") or shutil.which("npm.cmd")
    if command is None:
        raise SystemExit("npm is required to run product E2E. Install Node.js/npm and retry.")
    return command


if __name__ == "__main__":
    main()

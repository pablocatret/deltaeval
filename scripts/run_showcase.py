from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TESTDATA = ROOT / ".testdata"
SHOWCASE = ROOT / ".showcase"


def main() -> None:
    api_port = _port_from_env("DELTAEVAL_SHOWCASE_API_PORT", 8766)
    ui_port = _port_from_env("DELTAEVAL_SHOWCASE_UI_PORT", 4174)
    api_url = f"http://127.0.0.1:{api_port}"
    ui_origin = f"http://127.0.0.1:{ui_port}"
    db_path = TESTDATA / "showcase.db"
    log_path = TESTDATA / "showcase_api.log"

    _prepare_output(db_path)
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
            showcase_env = os.environ.copy()
            showcase_env.update(
                {
                    "VITE_API_BASE_URL": api_url,
                    "DELTAEVAL_SHOWCASE_API_PORT": str(api_port),
                    "DELTAEVAL_SHOWCASE_UI_PORT": str(ui_port),
                    "DELTAEVAL_SHOWCASE_OUTPUT_DIR": str(SHOWCASE),
                }
            )
            subprocess.run(["npm", "run", "showcase"], cwd=WEB, env=showcase_env, check=True)
        finally:
            api_process.terminate()
            try:
                api_process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                api_process.kill()
                api_process.wait(timeout=5)

    _assert_outputs()
    print(f"Showcase assets generated in {SHOWCASE.relative_to(ROOT)}")


def _prepare_output(db_path: Path) -> None:
    TESTDATA.mkdir(exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    if SHOWCASE.exists():
        shutil.rmtree(SHOWCASE)
    (SHOWCASE / "screenshots").mkdir(parents=True)


def _port_from_env(name: str, default: int) -> int:
    if name in os.environ:
        port = int(os.environ[name])
        if not _port_available(port):
            raise SystemExit(f"{name}={port} is already in use. Stop that process or choose another port.")
        return port
    for port in range(default, default + 50):
        if _port_available(port):
            return port
    raise SystemExit(f"No free local port found in range {default}-{default + 49}.")


def _port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def _assert_outputs() -> None:
    expected = [
        SHOWCASE / "deltaeval-hero.png",
        SHOWCASE / "deltaeval-social-preview.png",
        SHOWCASE / "screenshots" / "01-settings.png",
        SHOWCASE / "screenshots" / "02-runs.png",
        SHOWCASE / "screenshots" / "03-run-detail-evidence.png",
        SHOWCASE / "screenshots" / "04-comparisons.png",
        SHOWCASE / "screenshots" / "05-release-control.png",
        SHOWCASE / "screenshots" / "06-run-jobs.png",
    ]
    missing = [path for path in expected if not path.exists() or path.stat().st_size == 0]
    if missing:
        joined = "\n".join(f"- {path.relative_to(ROOT)}" for path in missing)
        raise SystemExit(f"Showcase generation finished but expected assets are missing:\n{joined}")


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


if __name__ == "__main__":
    main()

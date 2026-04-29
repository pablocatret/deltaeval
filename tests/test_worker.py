from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval import DeltaEval
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.capabilities.judges import LLMJudgeSettings
from deltaeval.domain.schemas import DatasetExample, DatasetSpec, EvalSpec, JudgeDecision, RunSpec, TaskSpec
from deltaeval import worker


class WorkerCliTests(unittest.TestCase):
    def _db_path(self, name: str) -> Path:
        tmpdir = ROOT / ".testdata"
        tmpdir.mkdir(exist_ok=True)
        path = tmpdir / name
        if path.exists():
            path.unlink()
        return path

    def test_worker_once_processes_persisted_sqlite_job(self) -> None:
        db_path = self._db_path("worker_once.db")
        framework = DeltaEval.create_sqlite(db_path)
        framework.register_dataset(
            DatasetSpec(
                name="worker_dataset",
                examples=[DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"})],
            )
        )
        framework.register_evaluator(create_builtin_evaluator("exact_match"))
        framework.register_runtime_preset("worker-runtime", {"name": "worker-runtime", "mode": "static", "payload": {"answer": "A"}})
        queued = framework.enqueue_run_job(
            RunSpec(
                name="worker-run",
                task=TaskSpec(name="qa", input_keys=("question",), output_keys=("answer",)),
                dataset_name="worker_dataset",
                eval_spec=EvalSpec(evaluators=("exact_match",)),
            ),
            runtime_name="worker-runtime",
            evaluator_names=["exact_match"],
        )

        result = self._run_worker(db_path, "--once")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertTrue(payload["processed"])
        self.assertEqual(payload["job"]["id"], queued["job"].id)
        self.assertEqual(payload["job"]["status"], "completed")
        self.assertEqual(DeltaEval.create_sqlite(db_path).app.get_run_job(queued["job"].id).status, "completed")

    def test_worker_loop_can_stop_after_max_iterations(self) -> None:
        db_path = self._db_path("worker_loop_empty.db")
        result = self._run_worker(db_path, "--loop", "--sleep-seconds", "0", "--max-iterations", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertFalse(payload["processed"])

    def test_worker_once_uses_server_llm_judge_settings_from_env(self) -> None:
        db_path = self._db_path("worker_llm_judge.db")
        framework = DeltaEval.create_sqlite(db_path)
        framework.app.llm_judge_settings = LLMJudgeSettings(
            enabled=True,
            base_url="http://127.0.0.1:11434/v1",
            api_key="secret-worker-key",
            model="judge-model",
            allow_private_network=True,
        )
        framework.register_dataset(
            DatasetSpec(
                name="worker_llm_dataset",
                examples=[DatasetExample(input={"question": "status?"}, expected_output={"answer": "healthy"})],
            )
        )
        framework.app.registry.register(
            "evaluator",
            "llm_judge_score",
            {"name": "llm_judge_score", "factory": "configured_llm_judge"},
        )
        framework.register_runtime_preset("worker-runtime", {"name": "worker-runtime", "mode": "static", "payload": {"answer": "healthy"}})
        queued = framework.enqueue_run_job(
            RunSpec(
                name="worker-llm-run",
                task=TaskSpec(name="qa", input_keys=("question",), output_keys=("answer",)),
                dataset_name="worker_llm_dataset",
                eval_spec=EvalSpec(evaluators=("llm_judge_score",), thresholds={"llm_judge_score": 0.65}),
            ),
            runtime_name="worker-runtime",
            evaluator_names=["llm_judge_score"],
        )

        env = {
            "DELTAEVAL_DB_PATH": str(db_path),
            "DELTAEVAL_LLM_JUDGE_ENABLED": "true",
            "DELTAEVAL_LLM_JUDGE_BASE_URL": "http://127.0.0.1:11434/v1",
            "DELTAEVAL_LLM_JUDGE_API_KEY": "secret-worker-key",
            "DELTAEVAL_LLM_JUDGE_MODEL": "judge-model",
            "DELTAEVAL_LLM_JUDGE_ALLOW_PRIVATE_NETWORK": "true",
        }
        stdout = StringIO()
        with patch.dict(os.environ, env, clear=False), patch(
            "deltaeval.capabilities.judges.HTTPChatJudge.judge",
            return_value=JudgeDecision(judge_name="http_chat_judge", score=0.9, verdict="pass", reasoning="ok"),
        ), redirect_stdout(stdout):
            exit_code = worker.main(["--once"])

        payload = json.loads(stdout.getvalue().strip().splitlines()[-1])
        self.assertEqual(exit_code, 0)
        self.assertTrue(payload["processed"])
        self.assertEqual(payload["job"]["id"], queued["job"].id)
        self.assertEqual(payload["job"]["status"], "completed")
        self.assertEqual(DeltaEval.create_sqlite(db_path).app.get_run_job(queued["job"].id).status, "completed")

    def _run_worker(self, db_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["DELTAEVAL_DB_PATH"] = str(db_path)
        env["PYTHONPATH"] = f"{SRC}{os.pathsep}{env.get('PYTHONPATH', '')}"
        return subprocess.run(
            [sys.executable, "-m", "deltaeval.worker", *args],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import os
import unittest
from contextlib import contextmanager
from typing import Any
from unittest import mock

from deltaeval.capabilities.evaluators import JudgeEvaluator
from deltaeval.capabilities.factory import create_builtin_evaluator
from deltaeval.capabilities import judges as judges_module
from deltaeval.capabilities.judges import HTTPChatJudge, LLMJudgeConfigError, LLMJudgeSettings
from deltaeval.domain.schemas import DatasetExample, EvalSpec, RunSpec, TaskSpec
from deltaeval.easy import DeltaEvalProject


class FakeHTTPTransport:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.requests: list[tuple[Any, float, int]] = []

    def __call__(self, request: Any, timeout: float, max_response_bytes: int) -> tuple[int, dict[str, str], bytes]:
        self.requests.append((request, timeout, max_response_bytes))
        return 200, {"content-type": "application/json"}, json.dumps(self.payload).encode("utf-8")


class OversizedHTTPTransport:
    def __call__(self, request: Any, timeout: float, max_response_bytes: int) -> tuple[int, dict[str, str], bytes]:
        return 200, {"content-type": "application/json"}, b"x" * (max_response_bytes + 1)


class FakePinnedResponse:
    status = 200
    headers = {"content-type": "application/json"}

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def read(self, size: int = -1) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class FakePinnedHTTPSConnection:
    instances: list["FakePinnedHTTPSConnection"] = []
    response_payload: dict[str, Any] = {}

    def __init__(self, address: str, host: str, port: int, *, timeout: float, context: Any) -> None:
        self.address = address
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context
        self.request_args: tuple[Any, ...] | None = None
        FakePinnedHTTPSConnection.instances.append(self)

    def request(self, method: str, path: str, *, body: bytes, headers: dict[str, str]) -> None:
        self.request_args = (method, path, body, headers)

    def getresponse(self) -> FakePinnedResponse:
        return FakePinnedResponse(FakePinnedHTTPSConnection.response_payload)

    def close(self) -> None:
        pass


@contextmanager
def patched_env(values: dict[str, str]):
    previous = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            os.environ[key] = value
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def chat_payload(content: dict[str, Any]) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": json.dumps(content)}}],
        "usage": {"total_tokens": 91, "prompt_tokens": 70, "completion_tokens": 21},
    }


class HTTPChatJudgeTests(unittest.TestCase):
    def test_http_chat_judge_builds_provider_neutral_request_and_parses_decision(self) -> None:
        transport = FakeHTTPTransport(chat_payload({"score": 0.82, "verdict": "pass", "reasoning": "Grounded.", "evidence": ["policy"]}))
        judge = HTTPChatJudge(
            settings=LLMJudgeSettings(enabled=True, base_url="https://judge.example.com/v1", api_key="secret", model="judge-model", allow_private_network=True),
            transport=transport,
        )
        example = DatasetExample(input={"question": "Can support disable SSO?"}, expected_output={"answer": "No."})

        decision = judge.judge(example=example, prediction={"answer": "No."}, rubric={"rubric": "Prefer policy-grounded answers."})

        request, timeout, max_response_bytes = transport.requests[0]
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request.full_url, "https://judge.example.com/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(timeout, 30.0)
        self.assertEqual(max_response_bytes, 65536)
        self.assertEqual(body["model"], "judge-model")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(decision.score, 0.82)
        self.assertEqual(decision.verdict, "pass")
        self.assertEqual(decision.metadata["model"], "judge-model")
        self.assertEqual(decision.metadata["tokens"]["total_tokens"], 91)
        self.assertNotIn("secret", json.dumps(decision.to_dict()))

    def test_http_chat_judge_rejects_invalid_provider_payloads(self) -> None:
        invalid_cases = [
            chat_payload({"score": 1.2, "verdict": "pass", "reasoning": "bad"}),
            chat_payload({"score": 0.5, "verdict": "maybe", "reasoning": "bad"}),
            {"choices": [{"message": {"content": "not-json"}}]},
        ]
        for payload in invalid_cases:
            with self.subTest(payload=payload):
                judge = HTTPChatJudge(
                    settings=LLMJudgeSettings(enabled=True, base_url="https://judge.example.com", api_key="secret", model="judge-model", allow_private_network=True),
                    transport=FakeHTTPTransport(payload),
                )
                with self.assertRaises(LLMJudgeConfigError):
                    judge.judge(example=DatasetExample(input={}, expected_output={}), prediction={})

    def test_http_chat_judge_blocks_private_networks_by_default(self) -> None:
        with self.assertRaises(LLMJudgeConfigError):
            HTTPChatJudge(settings=LLMJudgeSettings(enabled=True, base_url="http://127.0.0.1:11434/v1", api_key="x", model="m")).judge(
                example=DatasetExample(input={}, expected_output={}),
                prediction={},
            )

        judge = HTTPChatJudge(
            settings=LLMJudgeSettings(
                enabled=True,
                base_url="http://127.0.0.1:11434/v1",
                api_key="x",
                model="m",
                allow_private_network=True,
            ),
            transport=FakeHTTPTransport(chat_payload({"score": 0.7, "verdict": "pass", "reasoning": "ok"})),
        )
        self.assertEqual(judge.settings.base_url, "http://127.0.0.1:11434/v1")

    def test_constructor_does_not_resolve_dns_but_judge_does(self) -> None:
        judge = HTTPChatJudge(
            settings=LLMJudgeSettings(
                enabled=True,
                base_url="https://unresolvable.example.invalid/v1",
                api_key="x",
                model="m",
            ),
            transport=FakeHTTPTransport(chat_payload({"score": 0.7, "verdict": "pass", "reasoning": "ok"})),
        )

        with self.assertRaises(LLMJudgeConfigError):
            judge.judge(example=DatasetExample(input={}, expected_output={}), prediction={})

    def test_http_chat_judge_rejects_oversized_responses(self) -> None:
        judge = HTTPChatJudge(
            settings=LLMJudgeSettings(
                enabled=True,
                base_url="https://judge.example.com/v1",
                api_key="secret",
                model="judge-model",
                allow_private_network=True,
                max_response_bytes=32,
            ),
            transport=OversizedHTTPTransport(),
        )

        with self.assertRaises(LLMJudgeConfigError):
            judge.judge(example=DatasetExample(input={}, expected_output={}), prediction={})

    def test_http_chat_judge_pins_validated_public_ip_for_external_requests(self) -> None:
        FakePinnedHTTPSConnection.instances = []
        FakePinnedHTTPSConnection.response_payload = chat_payload({"score": 0.7, "verdict": "pass", "reasoning": "ok"})
        judge = HTTPChatJudge(
            settings=LLMJudgeSettings(
                enabled=True,
                base_url="https://judge.example.com/v1",
                api_key="secret",
                model="judge-model",
            )
        )

        with mock.patch.object(judges_module.socket, "getaddrinfo", return_value=[(judges_module.socket.AF_INET, judges_module.socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]):
            with mock.patch.object(judges_module, "_PinnedHTTPSConnection", FakePinnedHTTPSConnection):
                decision = judge.judge(example=DatasetExample(input={}, expected_output={}), prediction={})

        connection = FakePinnedHTTPSConnection.instances[0]
        self.assertEqual(decision.score, 0.7)
        self.assertEqual(connection.address, "93.184.216.34")
        self.assertEqual(connection.host, "judge.example.com")
        self.assertEqual(connection.port, 443)
        self.assertIsNotNone(connection.request_args)
        _, path, _, headers = connection.request_args
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Host"], "judge.example.com")

    def test_llm_judge_factory_requires_explicit_env_configuration(self) -> None:
        with patched_env(
            {
                "DELTAEVAL_LLM_JUDGE_ENABLED": "false",
                "DELTAEVAL_LLM_JUDGE_BASE_URL": "",
                "DELTAEVAL_LLM_JUDGE_API_KEY": "",
                "DELTAEVAL_LLM_JUDGE_MODEL": "",
            }
        ):
            with self.assertRaises(LLMJudgeConfigError):
                create_builtin_evaluator("llm_judge_score")

    def test_llm_judge_settings_reports_invalid_url_as_not_configured(self) -> None:
        settings = LLMJudgeSettings(enabled=True, base_url="not-a-url", api_key="secret", model="judge-model")

        status = settings.status()

        self.assertFalse(settings.configured)
        self.assertFalse(status["configured"])
        self.assertEqual(status["base_url_host"], "")
        self.assertEqual(status["configuration_error"], "DELTAEVAL_LLM_JUDGE_BASE_URL must be an absolute HTTP(S) URL.")

    def test_llm_judge_evaluator_details_do_not_persist_raw_prompt_or_response(self) -> None:
        transport = FakeHTTPTransport(chat_payload({"score": 0.9, "verdict": "pass", "reasoning": "Looks correct."}))
        evaluator = JudgeEvaluator(
            HTTPChatJudge(
                settings=LLMJudgeSettings(enabled=True, base_url="https://judge.example.com/v1", api_key="secret", model="judge-model", allow_private_network=True),
                transport=transport,
            ),
            metric_name="llm_judge_score",
        )
        run_spec = RunSpec(
            name="llm-judge-run",
            task=TaskSpec(name="qa", input_keys=("question",), output_keys=("answer",)),
            dataset_name="dataset",
            eval_spec=EvalSpec(evaluators=("llm_judge_score",), thresholds={"llm_judge_score": 0.65}),
        )

        metric = evaluator.evaluate(
            example=DatasetExample(input={"question": "Q"}, expected_output={"answer": "A"}),
            prediction={"answer": "A"},
            trace=[],
            run_spec=run_spec,
        )[0]

        serialized_details = json.dumps(metric.details)
        self.assertEqual(metric.metric_name, "llm_judge_score")
        self.assertEqual(metric.details["scoring_method"], "external_llm_judge_json")
        self.assertIn("provider_host", metric.details)
        self.assertNotIn("messages", serialized_details)
        self.assertNotIn("choices", serialized_details)
        self.assertNotIn("secret", serialized_details)

    def test_easy_api_can_run_with_injected_llm_judge_evaluator(self) -> None:
        project = DeltaEvalProject.memory()
        dataset = project.dataset("llm_judge_dataset", [{"input": "status?", "expected": "healthy"}])
        evaluator = JudgeEvaluator(
            HTTPChatJudge(
                settings=LLMJudgeSettings(enabled=True, base_url="https://judge.example.com/v1", api_key="secret", model="judge-model", allow_private_network=True),
                transport=FakeHTTPTransport(chat_payload({"score": 0.86, "verdict": "pass", "reasoning": "Matches expected."})),
            ),
            metric_name="llm_judge_score",
        )

        result = project.evaluate(
            "candidate",
            dataset,
            lambda payload: {"answer": "healthy"},
            evaluators=[evaluator],
            thresholds={"llm_judge_score": 0.65},
            release_gates=(),
        )

        self.assertTrue(result.passed)
        self.assertGreater(len(project.framework.app.list_judge_decisions(result.run_id, judge_name="http_chat_judge")), 0)


if __name__ == "__main__":
    unittest.main()

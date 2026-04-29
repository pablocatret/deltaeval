"""Built-in judge implementations."""

from __future__ import annotations

import ipaddress
import http.client
import json
import os
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, urlunparse

from deltaeval.capabilities.evaluators import _token_f1
from deltaeval.domain.ports import JudgePort
from deltaeval.domain.schemas import DatasetExample, JudgeDecision


DEFAULT_LLM_JUDGE_TIMEOUT_SECONDS = 30.0
DEFAULT_LLM_JUDGE_PROMPT_VERSION = "v1"
DEFAULT_LLM_JUDGE_MAX_INPUT_CHARS = 12000
DEFAULT_LLM_JUDGE_MAX_OUTPUT_TOKENS = 512
DEFAULT_LLM_JUDGE_MAX_RESPONSE_BYTES = 65536
MAX_REASONING_CHARS = 1200
MAX_EVIDENCE_ITEMS = 5
MAX_EVIDENCE_CHARS = 500
METADATA_HOSTS = {"169.254.169.254", "metadata.google.internal"}


class LLMJudgeConfigError(RuntimeError):
    """Raised when an external LLM judge is unavailable or returns invalid output."""


HTTPTransport = Callable[[urlrequest.Request, float, int], tuple[int, Mapping[str, str], bytes]]


@dataclass(frozen=True, slots=True)
class ResolvedEndpoint:
    scheme: str
    host: str
    port: int
    address: str | None


@dataclass(frozen=True, slots=True)
class LLMJudgeSettings:
    enabled: bool = False
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout_seconds: float = DEFAULT_LLM_JUDGE_TIMEOUT_SECONDS
    prompt_version: str = DEFAULT_LLM_JUDGE_PROMPT_VERSION
    allow_private_network: bool = False
    max_input_chars: int = DEFAULT_LLM_JUDGE_MAX_INPUT_CHARS
    max_output_tokens: int = DEFAULT_LLM_JUDGE_MAX_OUTPUT_TOKENS
    max_response_bytes: int = DEFAULT_LLM_JUDGE_MAX_RESPONSE_BYTES

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "LLMJudgeSettings":
        values = env or os.environ
        return cls(
            enabled=_get_bool(values, "DELTAEVAL_LLM_JUDGE_ENABLED", False),
            base_url=_get_string(values, "DELTAEVAL_LLM_JUDGE_BASE_URL", ""),
            api_key=_get_string(values, "DELTAEVAL_LLM_JUDGE_API_KEY", ""),
            model=_get_string(values, "DELTAEVAL_LLM_JUDGE_MODEL", ""),
            timeout_seconds=_get_float(values, "DELTAEVAL_LLM_JUDGE_TIMEOUT_SECONDS", DEFAULT_LLM_JUDGE_TIMEOUT_SECONDS),
            prompt_version=_get_string(values, "DELTAEVAL_LLM_JUDGE_PROMPT_VERSION", DEFAULT_LLM_JUDGE_PROMPT_VERSION),
            allow_private_network=_get_bool(values, "DELTAEVAL_LLM_JUDGE_ALLOW_PRIVATE_NETWORK", False),
            max_input_chars=_get_int(values, "DELTAEVAL_LLM_JUDGE_MAX_INPUT_CHARS", DEFAULT_LLM_JUDGE_MAX_INPUT_CHARS),
            max_output_tokens=_get_int(values, "DELTAEVAL_LLM_JUDGE_MAX_OUTPUT_TOKENS", DEFAULT_LLM_JUDGE_MAX_OUTPUT_TOKENS),
            max_response_bytes=_get_int(values, "DELTAEVAL_LLM_JUDGE_MAX_RESPONSE_BYTES", DEFAULT_LLM_JUDGE_MAX_RESPONSE_BYTES),
        )

    @property
    def configured(self) -> bool:
        if not (self.enabled and self.base_url and self.api_key and self.model):
            return False
        return self.configuration_error() is None

    def configuration_error(self) -> str | None:
        if not self.enabled:
            return None
        if not (self.base_url and self.api_key and self.model):
            return "DELTAEVAL_LLM_JUDGE_BASE_URL, DELTAEVAL_LLM_JUDGE_API_KEY, and DELTAEVAL_LLM_JUDGE_MODEL are required when LLM judge is enabled."
        try:
            _normalize_chat_endpoint(self, validate_network=False, require_configured_fields=False)
        except LLMJudgeConfigError as exc:
            return str(exc)
        return None

    def status(self) -> dict[str, Any]:
        parsed = urlparse(self.base_url) if self.base_url else None
        configuration_error = self.configuration_error()
        return {
            "status": "ok",
            "enabled": self.enabled,
            "configured": self.configured,
            "model": self.model if self.configured else "",
            "base_url_host": (parsed.hostname or "") if parsed and self.base_url else "",
            "private_network_allowed": self.allow_private_network,
            "prompt_version": self.prompt_version,
            "configuration_error": configuration_error,
        }


class HeuristicJudge(JudgePort):
    def __init__(self, name: str = "heuristic_judge") -> None:
        self.name = name

    def judge(self, *, example: DatasetExample, prediction: dict[str, object], rubric: dict[str, object] | None = None) -> JudgeDecision:
        expected = str(example.expected_output.get("answer", ""))
        answer = str(prediction.get("answer", ""))
        score = _token_f1(answer, expected)
        verdict = "pass" if score >= float((rubric or {}).get("minimum", 0.65)) else "fail"
        reasoning = "Answer overlaps sufficiently with the expected output." if verdict == "pass" else "Answer diverges from the expected output."
        return JudgeDecision(
            judge_name=self.name,
            score=score,
            verdict=verdict,
            reasoning=reasoning,
            evidence=[expected, answer],
        )


class HTTPChatJudge(JudgePort):
    """External LLM judge over provider-neutral chat completions."""

    name = "http_chat_judge"
    scoring_method = "external_llm_judge_json"
    limitations = "External LLM judge; non-deterministic, provider-dependent, and should be calibrated before release gating."

    def __init__(self, *, settings: LLMJudgeSettings, transport: HTTPTransport | None = None) -> None:
        self.settings = settings
        self.endpoint = _normalize_chat_endpoint(settings, validate_network=False)
        self.provider_host = urlparse(self.endpoint).hostname or ""
        self._custom_transport = transport is not None
        self.transport = transport or _urlopen_transport

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "HTTPChatJudge":
        settings = LLMJudgeSettings.from_env(env)
        if not settings.configured:
            raise LLMJudgeConfigError(
                "LLM judge is not configured. Set DELTAEVAL_LLM_JUDGE_ENABLED=true, "
                "DELTAEVAL_LLM_JUDGE_BASE_URL, DELTAEVAL_LLM_JUDGE_API_KEY, and DELTAEVAL_LLM_JUDGE_MODEL, "
                "or do not select llm_judge_score."
            )
        return cls(settings=settings)

    def judge(self, *, example: DatasetExample, prediction: dict[str, Any], rubric: dict[str, Any] | None = None) -> JudgeDecision:
        resolved_endpoint = _validate_endpoint_host(self.endpoint, allow_private_network=self.settings.allow_private_network)
        payload = self._request_payload(example, prediction, rubric or {})
        request = urlrequest.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self.settings.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        started = time.perf_counter()
        try:
            if self._custom_transport or self.settings.allow_private_network:
                status_code, headers, raw_body = self.transport(request, self.settings.timeout_seconds, self.settings.max_response_bytes)
            else:
                status_code, headers, raw_body = _pinned_http_transport(
                    request,
                    self.settings.timeout_seconds,
                    self.settings.max_response_bytes,
                    resolved_endpoint,
                )
        except (TimeoutError, OSError, HTTPError, URLError) as exc:
            raise LLMJudgeConfigError(f"LLM judge request failed: {exc}") from exc
        if len(raw_body) > self.settings.max_response_bytes:
            raise LLMJudgeConfigError("LLM judge provider response exceeds the configured size limit.")
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        if status_code < 200 or status_code >= 300:
            raise LLMJudgeConfigError(f"LLM judge provider returned HTTP {status_code}.")
        response = _parse_json(raw_body, "LLM judge provider response")
        content = _chat_content(response)
        decision_payload = _parse_json(content.encode("utf-8"), "LLM judge decision JSON")
        score = _validated_score(decision_payload.get("score"))
        verdict = _validated_verdict(decision_payload.get("verdict"))
        reasoning = _truncate(str(decision_payload.get("reasoning", "")).strip(), MAX_REASONING_CHARS)
        evidence = _validated_evidence(decision_payload.get("evidence", []))
        usage = response.get("usage", {}) if isinstance(response.get("usage", {}), dict) else {}
        return JudgeDecision(
            judge_name=self.name,
            score=score,
            verdict=verdict,
            reasoning=reasoning or "No reasoning provided by external judge.",
            evidence=evidence,
            metadata={
                "scoring_method": self.scoring_method,
                "limitations": self.limitations,
                "model": self.settings.model,
                "provider_host": self.provider_host,
                "prompt_version": self.settings.prompt_version,
                "latency_ms": latency_ms,
                "tokens": {
                    "prompt_tokens": _safe_int(usage.get("prompt_tokens")),
                    "completion_tokens": _safe_int(usage.get("completion_tokens")),
                    "total_tokens": _safe_int(usage.get("total_tokens")),
                },
                "private_network_allowed": self.settings.allow_private_network,
            },
        )

    def _request_payload(self, example: DatasetExample, prediction: dict[str, Any], rubric: dict[str, Any]) -> dict[str, Any]:
        prompt = _truncate(
            json.dumps(
                {
                    "task": "Evaluate whether the prediction satisfies the expected answer and rubric.",
                    "rubric": rubric,
                    "input": example.input,
                    "expected_output": example.expected_output,
                    "labels": example.labels,
                    "prediction": prediction,
                    "required_json": {"score": "float 0..1", "verdict": "pass|fail", "reasoning": "brief", "evidence": ["brief optional strings"]},
                },
                sort_keys=True,
                ensure_ascii=True,
            ),
            self.settings.max_input_chars,
        )
        return {
            "model": self.settings.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are an evaluation judge. Return only strict JSON with score, verdict, reasoning, and evidence. "
                        "Use score 1.0 for fully correct and grounded answers, 0.0 for unusable answers."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
            "max_tokens": self.settings.max_output_tokens,
            "response_format": {"type": "json_object"},
        }


def _urlopen_transport(request: urlrequest.Request, timeout: float, max_response_bytes: int) -> tuple[int, Mapping[str, str], bytes]:
    opener = urlrequest.build_opener(_NoRedirectHandler)
    with opener.open(request, timeout=timeout) as response:
        body = response.read(max_response_bytes + 1)
        if len(body) > max_response_bytes:
            raise LLMJudgeConfigError("LLM judge provider response exceeds the configured size limit.")
        return int(response.status), dict(response.headers.items()), body


def _pinned_http_transport(
    request: urlrequest.Request,
    timeout: float,
    max_response_bytes: int,
    resolved_endpoint: ResolvedEndpoint,
) -> tuple[int, Mapping[str, str], bytes]:
    if resolved_endpoint.address is None:
        raise LLMJudgeConfigError("LLM judge endpoint was not resolved to a public address.")
    parsed = urlparse(request.full_url)
    path = urlunparse(("", "", parsed.path or "/", "", parsed.query, ""))
    headers = dict(request.header_items())
    headers["Host"] = parsed.netloc
    body = request.data or b""
    if isinstance(body, str):
        body = body.encode("utf-8")
    if parsed.scheme == "https":
        connection: http.client.HTTPConnection = _PinnedHTTPSConnection(
            resolved_endpoint.address,
            resolved_endpoint.host,
            resolved_endpoint.port,
            timeout=timeout,
            context=ssl.create_default_context(),
        )
    else:
        connection = _PinnedHTTPConnection(resolved_endpoint.address, resolved_endpoint.host, resolved_endpoint.port, timeout=timeout)
    try:
        connection.request(request.get_method(), path, body=body, headers=headers)
        response = connection.getresponse()
        if 300 <= int(response.status) < 400:
            raise LLMJudgeConfigError("LLM judge redirects are not allowed.")
        response_body = response.read(max_response_bytes + 1)
        if len(response_body) > max_response_bytes:
            raise LLMJudgeConfigError("LLM judge provider response exceeds the configured size limit.")
        return int(response.status), dict(response.headers.items()), response_body
    finally:
        connection.close()


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, address: str, host: str, port: int, *, timeout: float) -> None:
        super().__init__(host=host, port=port, timeout=timeout)
        self._deltaeval_address = address

    def connect(self) -> None:
        self.sock = socket.create_connection(
            (self._deltaeval_address, self.port),
            self.timeout,
            getattr(self, "source_address", None),
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, address: str, host: str, port: int, *, timeout: float, context: ssl.SSLContext) -> None:
        super().__init__(host=host, port=port, timeout=timeout, context=context)
        self._deltaeval_address = address

    def connect(self) -> None:
        sock = socket.create_connection(
            (self._deltaeval_address, self.port),
            self.timeout,
            getattr(self, "source_address", None),
        )
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _NoRedirectHandler(urlrequest.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        raise LLMJudgeConfigError("LLM judge redirects are not allowed.")


def _normalize_chat_endpoint(settings: LLMJudgeSettings, *, validate_network: bool = True, require_configured_fields: bool = True) -> str:
    if require_configured_fields and not settings.configured:
        raise LLMJudgeConfigError(
            "LLM judge is not configured. Set DELTAEVAL_LLM_JUDGE_ENABLED=true, "
            "DELTAEVAL_LLM_JUDGE_BASE_URL, DELTAEVAL_LLM_JUDGE_API_KEY, and DELTAEVAL_LLM_JUDGE_MODEL."
        )
    if not settings.base_url:
        raise LLMJudgeConfigError("DELTAEVAL_LLM_JUDGE_BASE_URL is required.")
    parsed = urlparse(settings.base_url.strip())
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise LLMJudgeConfigError("DELTAEVAL_LLM_JUDGE_BASE_URL must be an absolute HTTP(S) URL.")
    if parsed.scheme != "https" and not settings.allow_private_network:
        raise LLMJudgeConfigError("LLM judge requires https unless DELTAEVAL_LLM_JUDGE_ALLOW_PRIVATE_NETWORK=true.")
    base_path = parsed.path.rstrip("/")
    path = base_path if base_path.endswith("/chat/completions") else f"{base_path}/chat/completions"
    endpoint = urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))
    if validate_network:
        _validate_endpoint_host(endpoint, allow_private_network=settings.allow_private_network)
    return endpoint


def _validate_endpoint_host(endpoint: str, *, allow_private_network: bool) -> ResolvedEndpoint:
    parsed = urlparse(endpoint)
    host = parsed.hostname
    if not host:
        raise LLMJudgeConfigError("LLM judge endpoint requires a host.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if allow_private_network:
        return ResolvedEndpoint(scheme=parsed.scheme, host=host, port=port, address=None)
    if host.lower() in METADATA_HOSTS:
        raise LLMJudgeConfigError("LLM judge endpoint points to a metadata service host.")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise LLMJudgeConfigError(f"Could not resolve LLM judge host: {host}.") from exc
    public_address = None
    for info in infos:
        address = info[4][0]
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise LLMJudgeConfigError("LLM judge endpoint resolves to a private or local network address.")
        if public_address is None:
            public_address = address
    if public_address is None:
        raise LLMJudgeConfigError(f"Could not resolve LLM judge host: {host}.")
    return ResolvedEndpoint(scheme=parsed.scheme, host=host, port=port, address=public_address)


def _parse_json(raw: bytes, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LLMJudgeConfigError(f"{label} must be valid JSON.") from exc
    if not isinstance(payload, dict):
        raise LLMJudgeConfigError(f"{label} must be a JSON object.")
    return payload


def _chat_content(response: dict[str, Any]) -> str:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMJudgeConfigError("LLM judge response must include choices.")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise LLMJudgeConfigError("LLM judge response must include message.content.")
    return content


def _validated_score(value: Any) -> float:
    try:
        score = float(value)
    except (TypeError, ValueError) as exc:
        raise LLMJudgeConfigError("LLM judge score must be a number between 0 and 1.") from exc
    if score < 0.0 or score > 1.0:
        raise LLMJudgeConfigError("LLM judge score must be between 0 and 1.")
    return score


def _validated_verdict(value: Any) -> str:
    verdict = str(value).strip().lower()
    if verdict not in {"pass", "fail"}:
        raise LLMJudgeConfigError("LLM judge verdict must be pass or fail.")
    return verdict


def _validated_evidence(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise LLMJudgeConfigError("LLM judge evidence must be a list.")
    return [_truncate(str(item), MAX_EVIDENCE_CHARS) for item in value[:MAX_EVIDENCE_ITEMS]]


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _get_string(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name, "").strip()
    return value or default


def _get_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    value = env.get(name)
    if value is None or not value.strip():
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value.")


def _get_float(env: Mapping[str, str], name: str, default: float) -> float:
    value = env.get(name, "").strip()
    if not value:
        return default
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number.") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be greater than zero.")
    return parsed


def _get_int(env: Mapping[str, str], name: str, default: int) -> int:
    value = env.get(name, "").strip()
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be greater than zero.")
    return parsed

"""Application-side observability helpers for production trace ingestion."""

from __future__ import annotations

import hashlib
import atexit
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Condition, Event, Thread
from typing import Any, Protocol
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin

from deltaeval.domain.base import serialize
from deltaeval.domain.schemas import AgentStateTransition, ProductionTraceIngest, RetrievalHit, ToolCall, TraceSpan
from deltaeval.services.app import ApplicationService

DEFAULT_HTTP_TRACE_MAX_RESPONSE_BYTES = 65536


def _now() -> datetime:
    return datetime.now(UTC)


def _stable_sample_value(seed: str, trace_id: str) -> float:
    digest = hashlib.sha256(f"{seed}:{trace_id}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / float(2**64 - 1)


@dataclass(frozen=True, slots=True)
class SamplingConfig:
    sample_rate: float = 1.0
    seed: str = "deltaeval"
    always_sample_errors: bool = True

    def __post_init__(self) -> None:
        if self.sample_rate < 0.0 or self.sample_rate > 1.0:
            raise ValueError("sample_rate must be between 0.0 and 1.0.")

    def should_sample(self, trace_id: str, *, has_error: bool = False) -> bool:
        if has_error and self.always_sample_errors:
            return True
        if self.sample_rate >= 1.0:
            return True
        if self.sample_rate <= 0.0:
            return False
        return _stable_sample_value(self.seed, trace_id) < self.sample_rate


@dataclass(frozen=True, slots=True)
class TraceContext:
    trace_id: str
    source: str
    environment: str = "prod"
    external_trace_id: str | None = None
    session_id: str | None = None
    request_id: str | None = None
    user_id: str | None = None
    model: str | None = None
    provider: str | None = None
    pipeline_version: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "external_trace_id": self.external_trace_id,
            "session_id": self.session_id,
            "request_id": self.request_id,
            "user_id": self.user_id,
            "model": self.model,
            "provider": self.provider,
            "pipeline_version": self.pipeline_version,
            **self.metadata,
        }


class TraceIngestClient(Protocol):
    def ingest_trace(self, ingest: ProductionTraceIngest) -> dict[str, Any]: ...

    def ingest_batch(self, ingests: list[ProductionTraceIngest]) -> list[dict[str, Any]]: ...


@dataclass(frozen=True, slots=True)
class RetryConfig:
    max_attempts: int = 3
    initial_backoff_seconds: float = 0.25
    max_backoff_seconds: float = 2.0
    retry_statuses: tuple[int, ...] = (408, 425, 429, 500, 502, 503, 504)

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1.")
        if self.initial_backoff_seconds < 0:
            raise ValueError("initial_backoff_seconds cannot be negative.")
        if self.max_backoff_seconds < 0:
            raise ValueError("max_backoff_seconds cannot be negative.")

    def backoff_for_attempt(self, attempt: int) -> float:
        return min(self.initial_backoff_seconds * (2 ** max(attempt - 1, 0)), self.max_backoff_seconds)


@dataclass(frozen=True, slots=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int | None = None
    cost: float | None = None

    def normalized_total(self) -> int:
        return self.total_tokens if self.total_tokens is not None else self.input_tokens + self.output_tokens


@dataclass(frozen=True, slots=True)
class CostRate:
    input_per_1k: float = 0.0
    output_per_1k: float = 0.0


class UsageNormalizer:
    def __init__(self, rates: dict[tuple[str, str], CostRate] | None = None) -> None:
        self.rates = rates or {}

    def normalize(self, *, provider: str | None, model: str | None, usage: TokenUsage) -> tuple[int, float]:
        total_tokens = usage.normalized_total()
        if usage.cost is not None:
            return total_tokens, usage.cost
        rate = self.rates.get((provider or "", model or "")) or self.rates.get((provider or "", "*"))
        if rate is None:
            return total_tokens, 0.0
        cost = (usage.input_tokens / 1000 * rate.input_per_1k) + (usage.output_tokens / 1000 * rate.output_per_1k)
        return total_tokens, cost

    @classmethod
    def from_flat_rates(cls, rates: dict[str, dict[str, float]]) -> "UsageNormalizer":
        parsed: dict[tuple[str, str], CostRate] = {}
        for key, value in rates.items():
            provider, _, model = key.partition(":")
            parsed[(provider, model or "*")] = CostRate(
                input_per_1k=float(value.get("input_per_1k", 0.0)),
                output_per_1k=float(value.get("output_per_1k", 0.0)),
            )
        return cls(parsed)


class LocalTraceIngestClient:
    def __init__(self, service_or_framework: Any, *, actor: str = "system") -> None:
        self.service = service_or_framework.app if hasattr(service_or_framework, "app") else service_or_framework
        if not isinstance(self.service, ApplicationService):
            raise TypeError("LocalTraceIngestClient expects DeltaEval or ApplicationService.")
        self.actor = actor

    def ingest_trace(self, ingest: ProductionTraceIngest) -> dict[str, Any]:
        return self.service.ingest_production_trace(ingest, actor=self.actor)

    def ingest_batch(self, ingests: list[ProductionTraceIngest]) -> list[dict[str, Any]]:
        return [self.ingest_trace(ingest) for ingest in ingests]


class HttpTraceIngestClient:
    def __init__(
        self,
        base_url: str,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 10.0,
        max_response_bytes: int = DEFAULT_HTTP_TRACE_MAX_RESPONSE_BYTES,
        retry_config: RetryConfig | None = None,
        sleep: Any = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes must be at least 1.")
        self.max_response_bytes = max_response_bytes
        self.retry_config = retry_config or RetryConfig()
        self._sleep = sleep

    def ingest_trace(self, ingest: ProductionTraceIngest) -> dict[str, Any]:
        payload = json.dumps(serialize(ingest), sort_keys=True).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urlrequest.Request(urljoin(self.base_url, "v1/traces/ingest"), data=payload, headers=headers, method="POST")
        last_error: Exception | None = None
        for attempt in range(1, self.retry_config.max_attempts + 1):
            try:
                with urlrequest.urlopen(req, timeout=self.timeout_seconds) as response:
                    return json.loads(_read_limited_response(response, self.max_response_bytes, "DeltaEval trace ingest response").decode("utf-8") or "{}")
            except HTTPError as exc:
                body = _read_limited_response(exc, self.max_response_bytes, "DeltaEval trace ingest error response").decode("utf-8", errors="replace")
                if exc.code not in self.retry_config.retry_statuses or attempt >= self.retry_config.max_attempts:
                    raise RuntimeError(f"DeltaEval trace ingest failed with HTTP {exc.code}: {body}") from exc
                last_error = exc
            except URLError as exc:
                if attempt >= self.retry_config.max_attempts:
                    raise RuntimeError(f"DeltaEval trace ingest failed: {exc}") from exc
                last_error = exc
            self._sleep(self.retry_config.backoff_for_attempt(attempt))
        raise RuntimeError(f"DeltaEval trace ingest failed: {last_error}")

    def ingest_batch(self, ingests: list[ProductionTraceIngest]) -> list[dict[str, Any]]:
        return [self.ingest_trace(ingest) for ingest in ingests]


def _read_limited_response(response: Any, max_response_bytes: int, label: str) -> bytes:
    body = response.read(max_response_bytes + 1)
    if len(body) > max_response_bytes:
        raise RuntimeError(f"{label} exceeds the configured size limit.")
    return body


class BufferedTraceIngestClient:
    def __init__(
        self,
        delegate: TraceIngestClient,
        *,
        batch_size: int = 20,
        flush_interval_seconds: float = 2.0,
        max_queue_size: int = 1000,
        background: bool = True,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1.")
        if max_queue_size < 1:
            raise ValueError("max_queue_size must be at least 1.")
        self.delegate = delegate
        self.batch_size = batch_size
        self.flush_interval_seconds = flush_interval_seconds
        self.max_queue_size = max_queue_size
        self._buffer: list[ProductionTraceIngest] = []
        self._condition = Condition()
        self._stop = Event()
        self._thread: Thread | None = None
        if background:
            self._thread = Thread(target=self._run, name="deltaeval-observability-flush", daemon=True)
            self._thread.start()
            atexit.register(self.close)

    def ingest_trace(self, ingest: ProductionTraceIngest) -> dict[str, Any]:
        with self._condition:
            if len(self._buffer) >= self.max_queue_size:
                raise RuntimeError("DeltaEval observability buffer is full.")
            self._buffer.append(ingest)
            queued = len(self._buffer)
            if queued >= self.batch_size:
                self._condition.notify()
        if self._thread is None and queued >= self.batch_size:
            self.flush()
        return {"queued": 1, "buffered": queued, "source": ingest.source}

    def ingest_batch(self, ingests: list[ProductionTraceIngest]) -> list[dict[str, Any]]:
        return [self.ingest_trace(ingest) for ingest in ingests]

    def flush(self) -> list[dict[str, Any]]:
        with self._condition:
            batch = self._drain_locked()
        if not batch:
            return []
        return self.delegate.ingest_batch(batch)

    def close(self) -> None:
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=max(self.flush_interval_seconds, 0.1) + 1.0)
        self.flush()

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._condition:
                self._condition.wait(timeout=self.flush_interval_seconds)
                batch = self._drain_locked() if self._buffer else []
            if batch:
                self.delegate.ingest_batch(batch)
        self.flush()

    def _drain_locked(self) -> list[ProductionTraceIngest]:
        batch = list(self._buffer)
        self._buffer = []
        return batch


@dataclass(slots=True)
class SpanRecorder:
    trace: "ObservabilityTrace"
    name: str
    kind: str = "step"
    parent_span_id: str | None = None
    input_payload: dict[str, Any] = field(default_factory=dict)
    output_payload: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    retrieval_hits: list[RetrievalHit] = field(default_factory=list)
    state_transitions: list[AgentStateTransition] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    cost: float = 0.0
    tokens: int = 0
    status: str = "completed"
    started_at: datetime = field(default_factory=_now)
    ended_at: datetime | None = None

    def __enter__(self) -> "SpanRecorder":
        self.started_at = _now()
        return self

    def __exit__(self, exc_type, exc, _tb) -> bool:
        if exc is not None:
            self.status = "failed"
            self.add_event("error", {"type": exc_type.__name__ if exc_type else "Exception", "message": str(exc)})
        self.finish()
        return False

    def set_output(self, payload: dict[str, Any]) -> None:
        self.output_payload = payload

    def set_usage(self, *, tokens: int = 0, cost: float = 0.0) -> None:
        self.tokens = tokens
        self.cost = cost

    def add_event(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        self.events.append({"type": event_type, "timestamp": _now().isoformat(), **(payload or {})})

    def add_tool_call(
        self,
        tool_name: str,
        *,
        arguments: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        latency_ms: float = 0.0,
        success: bool = True,
    ) -> None:
        self.tool_calls.append(
            ToolCall(tool_name=tool_name, arguments=arguments or {}, output=output or {}, latency_ms=latency_ms, success=success)
        )

    def add_retrieval_hit(
        self,
        *,
        document_id: str,
        chunk_id: str,
        text: str,
        score: float,
        rank: int,
        metadata_filters: dict[str, Any] | None = None,
        attributed: bool = False,
    ) -> None:
        self.retrieval_hits.append(
            RetrievalHit(
                document_id=document_id,
                chunk_id=chunk_id,
                text=text,
                score=score,
                rank=rank,
                metadata_filters=metadata_filters or {},
                attributed=attributed,
            )
        )

    def add_state_transition(
        self,
        from_state: str,
        to_state: str,
        *,
        action: str = "",
        reason: str = "",
        success: bool = True,
    ) -> None:
        self.state_transitions.append(
            AgentStateTransition(from_state=from_state, to_state=to_state, action=action, reason=reason, success=success)
        )

    def finish(self, *, ended_at: datetime | None = None) -> TraceSpan:
        if self.ended_at is not None:
            return self.trace._span_by_name[self.name]
        self.ended_at = ended_at or _now()
        span = TraceSpan(
            run_id=self.trace.context.trace_id,
            parent_span_id=self.parent_span_id,
            name=self.name,
            kind=self.kind,
            started_at=self.started_at,
            ended_at=self.ended_at,
            status=self.status,
            input_payload=self.input_payload,
            output_payload=self.output_payload,
            events=self.events,
            tool_calls=self.tool_calls,
            retrieval_hits=self.retrieval_hits,
            state_transitions=self.state_transitions,
            cost=self.cost,
            tokens=self.tokens,
            metadata={**self.trace.context.to_metadata(), **self.metadata},
        )
        self.trace.add_span(span)
        self.trace._span_by_name[self.name] = span
        return span


class ObservabilityTrace:
    def __init__(self, observer: "DeltaEvalObserver", context: TraceContext) -> None:
        self.observer = observer
        self.context = context
        self.spans: list[TraceSpan] = []
        self._span_by_name: dict[str, TraceSpan] = {}
        self._finished = False

    def span(
        self,
        name: str,
        *,
        kind: str = "step",
        parent_span_id: str | None = None,
        input_payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SpanRecorder:
        return SpanRecorder(
            trace=self,
            name=name,
            kind=kind,
            parent_span_id=parent_span_id,
            input_payload=input_payload or {},
            metadata=metadata or {},
        )

    def add_span(self, span: TraceSpan) -> None:
        self.spans.append(span)

    def record_model_call(
        self,
        *,
        name: str = "model",
        input_payload: dict[str, Any] | None = None,
        output_payload: dict[str, Any] | None = None,
        model: str | None = None,
        provider: str | None = None,
        tokens: int = 0,
        cost: float = 0.0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: float = 0.0,
    ) -> TraceSpan:
        started_at = _now()
        ended_at = started_at if latency_ms <= 0 else datetime.fromtimestamp(started_at.timestamp() + latency_ms / 1000, tz=UTC)
        resolved_model = model or self.context.model
        resolved_provider = provider or self.context.provider
        normalized_tokens, normalized_cost = self.observer.usage_normalizer.normalize(
            provider=resolved_provider,
            model=resolved_model,
            usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=tokens or None, cost=cost or None),
        )
        return SpanRecorder(
            trace=self,
            name=name,
            kind="model",
            input_payload=input_payload or {},
            output_payload=output_payload or {},
            metadata={
                "model": resolved_model,
                "provider": resolved_provider,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "usage_normalized": True,
            },
            cost=normalized_cost,
            tokens=normalized_tokens,
            started_at=started_at,
        ).finish(ended_at=ended_at)

    def finish(self, *, annotations: dict[str, Any] | None = None) -> ProductionTraceIngest | None:
        if self._finished:
            return None
        self._finished = True
        has_error = any(span.status not in {"completed", "ok", "success"} for span in self.spans)
        if not self.observer.sampling.should_sample(self.context.trace_id, has_error=has_error):
            return None
        return ProductionTraceIngest(
            source=self.context.source,
            environment=self.context.environment,
            trace=self.spans,
            annotations={**self.context.to_metadata(), **(annotations or {}), "sampled": True},
        )

    def ingest(self, *, annotations: dict[str, Any] | None = None) -> dict[str, Any]:
        ingest = self.finish(annotations=annotations)
        if ingest is None:
            return {"ingested": 0, "sampled": False, "source": self.context.source}
        return self.observer.client.ingest_trace(ingest)


class DeltaEvalObserver:
    def __init__(
        self,
        client: TraceIngestClient,
        *,
        source: str,
        environment: str = "prod",
        sampling: SamplingConfig | None = None,
        usage_normalizer: UsageNormalizer | None = None,
    ) -> None:
        self.client = client
        self.source = source
        self.environment = environment
        self.sampling = sampling or SamplingConfig()
        self.usage_normalizer = usage_normalizer or UsageNormalizer()

    @classmethod
    def for_service(
        cls,
        service_or_framework: Any,
        *,
        source: str,
        environment: str = "prod",
        actor: str = "system",
        sampling: SamplingConfig | None = None,
        usage_normalizer: UsageNormalizer | None = None,
        background_flush: bool = False,
        batch_size: int = 20,
        flush_interval_seconds: float = 2.0,
    ) -> "DeltaEvalObserver":
        client: TraceIngestClient = LocalTraceIngestClient(service_or_framework, actor=actor)
        if background_flush:
            client = BufferedTraceIngestClient(client, batch_size=batch_size, flush_interval_seconds=flush_interval_seconds)
        return cls(client, source=source, environment=environment, sampling=sampling, usage_normalizer=usage_normalizer)

    @classmethod
    def for_http(
        cls,
        base_url: str,
        *,
        source: str,
        environment: str = "prod",
        api_key: str | None = None,
        timeout_seconds: float = 10.0,
        max_response_bytes: int = DEFAULT_HTTP_TRACE_MAX_RESPONSE_BYTES,
        sampling: SamplingConfig | None = None,
        usage_normalizer: UsageNormalizer | None = None,
        retry_config: RetryConfig | None = None,
        sleep: Any = time.sleep,
        background_flush: bool = False,
        batch_size: int = 20,
        flush_interval_seconds: float = 2.0,
    ) -> "DeltaEvalObserver":
        client: TraceIngestClient = HttpTraceIngestClient(
            base_url,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_response_bytes=max_response_bytes,
            retry_config=retry_config,
            sleep=sleep,
        )
        if background_flush:
            client = BufferedTraceIngestClient(client, batch_size=batch_size, flush_interval_seconds=flush_interval_seconds)
        return cls(
            client,
            source=source,
            environment=environment,
            sampling=sampling,
            usage_normalizer=usage_normalizer,
        )

    def start_trace(
        self,
        *,
        trace_id: str | None = None,
        external_trace_id: str | None = None,
        session_id: str | None = None,
        request_id: str | None = None,
        user_id: str | None = None,
        model: str | None = None,
        provider: str | None = None,
        pipeline_version: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ObservabilityTrace:
        resolved_trace_id = trace_id or external_trace_id or f"trace_{time.time_ns()}"
        return ObservabilityTrace(
            self,
            TraceContext(
                trace_id=resolved_trace_id,
                source=self.source,
                environment=self.environment,
                external_trace_id=external_trace_id,
                session_id=session_id,
                request_id=request_id,
                user_id=user_id,
                model=model,
                provider=provider,
                pipeline_version=pipeline_version,
                metadata=metadata or {},
            ),
        )

    def ingest_batch(self, traces: list[ObservabilityTrace | ProductionTraceIngest]) -> list[dict[str, Any]]:
        ingests: list[ProductionTraceIngest] = []
        skipped = 0
        for trace in traces:
            if isinstance(trace, ProductionTraceIngest):
                ingests.append(trace)
                continue
            ingest = trace.finish()
            if ingest is None:
                skipped += 1
            else:
                ingests.append(ingest)
        results = self.client.ingest_batch(ingests) if ingests else []
        return [*results, *({"ingested": 0, "sampled": False, "source": self.source} for _ in range(skipped))]

    def flush(self) -> list[dict[str, Any]]:
        flush = getattr(self.client, "flush", None)
        if flush is None:
            return []
        return flush()

    def close(self) -> None:
        close = getattr(self.client, "close", None)
        if close is not None:
            close()

    def __enter__(self) -> "DeltaEvalObserver":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> bool:
        self.close()
        return False


class DeltaEvalASGIMiddleware:
    def __init__(
        self,
        app: Any,
        observer: DeltaEvalObserver,
        *,
        pipeline_version: str | None = None,
        trace_header: bytes = b"x-deltaeval-trace-id",
        session_header: bytes = b"x-deltaeval-session-id",
        request_header: bytes = b"x-request-id",
        user_header: bytes = b"x-deltaeval-user-id",
        exclude_paths: tuple[str, ...] = ("/health", "/ready", "/metrics"),
    ) -> None:
        self.app = app
        self.observer = observer
        self.pipeline_version = pipeline_version
        self.trace_header = trace_header.lower()
        self.session_header = session_header.lower()
        self.request_header = request_header.lower()
        self.user_header = user_header.lower()
        self.exclude_paths = exclude_paths

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or scope.get("path", "") in self.exclude_paths:
            await self.app(scope, receive, send)
            return

        headers = {key.decode("latin1").lower(): value.decode("latin1") for key, value in scope.get("headers", [])}
        method = scope.get("method", "GET")
        path = scope.get("path", "")
        trace = self.observer.start_trace(
            trace_id=headers.get(self.trace_header.decode("latin1")) or headers.get(self.request_header.decode("latin1")),
            external_trace_id=headers.get(self.trace_header.decode("latin1")),
            session_id=headers.get(self.session_header.decode("latin1")),
            request_id=headers.get(self.request_header.decode("latin1")),
            user_id=headers.get(self.user_header.decode("latin1")),
            pipeline_version=self.pipeline_version,
            metadata={"http.method": method, "http.path": path},
        )
        span = trace.span("http.request", kind="run", input_payload={"method": method, "path": path})
        recorder = span.__enter__()
        status_code: int | None = None

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 0))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
            recorder.status = "completed" if status_code is None or status_code < 500 else "failed"
            recorder.output_payload = {"status_code": status_code}
        except Exception as exc:
            recorder.status = "failed"
            recorder.output_payload = {"status_code": status_code}
            recorder.add_event("error", {"type": exc.__class__.__name__, "message": str(exc)})
            raise
        finally:
            recorder.finish()
            trace.ingest(annotations={"http.status_code": status_code, "instrumentation": "asgi"})

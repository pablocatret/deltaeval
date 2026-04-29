from __future__ import annotations

import asyncio
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from deltaeval.adapters.memory import (
    InMemoryArtifactStore,
    InMemoryAuditSink,
    InMemoryAuthzService,
    InMemoryDatasetStore,
    InMemoryFeedbackStore,
    InMemoryPolicyEngine,
    InMemoryRegistry,
    InMemoryRunStore,
    InMemoryTraceStore,
)
from urllib.error import HTTPError

from deltaeval.observability import (
    CostRate,
    DeltaEvalASGIMiddleware,
    DeltaEvalObserver,
    HttpTraceIngestClient,
    RetryConfig,
    SamplingConfig,
    UsageNormalizer,
)
from deltaeval.domain.schemas import ProductionTraceIngest, TraceSpan
import deltaeval.observability as observability
from deltaeval.runtime.engine import ExecutionEngine
from deltaeval.services.app import ApplicationService


def create_service() -> ApplicationService:
    return ApplicationService(
        engine=ExecutionEngine(
            run_store=InMemoryRunStore(),
            trace_store=InMemoryTraceStore(),
            dataset_store=InMemoryDatasetStore(),
            artifact_store=InMemoryArtifactStore(),
            feedback_store=InMemoryFeedbackStore(),
            policy_engine=InMemoryPolicyEngine(),
            authz_service=InMemoryAuthzService(),
            audit_sink=InMemoryAuditSink(),
        ),
        registry=InMemoryRegistry(),
    )


class ObservabilitySdkTests(unittest.TestCase):
    def test_sampling_config_is_deterministic_and_bounds_rate(self) -> None:
        zero = SamplingConfig(sample_rate=0.0, always_sample_errors=False)
        self.assertFalse(zero.should_sample("trace-a"))
        self.assertTrue(SamplingConfig(sample_rate=0.0).should_sample("trace-a", has_error=True))
        self.assertTrue(SamplingConfig(sample_rate=1.0).should_sample("trace-a"))

        half = SamplingConfig(sample_rate=0.5, seed="stable")
        self.assertEqual(half.should_sample("trace-a"), half.should_sample("trace-a"))
        with self.assertRaises(ValueError):
            SamplingConfig(sample_rate=1.5)

    def test_observer_records_correlated_trace_evidence_locally(self) -> None:
        service = create_service()
        observer = DeltaEvalObserver.for_service(service, source="checkout-api", actor="observer")
        trace = observer.start_trace(
            trace_id="trace_obs_1",
            external_trace_id="otel-1",
            session_id="session-1",
            request_id="request-1",
            user_id="user-1",
            model="gpt-eval",
            provider="openai",
            pipeline_version="2026.04",
            metadata={"route": "/checkout"},
        )
        with trace.span("agent-root", kind="run", input_payload={"question": "status?"}) as span:
            span.add_tool_call("search", arguments={"q": "status"}, output={"status": "healthy"}, latency_ms=12.5)
            span.add_retrieval_hit(document_id="doc-1", chunk_id="chunk-1", text="Service is healthy.", score=0.91, rank=1, attributed=True)
            span.add_state_transition("start", "search", action="tool:search", reason="Need evidence.")
            span.set_usage(tokens=120, cost=0.02)
            span.set_output({"answer": "healthy"})

        trace.record_model_call(
            name="answer-model",
            input_payload={"prompt": "status?"},
            output_payload={"answer": "healthy"},
            tokens=44,
            cost=0.01,
            latency_ms=25,
        )
        response = trace.ingest()
        self.assertEqual(response["ingested"], 2)

        spans = service.engine.trace_store.get_spans("trace_obs_1")
        self.assertEqual(len(spans), 2)
        root = spans[0]
        self.assertEqual(root.metadata["external_trace_id"], "otel-1")
        self.assertEqual(root.metadata["session_id"], "session-1")
        self.assertEqual(root.metadata["request_id"], "request-1")
        self.assertEqual(root.metadata["model"], "gpt-eval")
        self.assertEqual(root.metadata["provider"], "openai")
        self.assertEqual(root.metadata["pipeline_version"], "2026.04")
        self.assertEqual(root.metadata["route"], "/checkout")
        self.assertEqual(root.tokens, 120)
        self.assertEqual(root.tool_calls[0].tool_name, "search")
        self.assertEqual(root.retrieval_hits[0].chunk_id, "chunk-1")
        self.assertEqual(root.state_transitions[0].to_state, "search")
        self.assertEqual(spans[1].kind, "model")

    def test_observer_ingests_batches_and_reports_skipped_sampling(self) -> None:
        service = create_service()
        observer = DeltaEvalObserver.for_service(service, source="batch-api", sampling=SamplingConfig(sample_rate=1.0))
        first = observer.start_trace(trace_id="trace_batch_1")
        with first.span("root", kind="run"):
            pass
        second = observer.start_trace(trace_id="trace_batch_2")
        with second.span("root", kind="run"):
            pass

        responses = observer.ingest_batch([first, second])
        self.assertEqual([item["ingested"] for item in responses], [1, 1])
        self.assertEqual(len(service.engine.trace_store.get_spans("trace_batch_1")), 1)
        self.assertEqual(len(service.engine.trace_store.get_spans("trace_batch_2")), 1)

        skipped_observer = DeltaEvalObserver.for_service(
            service,
            source="batch-api",
            sampling=SamplingConfig(sample_rate=0.0, always_sample_errors=False),
        )
        skipped = skipped_observer.start_trace(trace_id="trace_skipped")
        with skipped.span("root", kind="run"):
            pass
        self.assertEqual(skipped_observer.ingest_batch([skipped])[0]["sampled"], False)
        self.assertEqual(service.engine.trace_store.get_spans("trace_skipped"), [])

    def test_usage_normalizer_computes_provider_model_costs(self) -> None:
        service = create_service()
        normalizer = UsageNormalizer({("openai", "gpt-eval"): CostRate(input_per_1k=0.01, output_per_1k=0.03)})
        observer = DeltaEvalObserver.for_service(service, source="usage-api", usage_normalizer=normalizer)
        trace = observer.start_trace(trace_id="trace_usage", model="gpt-eval", provider="openai")
        trace.record_model_call(
            name="judge",
            input_payload={"prompt": "Evaluate."},
            output_payload={"score": 0.8},
            input_tokens=1000,
            output_tokens=500,
        )
        trace.ingest()

        span = service.engine.trace_store.get_spans("trace_usage")[0]
        self.assertEqual(span.tokens, 1500)
        self.assertAlmostEqual(span.cost, 0.025)
        self.assertEqual(span.metadata["input_tokens"], 1000)
        self.assertEqual(span.metadata["output_tokens"], 500)

    def test_background_buffer_flushes_on_demand(self) -> None:
        service = create_service()
        observer = DeltaEvalObserver.for_service(
            service,
            source="buffered-api",
            background_flush=True,
            batch_size=10,
            flush_interval_seconds=60,
        )
        trace = observer.start_trace(trace_id="trace_buffered")
        with trace.span("root", kind="run"):
            pass
        queued = trace.ingest()
        self.assertEqual(queued["queued"], 1)
        self.assertEqual(service.engine.trace_store.get_spans("trace_buffered"), [])

        flushed = observer.flush()
        self.assertEqual(flushed[0]["ingested"], 1)
        self.assertEqual(len(service.engine.trace_store.get_spans("trace_buffered")), 1)
        observer.close()

    def test_http_ingest_retries_transient_errors(self) -> None:
        attempts = []

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, _exc_type, _exc, _tb):
                return False

            def read(self, _size=None):
                return b'{"ingested": 1}'

        def fake_urlopen(_request, timeout):
            attempts.append(timeout)
            if len(attempts) == 1:
                raise HTTPError("http://test", 503, "unavailable", hdrs=None, fp=None)
            return FakeResponse()

        original = observability.urlrequest.urlopen
        observability.urlrequest.urlopen = fake_urlopen
        try:
            client = HttpTraceIngestClient(
                "http://deltaeval.local",
                retry_config=RetryConfig(max_attempts=2, initial_backoff_seconds=0.0),
                sleep=lambda _seconds: None,
            )
            result = client.ingest_trace(
                ProductionTraceIngest(source="test", trace=[TraceSpan(run_id="trace_retry", name="root", kind="run")])
            )
        finally:
            observability.urlrequest.urlopen = original

        self.assertEqual(result["ingested"], 1)
        self.assertEqual(len(attempts), 2)

    def test_http_ingest_rejects_oversized_success_response(self) -> None:
        class OversizedResponse:
            def __enter__(self):
                return self

            def __exit__(self, _exc_type, _exc, _tb):
                return False

            def read(self, size=None):
                return b"x" * (size or 0)

        original = observability.urlrequest.urlopen
        observability.urlrequest.urlopen = lambda _request, timeout: OversizedResponse()
        try:
            client = HttpTraceIngestClient("http://deltaeval.local", max_response_bytes=8)
            with self.assertRaisesRegex(RuntimeError, "exceeds the configured size limit"):
                client.ingest_trace(ProductionTraceIngest(source="test", trace=[TraceSpan(run_id="trace_big", name="root", kind="run")]))
        finally:
            observability.urlrequest.urlopen = original

    def test_http_ingest_rejects_oversized_error_response(self) -> None:
        def fake_urlopen(_request, timeout):
            raise HTTPError("http://test", 400, "bad request", hdrs=None, fp=io.BytesIO(b"x" * 32))

        original = observability.urlrequest.urlopen
        observability.urlrequest.urlopen = fake_urlopen
        try:
            client = HttpTraceIngestClient("http://deltaeval.local", max_response_bytes=8)
            with self.assertRaisesRegex(RuntimeError, "exceeds the configured size limit"):
                client.ingest_trace(ProductionTraceIngest(source="test", trace=[TraceSpan(run_id="trace_big_error", name="root", kind="run")]))
        finally:
            observability.urlrequest.urlopen = original

    def test_asgi_middleware_records_http_request_trace(self) -> None:
        service = create_service()
        observer = DeltaEvalObserver.for_service(service, source="asgi-api")

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 201, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        middleware = DeltaEvalASGIMiddleware(app, observer, pipeline_version="v1")
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        asyncio.run(
            middleware(
                {
                    "type": "http",
                    "method": "POST",
                    "path": "/chat",
                    "headers": [
                        (b"x-request-id", b"req-1"),
                        (b"x-deltaeval-session-id", b"session-1"),
                        (b"x-deltaeval-user-id", b"user-1"),
                    ],
                },
                receive,
                send,
            )
        )

        self.assertEqual(sent[0]["status"], 201)
        spans = service.engine.trace_store.get_spans("req-1")
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].name, "http.request")
        self.assertEqual(spans[0].input_payload["method"], "POST")
        self.assertEqual(spans[0].output_payload["status_code"], 201)
        self.assertEqual(spans[0].metadata["session_id"], "session-1")
        self.assertEqual(spans[0].metadata["user_id"], "user-1")
        self.assertEqual(spans[0].metadata["pipeline_version"], "v1")


if __name__ == "__main__":
    unittest.main()

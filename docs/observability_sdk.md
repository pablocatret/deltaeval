# Observability SDK

DeltaEval exposes `DeltaEvalObserver` for application-side production trace instrumentation. It builds the canonical domain objects (`ProductionTraceIngest`, `TraceSpan`, `ToolCall`, `RetrievalHit`, and `AgentStateTransition`) instead of introducing a parallel telemetry format.

## Use Cases

- Correlate production traces with `trace_id`, `external_trace_id`, `session_id`, `request_id`, and `user_id`.
- Preserve model/provider/pipeline provenance for later evaluation and release analysis.
- Attach first-class RAG and agent evidence: retrieval hits, tool calls, state transitions, tokens, cost, latency, and events.
- Use deterministic sampling before ingesting to DeltaEval.
- Flush traces locally in embedded deployments or over HTTP to `/production-traces`.

## Local Ingest

```python
from deltaeval import DeltaEval, DeltaEvalObserver

framework = DeltaEval.create_sqlite(".testdata/deltaeval.db")
observer = DeltaEvalObserver.for_service(framework, source="checkout-api", actor="checkout-service")

trace = observer.start_trace(trace_id="trace-1", request_id="req-1", model="gpt-eval", provider="openai")
with trace.span("agent-root", kind="run", input_payload={"question": "status?"}) as span:
    span.add_tool_call("search", arguments={"q": "status"}, output={"status": "healthy"}, latency_ms=12)
    span.add_state_transition("start", "search", action="tool:search", reason="Need live status.")
    span.set_usage(tokens=120, cost=0.02)
    span.set_output({"answer": "healthy"})

trace.ingest()
```

## HTTP Ingest

```python
from deltaeval import DeltaEvalObserver

observer = DeltaEvalObserver.for_http(
    "http://localhost:8000",
    api_key="admin-key",
    source="checkout-api",
    environment="prod",
)
```

The HTTP client posts to `/production-traces` and uses `Authorization: Bearer <api_key>` when an API key is configured.

Remote ingestion retries transient HTTP/network failures by default. Override the policy when needed:

```python
from deltaeval import DeltaEvalObserver, RetryConfig

observer = DeltaEvalObserver.for_http(
    "http://localhost:8000",
    api_key="admin-key",
    source="checkout-api",
    retry_config=RetryConfig(max_attempts=5, initial_backoff_seconds=0.2, max_backoff_seconds=3),
)
```

## ASGI Middleware

Use `DeltaEvalASGIMiddleware` to capture request-level traces from FastAPI, Starlette, or any ASGI app.

```python
from deltaeval import DeltaEvalASGIMiddleware, DeltaEvalObserver

observer = DeltaEvalObserver.for_http(
    "http://localhost:8000",
    api_key="admin-key",
    source="checkout-api",
    background_flush=True,
)

app = DeltaEvalASGIMiddleware(app, observer, pipeline_version="2026.04")
```

The middleware records method, path, status code, duration, `x-request-id`, `x-deltaeval-trace-id`, `x-deltaeval-session-id`, and `x-deltaeval-user-id`. `/health`, `/ready`, and `/metrics` are excluded by default.

## Sampling, Batch Flush, And Background Flush

```python
from deltaeval import DeltaEvalObserver, SamplingConfig

observer = DeltaEvalObserver.for_http(
    "http://localhost:8000",
    api_key="admin-key",
    source="checkout-api",
    sampling=SamplingConfig(sample_rate=0.25, seed="prod-v1", always_sample_errors=True),
)

traces = [observer.start_trace(trace_id=f"trace-{idx}") for idx in range(10)]
observer.ingest_batch(traces)
```

Sampling is deterministic per `trace_id` and seed. Errors are sampled even when the rate would drop them unless `always_sample_errors=False`.

For production request paths, opt into buffered background flushing so request handlers do not block on ingestion:

```python
observer = DeltaEvalObserver.for_http(
    "http://localhost:8000",
    api_key="admin-key",
    source="checkout-api",
    background_flush=True,
    batch_size=20,
    flush_interval_seconds=2,
)

trace = observer.start_trace(trace_id="request-123")
# record spans...
trace.ingest()  # queues the trace
observer.flush()  # force flush during shutdown or tests
observer.close()
```

`DeltaEvalObserver` can also be used as a context manager; exiting the context closes and flushes buffered traces.

## Cost And Token Normalization

Pass a `UsageNormalizer` when provider/model rates are known. The SDK stores normalized total tokens and cost on model spans while preserving input/output token breakdown in metadata.

```python
from deltaeval import CostRate, DeltaEvalObserver, UsageNormalizer

normalizer = UsageNormalizer({
    ("openai", "gpt-eval"): CostRate(input_per_1k=0.01, output_per_1k=0.03),
})

observer = DeltaEvalObserver.for_http(
    "http://localhost:8000",
    api_key="admin-key",
    source="checkout-api",
    usage_normalizer=normalizer,
)

trace = observer.start_trace(trace_id="trace-usage", model="gpt-eval", provider="openai")
trace.record_model_call(
    name="judge",
    input_payload={"prompt": "Evaluate."},
    output_payload={"score": 0.8},
    input_tokens=1000,
    output_tokens=500,
)
trace.ingest()
```

from __future__ import annotations

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)

from src.schemas.models import ChatResponse

METRICS_REGISTRY = CollectorRegistry()

CHATBOT_REQUESTS_TOTAL = Counter(
    "chatbot_requests_total",
    "Total chatbot API requests partitioned by endpoint, pipeline path, language, and status.",
    labelnames=["endpoint", "pipeline_path", "language", "status"],
    registry=METRICS_REGISTRY,
)

CHATBOT_REQUEST_DURATION_SECONDS = Histogram(
    "chatbot_request_duration_seconds",
    "End-to-end chatbot request duration in seconds.",
    labelnames=["endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.5, 5.0, 10.0, 15.0, 30.0),
    registry=METRICS_REGISTRY,
)

CHATBOT_CACHE_HITS_TOTAL = Counter(
    "chatbot_cache_hits_total",
    "Total chatbot responses served from exact or semantic query cache.",
    registry=METRICS_REGISTRY,
)

CHATBOT_TOKENS_TOTAL = Counter(
    "chatbot_tokens_total",
    "Total LLM tokens consumed by token type (prompt or completion).",
    labelnames=["type"],
    registry=METRICS_REGISTRY,
)

CHATBOT_COST_USD_TOTAL = Counter(
    "chatbot_cost_usd_total",
    "Total estimated OpenRouter inference cost in USD.",
    registry=METRICS_REGISTRY,
)


def record_chat_metrics(response: ChatResponse, endpoint: str) -> None:
    """Record request count, latency, cache hit, token, and USD metrics for a chat response."""
    telemetry = response.telemetry
    CHATBOT_REQUESTS_TOTAL.labels(
        endpoint=endpoint,
        pipeline_path=telemetry.pipeline_path.value,
        language=response.language.value,
        status="ok",
    ).inc()
    CHATBOT_REQUEST_DURATION_SECONDS.labels(endpoint=endpoint).observe(telemetry.total_ms / 1000.0)
    if telemetry.cache_hit:
        CHATBOT_CACHE_HITS_TOTAL.inc()
    if telemetry.prompt_tokens > 0:
        CHATBOT_TOKENS_TOTAL.labels(type="prompt").inc(telemetry.prompt_tokens)
    if telemetry.completion_tokens > 0:
        CHATBOT_TOKENS_TOTAL.labels(type="completion").inc(telemetry.completion_tokens)
    if telemetry.estimated_cost_usd > 0.0:
        CHATBOT_COST_USD_TOTAL.inc(telemetry.estimated_cost_usd)


def record_chat_error(endpoint: str, *, duration_seconds: float = 0.0) -> None:
    """Record a failed chatbot request in Prometheus counters and duration histogram."""
    CHATBOT_REQUESTS_TOTAL.labels(
        endpoint=endpoint,
        pipeline_path="error",
        language="unknown",
        status="error",
    ).inc()
    if duration_seconds > 0.0:
        CHATBOT_REQUEST_DURATION_SECONDS.labels(endpoint=endpoint).observe(duration_seconds)


def render_metrics() -> tuple[bytes, str]:
    """Serialize the dedicated Prometheus registry to text exposition format."""
    return generate_latest(METRICS_REGISTRY), CONTENT_TYPE_LATEST

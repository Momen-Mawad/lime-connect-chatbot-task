from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Tracer

from src.config import Settings, get_settings
from src.schemas.models import TelemetryMetrics

_DDL_TELEMETRY = """
CREATE TABLE IF NOT EXISTS telemetry_events (
    request_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    pipeline_path TEXT NOT NULL,
    model TEXT NOT NULL,
    retrieval_ms REAL NOT NULL,
    rerank_ms REAL NOT NULL,
    llm_ms REAL NOT NULL,
    ttft_ms REAL NOT NULL,
    total_ms REAL NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    estimated_cost_usd REAL NOT NULL,
    cache_hit INTEGER NOT NULL,
    cache_similarity REAL
);
CREATE INDEX IF NOT EXISTS idx_telemetry_created_at
    ON telemetry_events(created_at);
"""

_TRACER_LOCK = threading.Lock()
_INITIALIZED_TRACER: Tracer | None = None


def get_tracer(settings: Settings | None = None) -> Tracer:
    """Return a configured OpenTelemetry tracer without requiring an external daemon."""
    global _INITIALIZED_TRACER
    if _INITIALIZED_TRACER is not None:
        return _INITIALIZED_TRACER

    with _TRACER_LOCK:
        if _INITIALIZED_TRACER is not None:
            return _INITIALIZED_TRACER

        cfg = settings or get_settings()
        provider = TracerProvider(
            resource=Resource.create({"service.name": "lime-connect-chatbot"})
        )
        endpoint = cfg.otel_exporter_otlp_endpoint.strip()
        if endpoint:
            exporter = OTLPSpanExporter(endpoint=endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _INITIALIZED_TRACER = trace.get_tracer("src.rag")
        return _INITIALIZED_TRACER


class TelemetryLogger:
    """SQLite-backed per-request telemetry logger."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.executescript(_DDL_TELEMETRY)
        self._conn.commit()

    def close(self) -> None:
        """Close the SQLite telemetry connection."""
        with self._lock:
            self._conn.close()

    def __enter__(self) -> TelemetryLogger:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def log(self, metrics: TelemetryMetrics) -> None:
        """Persist a single TelemetryMetrics record."""
        created_at = datetime.now(UTC).isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO telemetry_events (
                    request_id, created_at, pipeline_path, model,
                    retrieval_ms, rerank_ms, llm_ms, ttft_ms, total_ms,
                    prompt_tokens, completion_tokens, estimated_cost_usd,
                    cache_hit, cache_similarity
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metrics.request_id,
                    created_at,
                    metrics.pipeline_path.value,
                    metrics.model,
                    metrics.retrieval_ms,
                    metrics.rerank_ms,
                    metrics.llm_ms,
                    metrics.ttft_ms,
                    metrics.total_ms,
                    metrics.prompt_tokens,
                    metrics.completion_tokens,
                    metrics.estimated_cost_usd,
                    1 if metrics.cache_hit else 0,
                    metrics.cache_similarity,
                ),
            )

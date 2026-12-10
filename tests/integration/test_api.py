from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl, TypeAdapter

from src.api.auth import DEMO_AUTH_COOKIE_NAME
from src.api.main import create_app
from src.config import Settings
from src.rag.cache import QueryCache
from src.rag.engine import ChatbotEngine
from src.rag.llm_client import LLMResult
from src.rag.telemetry import TelemetryLogger
from src.retrieval.store import HybridIndexStore
from src.schemas.models import (
    ChatRequest,
    ChatResponse,
    ChatTurn,
    DocumentChunk,
    HealthResponse,
    LanguageCode,
    SearchQueries,
    SourceType,
)

_HTTP_URL = TypeAdapter(HttpUrl)


def _build_chunk(
    *,
    chunk_id: str,
    parent_id: str,
    url: str,
    title: str,
    text: str,
    language: LanguageCode,
) -> DocumentChunk:
    full_text = f"[Breadcrumb: {title}]\n\n{text}"
    return DocumentChunk(
        chunk_id=chunk_id,
        parent_id=parent_id,
        url=_HTTP_URL.validate_python(url),
        source=SourceType.DOCS,
        language=language,
        title=title,
        section_path=f"{title} > Chat > Advanced",
        text=full_text,
        parent_text=full_text + " Full documentation section context.",
        content_hash=hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
    )


class _StubOpenRouterClient:
    def embed(self, text: str) -> list[float]:
        lowered = text.lower()
        if "offline" in lowered or "texte" in lowered:
            return [0.0, 0.0, 1.0, 0.0]
        if "file" in lowered or "100 mb" in lowered:
            return [0.0, 1.0, 0.0, 0.0]
        return [1.0, 0.0, 0.0, 0.0]

    def generate_answer(
        self,
        question: str,
        context: str,
        language: LanguageCode,
        model: str | None = None,
    ) -> LLMResult:
        _ = (question, context, model)
        if language == LanguageCode.DE:
            return LLMResult(
                answer_markdown=(
                    "Sie können die Texte im Widget-Editor unter Kanäle > Website "
                    "im Bereich Wording (Text) > Offline-Modus ändern."
                ),
                citation_urls=["https://docs.lime-connect.com/de/widget-editor"],
                confidence=0.95,
                prompt_tokens=180,
                completion_tokens=45,
                llm_ms=42.0,
                ttft_ms=18.0,
                estimated_cost_usd=0.00004,
            )
        return LLMResult(
            answer_markdown=(
                "Use the **Live conversation timeout** setting in the Widget Editor "
                "(Dashboard > Channels > Website) under Chat > Advanced."
            ),
            citation_urls=["https://docs.lime-connect.com/en/widget-editor"],
            confidence=0.95,
            prompt_tokens=190,
            completion_tokens=48,
            llm_ms=40.0,
            ttft_ms=15.0,
            estimated_cost_usd=0.00005,
        )

    def rewrite_query(
        self,
        question: str,
        language: LanguageCode,
        history: Sequence[ChatTurn] = (),
    ) -> tuple[SearchQueries, int, int, float]:
        _ = (language, history)
        query = f"Lime Connect {question}"
        return SearchQueries(en=query, de=query), 15, 8, 0.00001

    def stream_answer(
        self,
        question: str,
        context: str,
        language: LanguageCode,
        model: str | None = None,
    ) -> Iterator[tuple[str, LLMResult | None]]:
        result = self.generate_answer(question, context, language, model=model)
        words = result.answer_markdown.split(" ")
        for idx, word in enumerate(words):
            chunk = word if idx == 0 else f" {word}"
            yield chunk, None
        yield (
            "",
            LLMResult(
                answer_markdown=result.answer_markdown,
                citation_urls=[],
                used_sources=(1,),
                confidence=0.85,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                llm_ms=result.llm_ms,
                ttft_ms=result.ttft_ms,
                estimated_cost_usd=result.estimated_cost_usd,
            ),
        )


@pytest.fixture()
def integration_env(
    tmp_path: Path,
) -> Iterator[tuple[ChatbotEngine, Settings]]:
    """Create a zero-network ChatbotEngine backed by real SQLite FTS5 + Qdrant Local."""
    index_dir = tmp_path / "data"
    store = HybridIndexStore(index_dir)
    chunks = [
        _build_chunk(
            chunk_id="chunk_en_timeout",
            parent_id="parent_en_timeout",
            url="https://docs.lime-connect.com/en/widget-editor",
            title="Widget Editor",
            text=(
                "Live conversation timeout closes an inactive chat after 10 minutes "
                "under Chat > Advanced."
            ),
            language=LanguageCode.EN,
        ),
        _build_chunk(
            chunk_id="chunk_en_files",
            parent_id="parent_en_files",
            url="https://faq.lime-connect.com/en/file-upload-limits",
            title="File Upload Limits",
            text=(
                "Customers can upload files up to 100 MB in chat; "
                "voice messages have no length limit."
            ),
            language=LanguageCode.EN,
        ),
        _build_chunk(
            chunk_id="chunk_de_offline",
            parent_id="parent_de_offline",
            url="https://docs.lime-connect.com/de/widget-editor",
            title="Widget-Editor",
            text="Im Bereich Wording (Text) > Offline-Modus ändern Sie die Chat-Texte.",
            language=LanguageCode.DE,
        ),
    ]
    vectors = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
    ]
    store.upsert_chunks(chunks, vectors)

    settings = Settings(
        openrouter_api_key="test-key",
        data_dir=index_dir,
        demo_access_password="",
        cookie_secret="",
    )
    engine = ChatbotEngine(
        settings=settings,
        store=store,
        llm_client=_StubOpenRouterClient(),  # type: ignore[arg-type]  # - zero-network test stub
        cache=QueryCache(tmp_path / "cache.db"),
        telemetry=TelemetryLogger(tmp_path / "telemetry.db"),
    )
    try:
        yield engine, settings
    finally:
        engine.close()


def _parse_sse_frames(body: str) -> list[tuple[str, dict[str, object]]]:
    frames: list[tuple[str, dict[str, object]]] = []
    for raw_block in body.strip().split("\n\n"):
        if not raw_block.strip():
            continue
        event_name = ""
        data_lines: list[str] = []
        for line in raw_block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if event_name and data_lines:
            parsed = json.loads("\n".join(data_lines))
            assert isinstance(parsed, dict)
            frames.append((event_name, parsed))
    return frames


def test_health_endpoint_reports_index_counts(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """GET /api/v1/health reports non-zero SQLite FTS5 and Qdrant chunk counts."""
    engine, settings = integration_env
    app = create_app(engine=engine, settings=settings)
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    health = HealthResponse.model_validate(resp.json())
    assert health.status == "ok"
    assert health.fts_chunk_count == 3
    assert health.vector_chunk_count == 3
    assert health.model == settings.chatbot_model


def test_auth_gate_blocks_unauthenticated_chat_and_sets_cookie(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """DEMO_ACCESS_PASSWORD blocks unauthenticated chat and issues HttpOnly cookie."""
    engine, base_settings = integration_env
    secured_settings = base_settings.model_copy(
        update={
            "demo_access_password": "lime-demo-secret-password",
            "cookie_secret": "hmac-test-secret-key",
        }
    )
    app = create_app(engine=engine, settings=secured_settings)

    with TestClient(app) as client:
        status_before = client.get("/api/v1/auth/status")
        assert status_before.status_code == 200
        assert status_before.json() == {"auth_required": True, "authenticated": False}

        blocked = client.post(
            "/api/v1/chat",
            json={"question": "How do I set live conversation timeout?"},
        )
        assert blocked.status_code == 401

        wrong_pw = client.post(
            "/api/v1/auth/verify",
            json={"password": "wrong-password"},
        )
        assert wrong_pw.status_code == 401

        verified = client.post(
            "/api/v1/auth/verify",
            json={"password": "lime-demo-secret-password"},
        )
        assert verified.status_code == 200
        assert verified.json() == {"auth_required": True, "authenticated": True}
        set_cookie = verified.headers.get("set-cookie", "")
        assert DEMO_AUTH_COOKIE_NAME in set_cookie
        assert "httponly" in set_cookie.lower()

        status_after = client.get("/api/v1/auth/status")
        assert status_after.status_code == 200
        assert status_after.json() == {"auth_required": True, "authenticated": True}

        authed_chat = client.post(
            "/api/v1/chat",
            json={"question": "How do I set live conversation timeout?"},
        )
        assert authed_chat.status_code == 200

    with TestClient(app) as header_client:
        header_chat = header_client.post(
            "/api/v1/chat",
            headers={"X-Demo-Password": "lime-demo-secret-password"},
            json={"question": "How do I set live conversation timeout?"},
        )
        assert header_chat.status_code == 200


def test_chat_endpoint_returns_answer_citations_and_telemetry(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """POST /api/v1/chat returns validated ChatResponse, citations, and X-Request-ID."""
    engine, settings = integration_env
    app = create_app(engine=engine, settings=settings)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/chat",
            headers={"X-Request-ID": "req-integration-001"},
            json={"question": "How do I set live conversation timeout?"},
        )

    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID") == "req-integration-001"
    parsed = ChatResponse.model_validate(resp.json())
    assert "Live conversation timeout" in parsed.answer
    assert parsed.language == LanguageCode.EN
    assert len(parsed.citations) == 1
    assert str(parsed.citations[0].url) == "https://docs.lime-connect.com/en/widget-editor"
    assert parsed.telemetry.total_ms >= 0.0


def test_chat_endpoint_rejects_invalid_payload_422(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """Empty, whitespace-only, single-char, and oversized payloads return 422."""
    engine, settings = integration_env
    app = create_app(engine=engine, settings=settings)
    with TestClient(app) as client:
        for payload in (
            {"question": ""},
            {"question": "   "},
            {"question": "x"},
            {"question": "a" * 2001},
            {},
        ):
            resp = client.post("/api/v1/chat", json=payload)
            assert resp.status_code == 422


def test_chat_idempotency_key_returns_consistent_response(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """Repeated POST /api/v1/chat with same Idempotency-Key avoids re-invoking engine."""
    engine, settings = integration_env

    class _CountingEngineProxy:
        def __init__(self, inner: ChatbotEngine) -> None:
            self._inner = inner
            self.ask_calls = 0

        def ask(self, request: ChatRequest) -> ChatResponse:
            self.ask_calls += 1
            return self._inner.ask(request)

    proxy = _CountingEngineProxy(engine)
    app = create_app(engine=proxy, settings=settings)

    with TestClient(app) as client:
        first = client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "idem-check-42"},
            json={
                "question": "How do I set live conversation timeout?",
                "bypass_cache": True,
            },
        )
        second = client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "idem-check-42"},
            json={
                "question": "How do I set live conversation timeout?",
                "bypass_cache": True,
            },
        )

    assert first.status_code == 200
    assert second.status_code == 200
    assert proxy.ask_calls == 1
    assert first.json() == second.json()


def test_chat_stream_endpoint_emits_sse_events(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """POST /api/v1/chat/stream emits token, citations, and done SSE events."""
    engine, settings = integration_env
    app = create_app(engine=engine, settings=settings)

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/chat/stream",
            json={"question": "How do I set live conversation timeout?"},
        )

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    frames = _parse_sse_frames(resp.text)

    token_frames = [data for ev, data in frames if ev == "token"]
    citation_frames = [data for ev, data in frames if ev == "citations"]
    done_frames = [data for ev, data in frames if ev == "done"]

    assert len(token_frames) >= 1
    assert len(citation_frames) == 1
    assert len(done_frames) == 1

    done_response = ChatResponse.model_validate(done_frames[0])
    reconstructed = "".join(str(frame["token"]) for frame in token_frames)
    assert reconstructed == done_response.answer
    assert len(done_response.citations) >= 1
    assert str(done_response.citations[0].url) == "https://docs.lime-connect.com/en/widget-editor"


def test_metrics_endpoint_exposes_prometheus_format(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """GET /metrics returns Prometheus exposition metrics including counters and histograms."""
    engine, settings = integration_env
    app = create_app(engine=engine, settings=settings)

    with TestClient(app) as client:
        chat_resp = client.post(
            "/api/v1/chat",
            json={"question": "How do I set live conversation timeout?"},
        )
        assert chat_resp.status_code == 200
        metrics_resp = client.get("/metrics")

    assert metrics_resp.status_code == 200
    assert "text/plain" in metrics_resp.headers["content-type"]
    body = metrics_resp.text
    assert "chatbot_requests_total" in body
    assert "chatbot_request_duration_seconds_bucket" in body
    assert "chatbot_tokens_total" in body
    assert "chatbot_cost_usd_total" in body


def test_metrics_endpoint_requires_auth_when_password_configured(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """GET /metrics returns 401 when demo_access_password is set and request is unauthenticated."""
    engine, base_settings = integration_env
    secured_settings = base_settings.model_copy(
        update={
            "demo_access_password": "lime-demo-secret-password",
            "cookie_secret": "hmac-test-secret-key",
        }
    )
    app = create_app(engine=engine, settings=secured_settings)

    with TestClient(app) as client:
        unauth = client.get("/metrics")
        assert unauth.status_code == 401

        authed = client.get(
            "/metrics",
            headers={"X-Demo-Password": "lime-demo-secret-password"},
        )
        assert authed.status_code == 200
        assert "chatbot_requests_total" in authed.text


def test_chat_idempotency_key_rejects_oversized_and_payload_mismatch(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """Idempotency-Key enforces <=128 char limit and returns 409 on payload mismatch."""
    engine, settings = integration_env
    app = create_app(engine=engine, settings=settings)

    with TestClient(app) as client:
        too_long = client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "k" * 129},
            json={"question": "How do I set live conversation timeout?"},
        )
        assert too_long.status_code == 400

        first = client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "idem-conflict-1"},
            json={"question": "How do I set live conversation timeout?"},
        )
        assert first.status_code == 200

        conflict = client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "idem-conflict-1"},
            json={"question": "How big can uploaded files be in chat?"},
        )
        assert conflict.status_code == 409


def test_chat_stream_falls_back_to_ask_for_mock_engines(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """POST /api/v1/chat/stream falls back cleanly when engine only implements ask()."""
    engine, settings = integration_env

    class _AskOnlyEngine:
        def ask(self, request: ChatRequest) -> ChatResponse:
            return engine.ask(request)

    app = create_app(engine=_AskOnlyEngine(), settings=settings)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/chat/stream",
            json={"question": "How do I set live conversation timeout?"},
        )

    assert resp.status_code == 200
    frames = _parse_sse_frames(resp.text)
    done_frames = [data for ev, data in frames if ev == "done"]
    assert len(done_frames) == 1
    done_response = ChatResponse.model_validate(done_frames[0])
    reconstructed = "".join(str(data["token"]) for ev, data in frames if ev == "token")
    assert reconstructed == done_response.answer


def test_auth_verify_has_stricter_rate_limit_and_ignores_spoofed_xff(
    integration_env: tuple[ChatbotEngine, Settings],
) -> None:
    """POST /api/v1/auth/verify enforces 10 req/min limit and ignores X-Forwarded-For spoofing."""
    engine, base_settings = integration_env
    secured_settings = base_settings.model_copy(
        update={
            "demo_access_password": "lime-demo-secret-password",
            "cookie_secret": "hmac-test-secret-key",
        }
    )
    app = create_app(engine=engine, settings=secured_settings)

    with TestClient(app) as client:
        for idx in range(10):
            resp = client.post(
                "/api/v1/auth/verify",
                headers={
                    "X-Forwarded-For": f"203.0.113.{idx}",
                    "X-Real-IP": "198.51.100.25",
                },
                json={"password": "wrong-password"},
            )
            assert resp.status_code == 401

        rate_limited = client.post(
            "/api/v1/auth/verify",
            headers={
                "X-Forwarded-For": "203.0.113.99",
                "X-Real-IP": "198.51.100.25",
            },
            json={"password": "wrong-password"},
        )
        assert rate_limited.status_code == 429
        assert "Retry-After" in rate_limited.headers


def test_app_lifespan_initializes_and_closes_default_engine(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """ASGI lifespan creates default engine on startup and closes it on shutdown."""
    closed = False

    class _ManagedEngine:
        def ask(self, request: ChatRequest) -> ChatResponse:
            _ = request
            raise NotImplementedError

        def close(self) -> None:
            nonlocal closed
            closed = True

    managed = _ManagedEngine()
    monkeypatch.setattr("src.api.main.get_default_engine", lambda settings: managed)
    app = create_app(settings=Settings(data_dir=tmp_path))

    assert not hasattr(app.state, "engine")
    with TestClient(app):
        assert app.state.engine is managed
        assert not closed
    assert closed

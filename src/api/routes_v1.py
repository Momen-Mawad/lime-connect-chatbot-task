from __future__ import annotations

import asyncio
import hashlib
import hmac
import inspect
import json
import logging
import re
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Header, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse

from src.api.auth import (
    create_auth_token,
    get_request_settings,
    is_authenticated,
    set_auth_cookie,
    verify_password,
)
from src.api.dependencies import AuthDep, AuthRateLimitDep, EngineDep, RateLimitDep, SettingsDep
from src.api.metrics import record_chat_error, record_chat_metrics
from src.config import Settings, resolve_index_dir
from src.retrieval.store import HybridIndexStore
from src.schemas.models import (
    AuthStatusResponse,
    AuthVerifyRequest,
    ChatbotEngineProtocol,
    ChatRequest,
    ChatResponse,
    HealthResponse,
)

logger = logging.getLogger(__name__)

_TOKEN_CHUNK_RE = re.compile(r"\S+\s*|\n")


_MAX_IDEMPOTENCY_KEY_LENGTH = 128


class IdempotencyConflictError(Exception):
    """Raised when an Idempotency-Key is reused with a different request payload."""


class IdempotencyCache:
    """Thread-safe in-memory TTL cache for idempotent POST /chat retries."""

    def __init__(self, ttl_seconds: float = 600.0, max_entries: int = 1024) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._entries: dict[str, tuple[float, str, ChatResponse]] = {}
        self._lock = threading.Lock()

    def _prune_expired(self, now: float) -> None:
        expired = [k for k, (ts, _, _) in self._entries.items() if now - ts > self.ttl_seconds]
        for key in expired:
            del self._entries[key]

    def get(self, key: str, request_hash: str) -> ChatResponse | None:
        """Return a non-expired cached response for key, raising on payload mismatch."""
        now = time.monotonic()
        with self._lock:
            self._prune_expired(now)
            item = self._entries.get(key)
            if item is None:
                return None
            _, stored_hash, cached_response = item
            if not hmac.compare_digest(stored_hash, request_hash):
                raise IdempotencyConflictError(
                    "Idempotency-Key was already used with a different request payload."
                )
            return cached_response

    def set(self, key: str, request_hash: str, response: ChatResponse) -> None:
        """Store a (request_hash, response) pair under key with TTL eviction."""
        now = time.monotonic()
        with self._lock:
            self._prune_expired(now)
            if len(self._entries) >= self.max_entries and key not in self._entries:
                oldest_key = min(self._entries, key=lambda k: self._entries[k][0])
                del self._entries[oldest_key]
            self._entries[key] = (now, request_hash, response)


def _hash_chat_request(payload: ChatRequest) -> str:
    return hashlib.sha256(payload.model_dump_json().encode("utf-8")).hexdigest()


_DEFAULT_IDEMPOTENCY_CACHE = IdempotencyCache()


def _get_idempotency_cache(request: Request) -> IdempotencyCache:
    cached_obj: object = getattr(request.app.state, "idempotency_cache", None)
    if isinstance(cached_obj, IdempotencyCache):
        return cached_obj
    return _DEFAULT_IDEMPOTENCY_CACHE


async def _invoke_engine_ask(
    engine: ChatbotEngineProtocol,
    payload: ChatRequest,
) -> ChatResponse:
    """Invoke engine.ask safely, offloading synchronous engines to a worker thread."""
    if inspect.iscoroutinefunction(engine.ask):
        response: object = await engine.ask(payload)
        if not isinstance(response, ChatResponse):
            raise TypeError("Engine ask() returned unexpected response type.")
        return response
    result: object = await asyncio.to_thread(engine.ask, payload)
    if inspect.isawaitable(result):
        awaited: object = await result
        if not isinstance(awaited, ChatResponse):
            raise TypeError("Engine ask() returned unexpected response type.")
        return awaited
    if not isinstance(result, ChatResponse):
        raise TypeError("Engine ask() returned unexpected response type.")
    return result


def _extract_engine_counts(engine: object) -> tuple[int, int] | None:
    health_counts = getattr(engine, "health_counts", None)
    if callable(health_counts):
        counts = health_counts()
        if isinstance(counts, tuple) and len(counts) == 2:
            return int(counts[0]), int(counts[1])

    for attr_name in ("store", "_store"):
        store = getattr(engine, attr_name, None)
        count_fn = getattr(store, "count", None)
        if callable(count_fn):
            counts = count_fn()
            if isinstance(counts, tuple) and len(counts) == 2:
                return int(counts[0]), int(counts[1])
    return None


def _resolve_index_counts(request: Request, settings: Settings) -> tuple[int, int]:
    engine: object = getattr(request.app.state, "engine", None)
    if engine is not None:
        engine_counts = _extract_engine_counts(engine)
        if engine_counts is not None:
            return engine_counts

    index_dir = resolve_index_dir(settings.data_dir)
    if not (index_dir / "fts.sqlite").exists():
        return 0, 0

    try:
        with HybridIndexStore(index_dir, reranker_model=settings.reranker_model) as store:
            return store.count()
    except Exception:  # noqa: BLE001 - readiness probe degrades instead of raising 500
        logger.warning("Readiness probe failed to inspect index counts", exc_info=True)
        return 0, 0


def _format_sse(event: str, payload: object) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _tokenize_for_stream(text: str) -> list[str]:
    tokens = _TOKEN_CHUNK_RE.findall(text)
    return tokens if tokens else [text]


def _enqueue_stream_item(
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue[dict[str, object] | BaseException | None],
    item: dict[str, object] | BaseException | None,
) -> None:
    try:
        if not loop.is_closed():
            loop.call_soon_threadsafe(queue.put_nowait, item)
    except RuntimeError:
        return


def _pump_ask_stream(
    ask_stream_fn: Callable[[ChatRequest], Iterator[dict[str, object]]],
    payload: ChatRequest,
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue[dict[str, object] | BaseException | None],
    stop_event: threading.Event,
) -> None:
    try:
        for raw_event in ask_stream_fn(payload):
            if stop_event.is_set():
                break
            _enqueue_stream_item(loop, queue, raw_event)
    except BaseException as exc:  # noqa: BLE001 - forward worker exceptions to SSE stream
        _enqueue_stream_item(loop, queue, exc)
    finally:
        _enqueue_stream_item(loop, queue, None)


async def _iter_ask_stream(
    ask_stream_fn: Callable[[ChatRequest], Iterator[dict[str, object]]],
    payload: ChatRequest,
) -> AsyncIterator[tuple[str, object]]:
    """Bridge a synchronous engine.ask_stream iterator to async SSE via queue + worker thread."""
    queue: asyncio.Queue[dict[str, object] | BaseException | None] = asyncio.Queue()
    loop = asyncio.get_running_loop()
    stop_event = threading.Event()
    worker = threading.Thread(
        target=_pump_ask_stream,
        args=(ask_stream_fn, payload, loop, queue, stop_event),
        name="sse-engine-stream",
        daemon=True,
    )
    worker.start()

    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, BaseException):
                raise item
            event_name = item.get("event")
            if isinstance(event_name, str) and "data" in item:
                yield event_name, item["data"]
    finally:
        stop_event.set()


async def _stream_via_ask_stream(
    ask_stream_fn: Callable[[ChatRequest], Iterator[dict[str, object]]],
    payload: ChatRequest,
    started: float,
) -> AsyncIterator[str]:
    done_recorded = False
    async for event_name, event_data in _iter_ask_stream(ask_stream_fn, payload):
        if event_name == "citations" and not payload.include_citations:
            continue
        yield _format_sse(event_name, event_data)
        if event_name == "done" and isinstance(event_data, dict):
            done_response = ChatResponse.model_validate(event_data)
            record_chat_metrics(done_response, endpoint="/chat/stream")
            done_recorded = True
    if not done_recorded:
        record_chat_error("/chat/stream", duration_seconds=time.perf_counter() - started)


async def _stream_via_ask_fallback(
    engine: ChatbotEngineProtocol,
    payload: ChatRequest,
) -> AsyncIterator[str]:
    chat_response = await _invoke_engine_ask(engine, payload)
    for token in _tokenize_for_stream(chat_response.answer):
        yield _format_sse("token", {"token": token})

    if payload.include_citations and chat_response.citations:
        citations_payload = [
            citation.model_dump(mode="json") for citation in chat_response.citations
        ]
        yield _format_sse("citations", {"citations": citations_payload})

    yield _format_sse("done", chat_response.model_dump(mode="json"))
    record_chat_metrics(chat_response, endpoint="/chat/stream")


router = APIRouter(tags=["v1"])


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    operation_id="get_health",
)
async def get_health(request: Request, settings: SettingsDep) -> HealthResponse:
    """Public readiness probe verifying embedded SQLite FTS5 and Qdrant index status."""
    fts_count, vector_count = await asyncio.to_thread(_resolve_index_counts, request, settings)
    probe_status: Literal["ok", "degraded"] = (
        "ok" if (fts_count > 0 and vector_count > 0) else "degraded"
    )
    app_version = str(getattr(request.app, "version", "0.1.0"))
    return HealthResponse(
        status=probe_status,
        fts_chunk_count=fts_count,
        vector_chunk_count=vector_count,
        model=settings.chatbot_model,
        version=app_version,
    )


@router.get(
    "/auth/status",
    response_model=AuthStatusResponse,
    status_code=status.HTTP_200_OK,
    operation_id="get_auth_status",
)
async def get_auth_status(request: Request, settings: SettingsDep) -> AuthStatusResponse:
    """Report whether the optional demo passphrase gate is enabled and satisfied."""
    return AuthStatusResponse(
        auth_required=bool(settings.demo_access_password),
        authenticated=is_authenticated(request, settings),
    )


@router.post(
    "/auth/verify",
    response_model=AuthStatusResponse,
    status_code=status.HTTP_200_OK,
    operation_id="verify_passphrase",
    responses={status.HTTP_401_UNAUTHORIZED: {"description": "Invalid passphrase"}},
)
async def verify_passphrase(
    payload: AuthVerifyRequest,
    request: Request,
    response: Response,
    _rate_limit: AuthRateLimitDep,
) -> AuthStatusResponse:
    """Verify demo passphrase and set a 30-day HttpOnly HMAC-signed session cookie."""
    settings = get_request_settings(request)
    if not settings.demo_access_password:
        return AuthStatusResponse(auth_required=False, authenticated=True)

    if not verify_password(payload.password, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid passphrase.",
        )

    token = create_auth_token(settings)
    set_auth_cookie(response, request, token)
    return AuthStatusResponse(auth_required=True, authenticated=True)


@router.post(
    "/chat",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    operation_id="create_chat_completion",
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Invalid Idempotency-Key header"},
        status.HTTP_401_UNAUTHORIZED: {"description": "Authentication required"},
        status.HTTP_409_CONFLICT: {
            "description": "Idempotency-Key reused with different request payload"
        },
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Rate limit exceeded"},
        status.HTTP_502_BAD_GATEWAY: {"description": "Upstream synthesis error"},
    },
)
async def post_chat(
    payload: ChatRequest,
    request: Request,
    _auth: AuthDep,
    _rate_limit: RateLimitDep,
    engine: EngineDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ChatResponse:
    """Answer a product question using the adaptive hybrid RAG engine."""
    normalized_key = idempotency_key.strip() if idempotency_key else ""
    if len(normalized_key) > _MAX_IDEMPOTENCY_KEY_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Idempotency-Key must be at most {_MAX_IDEMPOTENCY_KEY_LENGTH} characters.",
        )

    idempotency_cache = _get_idempotency_cache(request)
    request_hash = ""
    if normalized_key:
        request_hash = _hash_chat_request(payload)
        try:
            cached = idempotency_cache.get(normalized_key, request_hash)
        except IdempotencyConflictError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        if cached is not None:
            return cached

    started = time.perf_counter()
    try:
        chat_response = await _invoke_engine_ask(engine, payload)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - prevent leaking upstream errors to clients
        logger.exception("Chat endpoint failed while executing RAG engine")
        record_chat_error("/chat", duration_seconds=time.perf_counter() - started)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to generate an answer right now. Please try again.",
        ) from exc

    record_chat_metrics(chat_response, endpoint="/chat")
    if normalized_key:
        idempotency_cache.set(normalized_key, request_hash, chat_response)
    return chat_response


@router.post(
    "/chat/stream",
    status_code=status.HTTP_200_OK,
    operation_id="stream_chat_completion",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Authentication required"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"description": "Rate limit exceeded"},
    },
)
async def post_chat_stream(
    payload: ChatRequest,
    _auth: AuthDep,
    _rate_limit: RateLimitDep,
    engine: EngineDep,
) -> StreamingResponse:
    """Stream answer tokens, citations, and final telemetry over Server-Sent Events."""

    async def event_stream() -> AsyncIterator[str]:
        started = time.perf_counter()
        try:
            ask_stream_obj: object = getattr(engine, "ask_stream", None)
            if callable(ask_stream_obj):
                ask_stream_fn = cast(
                    Callable[[ChatRequest], Iterator[dict[str, object]]],
                    ask_stream_obj,
                )
                async for frame in _stream_via_ask_stream(ask_stream_fn, payload, started):
                    yield frame
                return

            async for frame in _stream_via_ask_fallback(engine, payload):
                yield frame
        except Exception:  # noqa: BLE001 - SSE streams must emit error frame on failure
            logger.exception("Streaming chat endpoint failed while executing RAG engine")
            record_chat_error("/chat/stream", duration_seconds=time.perf_counter() - started)
            yield _format_sse(
                "error",
                {"detail": "Unable to generate an answer right now. Please try again."},
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from src.api.dependencies import AuthDep
from src.api.metrics import render_metrics
from src.api.rate_limit import RateLimiter
from src.api.routes_v1 import IdempotencyCache
from src.api.routes_v1 import router as v1_router
from src.config import Settings, get_settings
from src.rag import get_default_engine
from src.schemas.models import ChatbotEngineProtocol

logger = logging.getLogger("src.api.access")

_VALID_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DEFAULT_CORS_ORIGINS = ["http://localhost:3300", "http://127.0.0.1:3300"]


def _parse_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "")
    parsed = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return parsed if parsed else list(_DEFAULT_CORS_ORIGINS)


def _resolve_request_id(headers: list[tuple[bytes, bytes]]) -> str:
    for name, value in headers:
        if name.lower() == b"x-request-id":
            candidate = value.decode("latin-1").strip()
            if _VALID_REQUEST_ID_RE.match(candidate):
                return candidate
            break
    return uuid.uuid4().hex


Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


class RequestCorrelationMiddleware:
    """Pure ASGI middleware propagating X-Request-ID and emitting structured JSON access logs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _resolve_request_id(list(scope.get("headers", [])))
        method = str(scope.get("method", "GET"))
        path = str(scope.get("path", "/"))
        started = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                raw_headers: list[tuple[bytes, bytes]] = [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"
                ]
                raw_headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            log_record = {
                "event": "http_request",
                "request_id": request_id,
                "method": method,
                "path": path,
                "status_code": status_code,
                "duration_ms": duration_ms,
            }
            logger.info(json.dumps(log_record, ensure_ascii=False))


def create_app(
    engine: ChatbotEngineProtocol | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Build and wire the FastAPI application, /api/v1 sub-app, /metrics, and middlewares."""
    resolved_settings = settings if settings is not None else get_settings()
    app_version = "0.1.0"

    api_v1 = FastAPI(
        title="Lime Connect Chatbot API v1",
        version=app_version,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    api_v1.include_router(v1_router)

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        owned_engine: ChatbotEngineProtocol | None = None
        if getattr(fastapi_app.state, "engine", None) is None:
            created_engine = get_default_engine(settings=resolved_settings)
            fastapi_app.state.engine = created_engine
            api_v1.state.engine = created_engine
            owned_engine = created_engine
        try:
            yield
        finally:
            if owned_engine is not None:
                close_fn = getattr(owned_engine, "close", None)
                if callable(close_fn):
                    close_fn()
                if getattr(fastapi_app.state, "engine", None) is owned_engine:
                    delattr(fastapi_app.state, "engine")
                if getattr(api_v1.state, "engine", None) is owned_engine:
                    delattr(api_v1.state, "engine")

    app = FastAPI(
        title="Lime Connect Product Chatbot",
        version=app_version,
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    rate_limiter = RateLimiter(requests_per_minute=30.0, burst=10)
    auth_rate_limiter = RateLimiter(requests_per_minute=10.0, burst=10)
    idempotency_cache = IdempotencyCache(ttl_seconds=600.0, max_entries=1024)

    for target in (app, api_v1):
        target.state.settings = resolved_settings
        target.state.rate_limiter = rate_limiter
        target.state.auth_rate_limiter = auth_rate_limiter
        target.state.idempotency_cache = idempotency_cache
        if engine is not None:
            target.state.engine = engine

    @app.get(
        "/metrics",
        include_in_schema=True,
        operation_id="get_prometheus_metrics",
        tags=["observability"],
        responses={status.HTTP_401_UNAUTHORIZED: {"description": "Authentication required"}},
    )
    async def get_metrics(_auth: AuthDep) -> Response:
        """Expose Prometheus metrics in text exposition format."""
        payload, content_type = render_metrics()
        return Response(content=payload, media_type=content_type)

    app.mount("/api/v1", api_v1, name="api_v1")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-Request-ID",
            "Idempotency-Key",
            "X-Demo-Password",
        ],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestCorrelationMiddleware)

    return app


app = create_app()

if __name__ == "__main__":
    uvicorn.run("src.api.main:app", host="0.0.0.0", port=3301)

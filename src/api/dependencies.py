from __future__ import annotations

import importlib
import inspect
import threading
from typing import Annotated

from fastapi import Depends, Request

from src.api.auth import get_request_settings, require_demo_auth
from src.api.rate_limit import check_auth_rate_limit, check_rate_limit
from src.config import Settings
from src.schemas.models import ChatbotEngineProtocol

_ENGINE_INIT_LOCK = threading.Lock()


def get_engine(request: Request) -> ChatbotEngineProtocol:
    """Return the app-scoped ChatbotEngineProtocol, lazily instantiating it if needed."""
    cached: object = getattr(request.app.state, "engine", None)
    if isinstance(cached, ChatbotEngineProtocol):
        return cached

    with _ENGINE_INIT_LOCK:
        cached = getattr(request.app.state, "engine", None)
        if isinstance(cached, ChatbotEngineProtocol):
            return cached

        rag_module = importlib.import_module("src.rag")
        factory: object = getattr(rag_module, "get_default_engine", None)
        if not callable(factory):
            raise RuntimeError("src.rag.get_default_engine is not available.")

        settings = get_request_settings(request)
        sig = inspect.signature(factory)
        created: object = factory(settings=settings) if "settings" in sig.parameters else factory()
        if not isinstance(created, ChatbotEngineProtocol):
            raise TypeError("get_default_engine() did not return a ChatbotEngineProtocol instance.")

        request.app.state.engine = created
        return created


SettingsDep = Annotated[Settings, Depends(get_request_settings)]
EngineDep = Annotated[ChatbotEngineProtocol, Depends(get_engine)]
RateLimitDep = Annotated[None, Depends(check_rate_limit)]
AuthRateLimitDep = Annotated[None, Depends(check_auth_rate_limit)]
AuthDep = Annotated[None, Depends(require_demo_auth)]

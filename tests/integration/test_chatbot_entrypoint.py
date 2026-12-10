from __future__ import annotations

import inspect
from datetime import UTC, datetime

import pytest

import chatbot
from src.schemas.models import (
    ChatRequest,
    ChatResponse,
    LanguageCode,
    PipelinePath,
    TelemetryMetrics,
)


class _DeterministicFakeEngine:
    def __init__(self, *, should_fail: bool = False) -> None:
        self._should_fail = should_fail
        self.received_requests: list[ChatRequest] = []

    def ask(self, request: ChatRequest) -> ChatResponse:
        self.received_requests.append(request)
        if self._should_fail:
            raise RuntimeError("Simulated engine failure")
        return ChatResponse(
            answer="Test your widget at https://app.lime-connect.com/um/test/XXXXXX.",
            language=LanguageCode.EN,
            citations=[],
            telemetry=TelemetryMetrics(
                request_id="req-entrypoint-test",
                pipeline_path=PipelinePath.FAST_PATH,
                model="fake-model",
                retrieval_ms=1.5,
                llm_ms=10.0,
                total_ms=12.0,
            ),
            created_at=datetime.now(UTC),
        )


def test_root_chatbot_answer_signature_and_return_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """chatbot.answer(question: str) -> str delegates to engine and handles errors safely."""
    sig = inspect.signature(chatbot.answer)
    params = list(sig.parameters.values())
    assert len(params) == 1
    assert params[0].name == "question"

    fake_engine = _DeterministicFakeEngine()
    monkeypatch.setattr(chatbot, "get_default_engine", lambda: fake_engine)

    result = chatbot.answer("How can I test my website widget?")
    assert isinstance(result, str)
    assert "https://app.lime-connect.com/um/test/XXXXXX" in result
    assert len(fake_engine.received_requests) == 1

    failing_engine = _DeterministicFakeEngine(should_fail=True)
    monkeypatch.setattr(chatbot, "get_default_engine", lambda: failing_engine)

    fallback = chatbot.answer("How can I test my website widget?")
    assert isinstance(fallback, str)
    assert "temporarily unable" in fallback.lower()

    blank_fallback = chatbot.answer("   ")
    assert isinstance(blank_fallback, str)
    assert len(blank_fallback) > 0

from __future__ import annotations

import hashlib

import pytest
from pydantic import HttpUrl, TypeAdapter, ValidationError

from src.schemas.models import (
    AuthVerifyRequest,
    ChatRequest,
    ChatTurn,
    DocumentChunk,
    LanguageCode,
    PipelinePath,
    SourceType,
    StructuredLLMAnswer,
    TelemetryMetrics,
)

_HTTP_URL = TypeAdapter(HttpUrl)


def _valid_chunk_kwargs() -> dict[str, object]:
    text = "[Breadcrumb: Widget]\n\nConfigure live conversation timeout under Chat > Advanced."
    return {
        "chunk_id": "chunk_0001_abcd",
        "parent_id": "parent_0001_efgh",
        "url": _HTTP_URL.validate_python("https://docs.lime-connect.com/en/widget-editor"),
        "source": SourceType.DOCS,
        "language": LanguageCode.EN,
        "title": "Widget Editor",
        "section_path": "Widget Editor > Chat > Advanced",
        "text": text,
        "parent_text": text + " Additional parent context for the full setup section.",
        "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def _valid_telemetry_kwargs() -> dict[str, object]:
    return {
        "request_id": "req-12345678",
        "pipeline_path": PipelinePath.FAST_PATH,
        "model": "anthropic/claude-haiku-5.5",
        "retrieval_ms": 12.4,
        "rerank_ms": 0.0,
        "llm_ms": 420.5,
        "ttft_ms": 150.0,
        "total_ms": 435.0,
        "prompt_tokens": 300,
        "completion_tokens": 80,
        "estimated_cost_usd": 0.00007,
        "cache_hit": False,
        "cache_similarity": None,
    }


def test_chat_request_strips_whitespace_and_rejects_blank() -> None:
    """ChatRequest trims surrounding whitespace and rejects blank/single-char inputs."""
    req = ChatRequest(question="   How can I test my website widget?   ")
    assert req.question == "How can I test my website widget?"
    assert req.language_hint is None
    assert req.include_citations is True
    assert req.bypass_cache is False

    for invalid in ("", "   ", "\t\n  ", "a", " x "):
        with pytest.raises(ValidationError):
            ChatRequest(question=invalid)

    with pytest.raises(ValidationError):
        ChatRequest(question="q" * 2001)


def test_document_chunk_enforces_sha256_hash_and_min_lengths() -> None:
    """DocumentChunk enforces lowercase 64-hex SHA-256 hashes and minimum field lengths."""
    chunk = DocumentChunk.model_validate(_valid_chunk_kwargs())
    assert len(chunk.content_hash) == 64

    with pytest.raises(ValidationError):
        chunk.title = "Mutated"

    bad_hashes = [
        "abc123",
        "A" * 64,
        "g" * 64,
        "0" * 63,
        "0" * 65,
    ]
    for bad_hash in bad_hashes:
        kwargs = _valid_chunk_kwargs()
        kwargs["content_hash"] = bad_hash
        with pytest.raises(ValidationError):
            DocumentChunk.model_validate(kwargs)

    too_short_fields: list[tuple[str, str]] = [
        ("chunk_id", "short"),
        ("parent_id", "short"),
        ("title", ""),
        ("text", "too short"),
        ("parent_text", "too short"),
    ]
    for field_name, bad_val in too_short_fields:
        kwargs = _valid_chunk_kwargs()
        kwargs[field_name] = bad_val
        with pytest.raises(ValidationError):
            DocumentChunk.model_validate(kwargs)


def test_telemetry_metrics_rejects_negative_values() -> None:
    """TelemetryMetrics rejects negative latencies, token counts, costs, and out-of-range sim."""
    valid = TelemetryMetrics.model_validate(_valid_telemetry_kwargs())
    assert valid.pipeline_path == PipelinePath.FAST_PATH

    negative_fields: list[tuple[str, float | int]] = [
        ("retrieval_ms", -0.1),
        ("rerank_ms", -1.0),
        ("llm_ms", -5.0),
        ("ttft_ms", -0.01),
        ("total_ms", -2.0),
        ("prompt_tokens", -1),
        ("completion_tokens", -3),
        ("estimated_cost_usd", -0.0001),
        ("cache_similarity", -0.05),
    ]
    for field_name, bad_value in negative_fields:
        kwargs = _valid_telemetry_kwargs()
        kwargs[field_name] = bad_value
        with pytest.raises(ValidationError):
            TelemetryMetrics.model_validate(kwargs)

    over_one = _valid_telemetry_kwargs()
    over_one["cache_similarity"] = 1.01
    with pytest.raises(ValidationError):
        TelemetryMetrics.model_validate(over_one)


def test_request_and_llm_models_forbid_extra_fields() -> None:
    """ChatRequest, AuthVerifyRequest, and StructuredLLMAnswer reject unknown fields."""
    with pytest.raises(ValidationError):
        ChatRequest.model_validate({"question": "Valid question?", "unexpected": True})

    with pytest.raises(ValidationError):
        AuthVerifyRequest.model_validate({"password": "secret", "role": "admin"})

    with pytest.raises(ValidationError):
        StructuredLLMAnswer.model_validate(
            {
                "answer_markdown": "Answer",
                "citation_urls": [],
                "confidence": 0.9,
                "extra_field": "nope",
            }
        )


def test_chat_turn_and_history_validation() -> None:
    """ChatTurn trims whitespace, rejects blank/invalid roles, and ChatRequest caps history."""
    turn = ChatTurn(role="user", content="  Who is Lime Connect?  ")
    assert turn.content == "Who is Lime Connect?"
    req = ChatRequest(question="Tell me more?", history=[turn])
    assert len(req.history) == 1

    with pytest.raises(ValidationError):
        ChatTurn(role="user", content="   ")

    with pytest.raises(ValidationError):
        ChatTurn.model_validate({"role": "system", "content": "hi"})

    with pytest.raises(ValidationError):
        ChatTurn.model_validate({"role": "user", "content": "hi", "extra": 1})

    too_many = [ChatTurn(role="user", content=f"Turn {idx}") for idx in range(11)]
    with pytest.raises(ValidationError):
        ChatRequest(question="Follow-up?", history=too_many)

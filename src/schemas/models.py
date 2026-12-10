from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class LanguageCode(StrEnum):
    """Supported document and query languages."""

    EN = "en"
    DE = "de"


class SourceType(StrEnum):
    """Knowledge-base source domain."""

    FAQ = "faq"
    DOCS = "docs"


class PipelinePath(StrEnum):
    """Execution path taken by the adaptive RAG state machine."""

    CACHE_HIT = "cache_hit"
    FAST_PATH = "fast_path"
    FALLBACK_REWRITE = "fallback_rewrite"
    GUARDRAIL_REFUSAL = "guardrail_refusal"
    GREETING = "greeting"
    ABSTAIN = "abstain"


class DocumentChunk(BaseModel):
    """Immutable child chunk paired with its full parent section context."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str = Field(..., min_length=8, max_length=128)
    parent_id: str = Field(..., min_length=8, max_length=128)
    url: HttpUrl
    source: SourceType
    language: LanguageCode
    title: str = Field(..., min_length=1, max_length=300)
    section_path: str = Field(default="", max_length=500)
    text: str = Field(..., min_length=10)
    parent_text: str = Field(..., min_length=10)
    content_hash: str = Field(..., pattern=r"^[a-f0-9]{64}$")


class Citation(BaseModel):
    """Source citation returned alongside a generated answer."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(..., min_length=1, max_length=300)
    url: HttpUrl
    source: SourceType
    section_path: str = ""
    score: float = Field(..., ge=0.0)


class TelemetryMetrics(BaseModel):
    """Per-request latency, token usage, and cost telemetry."""

    model_config = ConfigDict(frozen=True)

    request_id: str
    pipeline_path: PipelinePath
    model: str
    retrieval_ms: float = Field(..., ge=0.0)
    rerank_ms: float = Field(default=0.0, ge=0.0)
    llm_ms: float = Field(..., ge=0.0)
    ttft_ms: float = Field(default=0.0, ge=0.0)
    total_ms: float = Field(..., ge=0.0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    cache_hit: bool = False
    cache_similarity: float | None = Field(default=None, ge=0.0, le=1.0)


class ChatTurn(BaseModel):
    """Single prior conversation turn supplied for multi-turn context."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def strip_and_validate_content(_cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank conversation turns."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Conversation turn content must not be blank.")
        return cleaned


class ChatRequest(BaseModel):
    """Public request payload for answering a product question."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=2, max_length=2000)
    language_hint: LanguageCode | None = None
    include_citations: bool = True
    bypass_cache: bool = False
    history: list[ChatTurn] = Field(default_factory=list, max_length=10)

    @field_validator("question")
    @classmethod
    def strip_and_validate_question(_cls, value: str) -> str:
        """Trim surrounding whitespace and reject blank or single-char inputs."""
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question must contain at least 2 non-whitespace characters.")
        return cleaned


class ChatResponse(BaseModel):
    """Public response payload returned by the chatbot engine and API."""

    answer: str = Field(..., min_length=1)
    language: LanguageCode
    citations: list[Citation] = Field(default_factory=list)
    telemetry: TelemetryMetrics
    created_at: datetime


class HealthResponse(BaseModel):
    """Readiness probe payload reporting embedded index counts."""

    status: Literal["ok", "degraded"]
    fts_chunk_count: int = Field(..., ge=0)
    vector_chunk_count: int = Field(..., ge=0)
    model: str
    version: str


class AuthStatusResponse(BaseModel):
    """Reports whether the optional demo passphrase gate is enabled and satisfied."""

    auth_required: bool
    authenticated: bool


class AuthVerifyRequest(BaseModel):
    """Passphrase verification payload for demo access."""

    model_config = ConfigDict(extra="forbid")

    password: str = Field(..., min_length=1, max_length=256)


class StructuredLLMAnswer(BaseModel):
    """Structured JSON output contract enforced on LLM generation calls."""

    model_config = ConfigDict(extra="forbid")

    answer_markdown: str = Field(..., min_length=1)
    citation_urls: list[str] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)


MAX_SUB_QUESTIONS = 5


class _BilingualQuery(BaseModel):
    en: str = ""
    de: str = ""

    def for_language(self, language: LanguageCode) -> str:
        """Return the stripped query for a language, or an empty string."""
        return (self.de if language == LanguageCode.DE else self.en).strip()


class SubQuery(_BilingualQuery):
    """One independent question inside a message, with its own search queries."""

    question: str = ""
    heading: str = ""


class SearchQueries(_BilingualQuery):
    """Search queries for a message: one pair, or `parts` when it asks several things."""

    parts: list[SubQuery] = Field(default_factory=list)

    @field_validator("parts")
    @classmethod
    def cap_parts(_cls, value: list[SubQuery]) -> list[SubQuery]:
        """Bound retrieval work and context size per message."""
        return value[:MAX_SUB_QUESTIONS]


class RetrievedChunk(BaseModel):
    """Hybrid retrieval result carrying RRF and optional cross-encoder scores."""

    model_config = ConfigDict(frozen=True)

    chunk: DocumentChunk
    score: float = Field(..., ge=0.0)
    bm25_rank: int | None = Field(default=None, ge=1)
    vector_rank: int | None = Field(default=None, ge=1)
    rerank_score: float | None = None


@runtime_checkable
class ChatbotEngineProtocol(Protocol):
    """Structural interface satisfied by the core RAG engine."""

    def ask(self, request: ChatRequest) -> ChatResponse:
        """Answer a visitor's question using retrieval, caching, and LLM synthesis."""
        _ = request
        raise NotImplementedError

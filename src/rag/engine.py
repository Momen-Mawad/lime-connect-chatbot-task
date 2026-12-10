from __future__ import annotations

import atexit
import logging
import re
import threading
import time
import uuid
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal, cast

from openai import OpenAIError

from src.config import Settings, get_settings, resolve_index_dir
from src.rag.cache import QueryCache
from src.rag.guardrails import (
    classify_pre_route,
    get_abstention_message,
    get_part_error_message,
    get_upstream_error_message,
    strip_injected_instructions,
)
from src.rag.llm_client import LLMResult, OpenRouterClient
from src.rag.multi_intent import (
    SECTION_SEPARATOR,
    PartAnswer,
    merge_citations,
    overall_path,
    part_heading,
    part_question,
)
from src.rag.telemetry import TelemetryLogger, get_tracer
from src.retrieval.store import HybridIndexStore
from src.schemas.models import (
    ChatRequest,
    ChatResponse,
    ChatTurn,
    Citation,
    HealthResponse,
    LanguageCode,
    PipelinePath,
    RetrievedChunk,
    SearchQueries,
    SubQuery,
    TelemetryMetrics,
)
from src.utils.language import detect_language, normalize_aliases

logger = logging.getLogger(__name__)

_DEFAULT_ENGINE_LOCK = threading.Lock()
_DEFAULT_ENGINE: ChatbotEngine | None = None
_SERVICE_VERSION = "0.1.0"
# Part of the cache key. Bump whenever prompts or retrieval change what an answer looks like.
PIPELINE_VERSION = "page-intro-1"
_MAX_CITATIONS = 3
_INTRO_PAGES = 3  # only the best-ranked pages get their introduction added
_FOLLOWUP_TOKEN_RE = re.compile(r"[a-zA-ZäöüßÄÖÜ0-9]+")
_FOLLOWUP_PRONOUNS: frozenset[str] = frozenset(
    {
        "it",
        "that",
        "this",
        "they",
        "them",
        "those",
        "these",
        "more",
        "else",
        "dazu",
        "davon",
        "darüber",
        "damit",
        "es",
        "das",
        "dies",
        "mehr",
        "noch",
        "alles",
        "sonst",
        "weiter",
    }
)


def _needs_followup_contextualization(question: str, history: Sequence[ChatTurn]) -> bool:
    """Return True when history exists and the query is short or uses anaphoric pronouns."""
    if not history:
        return False
    tokens = [tok.lower() for tok in _FOLLOWUP_TOKEN_RE.findall(question)]
    if len(tokens) < 8:
        return True
    return any(tok in _FOLLOWUP_PRONOUNS for tok in tokens)


@dataclass(frozen=True)
class _RetrievalOutcome:
    path: PipelinePath
    chunks: list[RetrievedChunk]
    retrieval_ms: float
    rerank_ms: float
    extra_prompt_tokens: int
    extra_completion_tokens: int
    extra_cost_usd: float
    # Set for a multi-question message: each part is then retrieved and answered on its own.
    parts: tuple[SubQuery, ...] = ()


def _excerpt_parent_text(parent_text: str, child_text: str, max_chars: int = 5000) -> str:
    if len(parent_text) <= max_chars:
        return parent_text

    body = child_text
    if body.startswith("[Breadcrumb:") and "\n" in body:
        body = body.split("\n", 1)[1].strip()
    anchor = body[:120].strip()
    pos = parent_text.find(anchor) if anchor else -1
    if pos == -1:
        return parent_text[:max_chars]

    half = max_chars // 2
    start = max(0, pos - half)
    end = min(len(parent_text), start + max_chars)
    start = max(0, end - max_chars)
    return parent_text[start:end]


def _format_context(chunks: list[RetrievedChunk], intros: dict[str, tuple[str, str]]) -> str:
    sections: list[str] = []
    retrieved = {item.chunk.parent_id for item in chunks}
    pending = dict(intros)
    for idx, item in enumerate(chunks, start=1):
        c = item.chunk
        section = c.section_path or c.title
        excerpt = _excerpt_parent_text(c.parent_text, c.text)
        intro = pending.pop(str(c.url), None)
        if intro is not None and intro[0] not in retrieved:
            excerpt = f"Page introduction:\n{intro[1]}\n\n{excerpt}"
        sections.append(
            f"[Source {idx}]\n"
            f"Title: {c.title}\n"
            f"URL: {c.url}\n"
            f"Section: {section}\n"
            f"Content:\n{excerpt}"
        )
    return "\n\n---\n\n".join(sections)


def _merge_bilingual_results(
    result_lists: Sequence[Sequence[RetrievedChunk]],
    language: LanguageCode,
    *,
    top_k: int,
    cross_language_slots: int,
) -> list[RetrievedChunk]:
    """Round-robin the ranked lists, dedupe by parent, and reserve other-language slots."""
    ordered: dict[str, RetrievedChunk] = {}
    for rank in range(max((len(hits) for hits in result_lists), default=0)):
        for hits in result_lists:
            if rank < len(hits):
                ordered.setdefault(hits[rank].chunk.parent_id, hits[rank])

    same = [item for item in ordered.values() if item.chunk.language == language]
    other = [item for item in ordered.values() if item.chunk.language != language]
    other_count = min(len(other), max(cross_language_slots, top_k - len(same)))
    return same[: top_k - other_count] + other[:other_count]


def _history_kwargs(request: ChatRequest) -> dict[str, Any]:
    """Optional answer-model arguments; a first message passes none."""
    return {"history": request.history[-4:]} if request.history else {}


def _drop_injected_instructions(request: ChatRequest) -> ChatRequest:
    cleaned = strip_injected_instructions(request.question)
    if not cleaned or cleaned == request.question:
        return request
    return request.model_copy(update={"question": cleaned})


def _usable_parts(queries: SearchQueries) -> list[SubQuery]:
    return [p for p in queries.parts if p.en.strip() or p.de.strip()]


def _search_targets(
    pair: SubQuery | SearchQueries, language: LanguageCode, own: str = ""
) -> list[tuple[str, LanguageCode]]:
    """The searches for one question: its own wording (if given) plus both rewrites."""
    other = LanguageCode.EN if language == LanguageCode.DE else LanguageCode.DE
    candidates = [(own, language)]
    candidates += [(pair.for_language(t), t) for t in (language, other)]
    return [(normalize_aliases(text), t) for text, t in candidates if text]


def _select_citations(
    chunks: list[RetrievedChunk],
    citation_urls: list[str],
    *,
    include_citations: bool,
    confidence: float,
) -> list[Citation]:
    if not include_citations or not chunks or confidence < 0.2:
        return []

    by_url: dict[str, RetrievedChunk] = {}
    for item in chunks:
        url_str = str(item.chunk.url)
        if url_str not in by_url:
            by_url[url_str] = item

    selected: list[Citation] = []
    seen_urls: set[str] = set()

    for raw_url in citation_urls:
        cleaned = raw_url.strip()
        if cleaned in by_url and cleaned not in seen_urls:
            seen_urls.add(cleaned)
            item = by_url[cleaned]
            selected.append(_to_citation(item))

    return selected[:_MAX_CITATIONS]


def _resolve_used_sources(result: LLMResult, chunks: list[RetrievedChunk]) -> LLMResult:
    """Map the streamed [Source N] numbers (1-based, as in the context) to chunk URLs."""
    if not result.used_sources:
        return result
    urls = [str(chunks[n - 1].chunk.url) for n in result.used_sources if 0 < n <= len(chunks)]
    return replace(result, citation_urls=urls, cacheable=result.cacheable and bool(urls))


def _to_citation(item: RetrievedChunk) -> Citation:
    return Citation(
        title=item.chunk.title,
        url=item.chunk.url,
        source=item.chunk.source,
        section_path=item.chunk.section_path,
        score=round(item.score, 6),
    )


def _build_cache_hit_response(
    cached: ChatResponse,
    *,
    request_id: str,
    model: str,
    similarity: float,
    total_ms: float,
    include_citations: bool,
) -> ChatResponse:
    metrics = TelemetryMetrics(
        request_id=request_id,
        pipeline_path=PipelinePath.CACHE_HIT,
        model=model,
        retrieval_ms=0.0,
        rerank_ms=0.0,
        llm_ms=0.0,
        ttft_ms=0.0,
        total_ms=total_ms,
        prompt_tokens=0,
        completion_tokens=0,
        estimated_cost_usd=0.0,
        cache_hit=True,
        cache_similarity=similarity,
    )
    return ChatResponse(
        answer=cached.answer,
        language=cached.language,
        citations=cached.citations if include_citations else [],
        telemetry=metrics,
        created_at=datetime.now(UTC),
    )


def _build_static_response(
    *,
    answer_text: str,
    language: LanguageCode,
    request_id: str,
    pipeline_path: PipelinePath,
    model: str,
    retrieval_ms: float = 0.0,
    rerank_ms: float = 0.0,
    total_ms: float = 0.0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
) -> ChatResponse:
    metrics = TelemetryMetrics(
        request_id=request_id,
        pipeline_path=pipeline_path,
        model=model,
        retrieval_ms=retrieval_ms,
        rerank_ms=rerank_ms,
        llm_ms=0.0,
        ttft_ms=0.0,
        total_ms=total_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=estimated_cost_usd,
        cache_hit=False,
        cache_similarity=None,
    )
    return ChatResponse(
        answer=answer_text,
        language=language,
        citations=[],
        telemetry=metrics,
        created_at=datetime.now(UTC),
    )


def _response_to_sse_events(
    response: ChatResponse,
    *,
    include_citations: bool = True,
) -> Iterator[dict[str, object]]:
    yield {"event": "token", "data": {"token": response.answer}}
    if include_citations and response.citations:
        yield {
            "event": "citations",
            "data": {"citations": [c.model_dump(mode="json") for c in response.citations]},
        }
    yield {
        "event": "done",
        "data": response.model_dump(mode="json"),
    }


class ChatbotEngine:
    """Adaptive hybrid-RAG state machine behind a single Pydantic boundary."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        store: HybridIndexStore | None = None,
        llm_client: OpenRouterClient | None = None,
        cache: QueryCache | None = None,
        telemetry: TelemetryLogger | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._store = store or HybridIndexStore(
            resolve_index_dir(self._settings.data_dir),
            reranker_model=self._settings.reranker_model,
        )
        self._llm: OpenRouterClient | None = llm_client
        self._llm_lock = threading.Lock()
        state_dir = self._settings.resolved_state_dir
        self._cache = cache or QueryCache(state_dir / "cache.db")
        self._telemetry = telemetry or TelemetryLogger(state_dir / "telemetry.db")
        self._tracer = get_tracer(self._settings)
        self._index_release = resolve_index_dir(self._settings.data_dir).resolve().name

    def _cache_model_key(self, model: str) -> str:
        """Scope cached answers to the model, pipeline version, and index release."""
        return f"{model}|{PIPELINE_VERSION}|{self._index_release}"

    def _get_llm(self) -> OpenRouterClient:
        if self._llm is None:
            with self._llm_lock:
                if self._llm is None:
                    self._llm = OpenRouterClient(self._settings)
        return self._llm

    def close(self) -> None:
        """Release index, cache, and telemetry handles."""
        self._store.close()
        self._cache.close()
        self._telemetry.close()

    def health(self) -> HealthResponse:
        """Verify embedded SQLite FTS5 and Qdrant Local index readiness."""
        fts_count, vector_count = self._store.count()
        status: Literal["ok", "degraded"] = (
            "ok" if fts_count > 0 and vector_count > 0 else "degraded"
        )
        return HealthResponse(
            status=status,
            fts_chunk_count=fts_count,
            vector_chunk_count=vector_count,
            model=self._settings.chatbot_model,
            version=_SERVICE_VERSION,
        )

    def retrieve_only(
        self,
        question: str,
        language_hint: LanguageCode | None = None,
        use_reranker: bool | None = None,
    ) -> tuple[LanguageCode, list[RetrievedChunk], float, float]:
        """Run deterministic language detection + hybrid retrieval without LLM generation."""
        language = language_hint or detect_language(question)
        normalized = normalize_aliases(question)
        rerank = self._settings.reranker_enabled if use_reranker is None else use_reranker
        query_vec = self._get_llm().embed(normalized)
        chunks, retrieval_ms, rerank_ms = self._store.search(
            query=normalized,
            query_vector=query_vec,
            language=language,
            top_k=self._settings.retrieval_top_k,
            use_reranker=rerank,
        )
        return language, chunks, retrieval_ms, rerank_ms

    def _embed_targets(
        self, targets: Sequence[tuple[str, LanguageCode]]
    ) -> list[tuple[str, list[float], LanguageCode]]:
        if not targets:
            return []
        llm = self._get_llm()
        with ThreadPoolExecutor(max_workers=len(targets)) as pool:
            vectors = list(pool.map(llm.embed, [text for text, _ in targets]))
        return [
            (text, vector, target) for (text, target), vector in zip(targets, vectors, strict=True)
        ]

    def _build_context(self, chunks: list[RetrievedChunk]) -> str:
        urls = list(dict.fromkeys(str(item.chunk.url) for item in chunks))
        return _format_context(chunks, self._store.page_intros(urls[:_INTRO_PAGES]))

    def _search_and_merge(
        self,
        searches: Sequence[tuple[str, list[float], LanguageCode]],
        language: LanguageCode,
        use_reranker: bool,
    ) -> _RetrievalOutcome:
        """Run the searches for one question, merge them and decide whether to abstain."""
        result_lists: list[list[RetrievedChunk]] = []
        retrieval_ms, rerank_ms = 0.0, 0.0
        with self._tracer.start_as_current_span("retrieve"):
            for text, vector, target in searches:
                hits, search_ms, search_rerank_ms = self._store.search(
                    query=text,
                    query_vector=vector,
                    language=target,
                    top_k=self._settings.retrieval_top_k,
                    use_reranker=use_reranker,
                )
                result_lists.append(hits)
                retrieval_ms += search_ms
                rerank_ms += search_rerank_ms

        chunks = _merge_bilingual_results(
            result_lists,
            language,
            top_k=self._settings.retrieval_top_k,
            cross_language_slots=self._settings.cross_language_slots,
        )
        first_best = max((c.score for c in result_lists[0]), default=0.0)
        best = max((c.score for c in chunks), default=0.0)
        if not chunks or best < self._settings.abstention_threshold:
            path = PipelinePath.ABSTAIN
        elif first_best >= self._settings.confidence_threshold:
            path = PipelinePath.FAST_PATH
        else:
            path = PipelinePath.FALLBACK_REWRITE

        return _RetrievalOutcome(
            path=path,
            chunks=chunks,
            retrieval_ms=retrieval_ms,
            rerank_ms=rerank_ms,
            extra_prompt_tokens=0,
            extra_completion_tokens=0,
            extra_cost_usd=0.0,
        )

    def _retrieve_bilingual(
        self,
        *,
        question: str,
        history: Sequence[ChatTurn],
        original_vec: list[float],
        language: LanguageCode,
        use_reranker: bool,
    ) -> _RetrievalOutcome:
        """Search with English and German rewrites, plus the original standalone question.

        A message with several questions is only split here; the returned outcome lists
        the parts, and each is retrieved when it is answered.

        `history` is non-empty only for follow-ups, whose raw text is not searchable on
        its own; it is then used only if the rewrite yields nothing.
        """
        llm = self._get_llm()
        searches: list[tuple[str, list[float], LanguageCode]] = []
        prompt_tokens, completion_tokens, cost_usd = 0, 0, 0.0

        with self._tracer.start_as_current_span("query_rewrite"):
            try:
                queries, prompt_tokens, completion_tokens, cost_usd = llm.rewrite_query(
                    question, language, history
                )
                parts = _usable_parts(queries)
                if len(parts) > 1:
                    return _RetrievalOutcome(
                        path=PipelinePath.FALLBACK_REWRITE,
                        chunks=[],
                        retrieval_ms=0.0,
                        rerank_ms=0.0,
                        extra_prompt_tokens=prompt_tokens,
                        extra_completion_tokens=completion_tokens,
                        extra_cost_usd=cost_usd,
                        parts=tuple(parts),
                    )
                has_pair = bool(queries.en.strip() or queries.de.strip())
                pair = queries if has_pair or not parts else parts[0]
                searches = self._embed_targets(_search_targets(pair, language))
            except (OpenAIError, RuntimeError):
                logger.warning(
                    "Query rewrite failed; falling back to the original query", exc_info=True
                )

        if not history or not searches:
            normalized = normalize_aliases(question)
            vector = original_vec or llm.embed(normalized)
            searches.insert(0, (normalized, vector, language))

        return replace(
            self._search_and_merge(searches, language, use_reranker),
            extra_prompt_tokens=prompt_tokens,
            extra_completion_tokens=completion_tokens,
            extra_cost_usd=cost_usd,
        )

    def _answer_part(
        self,
        part: SubQuery,
        *,
        request: ChatRequest,
        language: LanguageCode,
        effective_model: str,
        use_reranker: bool,
    ) -> PartAnswer:
        """Run one part through the single-question pipeline; a failure stays in its part."""
        heading = part_heading(part)
        question = part_question(part)
        try:
            targets = _search_targets(part, language, own=part.question.strip())
            outcome = self._search_and_merge(self._embed_targets(targets), language, use_reranker)
            if outcome.path == PipelinePath.ABSTAIN:
                return PartAnswer(
                    heading=heading,
                    text=get_abstention_message(language),
                    path=PipelinePath.ABSTAIN,
                    retrieval_ms=outcome.retrieval_ms,
                    rerank_ms=outcome.rerank_ms,
                )
            with self._tracer.start_as_current_span("llm_generate"):
                result = self._get_llm().generate_answer(
                    question,
                    self._build_context(outcome.chunks),
                    language,
                    model=effective_model,
                    **_history_kwargs(request),
                )
        except (OpenAIError, RuntimeError):
            logger.warning("Answering one part of a multi-question message failed", exc_info=True)
            return PartAnswer(
                heading=heading,
                text=get_part_error_message(language),
                path=PipelinePath.ABSTAIN,
                failed=True,
                cacheable=False,
            )

        abstained = result.confidence < 0.25 and not result.citation_urls
        return PartAnswer(
            heading=heading,
            text=result.answer_markdown or get_abstention_message(language),
            path=PipelinePath.ABSTAIN if abstained else outcome.path,
            citations=_select_citations(
                outcome.chunks,
                result.citation_urls,
                include_citations=request.include_citations,
                confidence=result.confidence,
            ),
            cacheable=result.cacheable,
            confidence=result.confidence,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cost_usd=result.estimated_cost_usd,
            retrieval_ms=outcome.retrieval_ms,
            rerank_ms=outcome.rerank_ms,
        )

    def _iter_parts(
        self,
        parts: Sequence[SubQuery],
        *,
        request: ChatRequest,
        language: LanguageCode,
        effective_model: str,
        use_reranker: bool,
    ) -> Iterator[PartAnswer]:
        """Answer all parts in parallel and yield them in the order asked."""
        pool = ThreadPoolExecutor(max_workers=len(parts))
        try:
            futures = [
                pool.submit(
                    self._answer_part,
                    part,
                    request=request,
                    language=language,
                    effective_model=effective_model,
                    use_reranker=use_reranker,
                )
                for part in parts
            ]
            for future in futures:
                yield future.result()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _stream_parts(
        self,
        *,
        request: ChatRequest,
        request_id: str,
        language: LanguageCode,
        effective_model: str,
        use_reranker: bool,
        outcome: _RetrievalOutcome,
        query_vec: list[float],
        t_start: float,
    ) -> Iterator[str | ChatResponse]:
        """Yield each section as soon as it and all earlier ones are ready, then the response.

        Raises RuntimeError, before yielding anything, when every part failed.
        """
        t_parts = time.perf_counter()
        answers: list[PartAnswer] = []
        held: list[str] = []
        emitted: list[str] = []
        first_ms = 0.0
        for answer in self._iter_parts(
            outcome.parts,
            request=request,
            language=language,
            effective_model=effective_model,
            use_reranker=use_reranker,
        ):
            answers.append(answer)
            held.append(answer.section)
            # Failure notes wait until some part succeeded, so a total outage reads as one.
            if all(a.failed for a in answers):
                continue
            first_ms = first_ms or (time.perf_counter() - t_parts) * 1000.0
            prefix = SECTION_SEPARATOR if emitted else ""
            chunk = prefix + SECTION_SEPARATOR.join(held)
            emitted.append(chunk)
            held = []
            yield chunk

        if not emitted:
            raise RuntimeError("Every part of the message failed.")

        llm_ms = (time.perf_counter() - t_parts) * 1000.0
        combined = LLMResult(
            answer_markdown="".join(emitted),
            citation_urls=[],
            confidence=max(a.confidence for a in answers),
            prompt_tokens=sum(a.prompt_tokens for a in answers),
            completion_tokens=sum(a.completion_tokens for a in answers),
            llm_ms=llm_ms,
            ttft_ms=first_ms,
            estimated_cost_usd=sum(a.cost_usd for a in answers),
            cacheable=all(a.cacheable for a in answers),
        )
        yield self._finalize_response(
            request=request,
            request_id=request_id,
            language=language,
            effective_model=effective_model,
            outcome=replace(
                outcome,
                path=overall_path(answers),
                retrieval_ms=sum(a.retrieval_ms for a in answers),
                rerank_ms=sum(a.rerank_ms for a in answers),
            ),
            llm_result=combined,
            query_vec=query_vec,
            t_start=t_start,
            part_citations=merge_citations(answers) if request.include_citations else [],
        )

    def _prepare_rag_context(
        self,
        *,
        request: ChatRequest,
        request_id: str,
        language: LanguageCode,
        effective_model: str,
        use_reranker: bool,
        t_start: float,
    ) -> tuple[ChatResponse | None, _RetrievalOutcome | None, list[float]]:
        has_history = bool(request.history)
        cache_key = self._cache_model_key(effective_model)
        if not request.bypass_cache and not has_history:
            exact_hit = self._cache.get_exact(request.question, language, cache_key)
            if exact_hit is not None:
                total_ms = (time.perf_counter() - t_start) * 1000.0
                return (
                    _build_cache_hit_response(
                        exact_hit,
                        request_id=request_id,
                        model=effective_model,
                        similarity=1.0,
                        total_ms=total_ms,
                        include_citations=request.include_citations,
                    ),
                    None,
                    [],
                )

        is_followup = _needs_followup_contextualization(request.question, request.history)
        query_vec: list[float] = []
        if not is_followup:
            query_vec = self._get_llm().embed(normalize_aliases(request.question))

        if self._settings.semantic_cache_enabled and not request.bypass_cache and not has_history:
            sem_hit = self._cache.get_semantic(
                query_vec,
                language,
                cache_key,
                self._settings.semantic_cache_threshold,
            )
            if sem_hit is not None:
                cached_resp, sim = sem_hit
                total_ms = (time.perf_counter() - t_start) * 1000.0
                return (
                    _build_cache_hit_response(
                        cached_resp,
                        request_id=request_id,
                        model=effective_model,
                        similarity=sim,
                        total_ms=total_ms,
                        include_citations=request.include_citations,
                    ),
                    None,
                    query_vec,
                )

        outcome = self._retrieve_bilingual(
            question=request.question,
            history=request.history[-4:] if is_followup else [],
            original_vec=query_vec,
            language=language,
            use_reranker=use_reranker,
        )
        if outcome.path == PipelinePath.ABSTAIN:
            total_ms = (time.perf_counter() - t_start) * 1000.0
            abstention = _build_static_response(
                answer_text=get_abstention_message(language),
                language=language,
                request_id=request_id,
                pipeline_path=PipelinePath.ABSTAIN,
                model=effective_model,
                retrieval_ms=outcome.retrieval_ms,
                rerank_ms=outcome.rerank_ms,
                total_ms=total_ms,
                prompt_tokens=outcome.extra_prompt_tokens,
                completion_tokens=outcome.extra_completion_tokens,
                estimated_cost_usd=outcome.extra_cost_usd,
            )
            return abstention, outcome, query_vec

        return None, outcome, query_vec

    def _finalize_response(
        self,
        *,
        request: ChatRequest,
        request_id: str,
        language: LanguageCode,
        effective_model: str,
        outcome: _RetrievalOutcome,
        llm_result: LLMResult,
        query_vec: list[float],
        t_start: float,
        part_citations: list[Citation] | None = None,
    ) -> ChatResponse:
        """Build, and cache when safe, the response for a generated answer.

        `part_citations` is given for multi-question messages, whose sources and
        abstention were already decided part by part.
        """
        effective_path = outcome.path
        if part_citations is None:
            citations = _select_citations(
                outcome.chunks,
                llm_result.citation_urls,
                include_citations=request.include_citations,
                confidence=llm_result.confidence,
            )
            if llm_result.confidence < 0.25 and not llm_result.citation_urls:
                effective_path = PipelinePath.ABSTAIN
        else:
            citations = part_citations
        total_ms = (time.perf_counter() - t_start) * 1000.0
        metrics = TelemetryMetrics(
            request_id=request_id,
            pipeline_path=effective_path,
            model=effective_model,
            retrieval_ms=outcome.retrieval_ms,
            rerank_ms=outcome.rerank_ms,
            llm_ms=llm_result.llm_ms,
            ttft_ms=llm_result.ttft_ms,
            total_ms=total_ms,
            prompt_tokens=llm_result.prompt_tokens + outcome.extra_prompt_tokens,
            completion_tokens=llm_result.completion_tokens + outcome.extra_completion_tokens,
            estimated_cost_usd=llm_result.estimated_cost_usd + outcome.extra_cost_usd,
            cache_hit=False,
            cache_similarity=None,
        )
        response = ChatResponse(
            answer=llm_result.answer_markdown or get_abstention_message(language),
            language=language,
            citations=citations,
            telemetry=metrics,
            created_at=datetime.now(UTC),
        )
        if (
            not request.bypass_cache
            and not request.history
            and llm_result.confidence >= 0.2
            and llm_result.cacheable
            and query_vec
        ):
            self._cache.put(
                request.question,
                language,
                self._cache_model_key(effective_model),
                query_vec,
                response,
            )
        return response

    def ask(
        self,
        request: ChatRequest,
        model_override: str | None = None,
        reranker_override: bool | None = None,
    ) -> ChatResponse:
        """Execute the full adaptive RAG state machine and return a validated ChatResponse."""
        t_start = time.perf_counter()
        request_id = uuid.uuid4().hex
        effective_model = model_override or self._settings.chatbot_model
        use_reranker = (
            self._settings.reranker_enabled if reranker_override is None else reranker_override
        )
        language = request.language_hint or detect_language(
            _drop_injected_instructions(request).question
        )

        with self._tracer.start_as_current_span("chatbot.ask"):
            pre_path, pre_answer = classify_pre_route(request.question, language)
            if pre_path is not None and pre_answer is not None:
                response = _build_static_response(
                    answer_text=pre_answer,
                    language=language,
                    request_id=request_id,
                    pipeline_path=pre_path,
                    model="deterministic-router",
                    total_ms=(time.perf_counter() - t_start) * 1000.0,
                )
                self._telemetry.log(response.telemetry)
                return response

            request = _drop_injected_instructions(request)
            try:
                early_response, outcome, query_vec = self._prepare_rag_context(
                    request=request,
                    request_id=request_id,
                    language=language,
                    effective_model=effective_model,
                    use_reranker=use_reranker,
                    t_start=t_start,
                )
                if early_response is not None:
                    self._telemetry.log(early_response.telemetry)
                    return early_response
                if outcome is None:
                    raise RuntimeError(
                        "RAG context preparation returned neither response nor outcome."
                    )

                if outcome.parts:
                    *_, last = self._stream_parts(
                        request=request,
                        request_id=request_id,
                        language=language,
                        effective_model=effective_model,
                        use_reranker=use_reranker,
                        outcome=outcome,
                        query_vec=query_vec,
                        t_start=t_start,
                    )
                    response = cast(ChatResponse, last)
                else:
                    context = self._build_context(outcome.chunks)
                    llm = self._get_llm()
                    with self._tracer.start_as_current_span("llm_generate"):
                        llm_result = llm.generate_answer(
                            request.question,
                            context,
                            language,
                            model=effective_model,
                            **_history_kwargs(request),
                        )

                    response = self._finalize_response(
                        request=request,
                        request_id=request_id,
                        language=language,
                        effective_model=effective_model,
                        outcome=outcome,
                        llm_result=llm_result,
                        query_vec=query_vec,
                        t_start=t_start,
                    )
            except (OpenAIError, RuntimeError):
                logger.exception(
                    "Upstream failure during RAG execution (request_id=%s)",
                    request_id,
                )
                response = _build_static_response(
                    answer_text=get_upstream_error_message(language),
                    language=language,
                    request_id=request_id,
                    pipeline_path=PipelinePath.ABSTAIN,
                    model=effective_model,
                    total_ms=(time.perf_counter() - t_start) * 1000.0,
                )

            self._telemetry.log(response.telemetry)
            return response

    def _part_events(self, items: Iterator[str | ChatResponse]) -> Iterator[dict[str, object]]:
        """Turn the sections and final response of a multi-question message into SSE events."""
        for item in items:
            if isinstance(item, str):
                yield {"event": "token", "data": {"token": item}}
                continue
            self._telemetry.log(item.telemetry)
            if item.citations:
                yield {
                    "event": "citations",
                    "data": {"citations": [c.model_dump(mode="json") for c in item.citations]},
                }
            yield {"event": "done", "data": item.model_dump(mode="json")}

    def _stream_rag_completion(
        self,
        *,
        request: ChatRequest,
        request_id: str,
        language: LanguageCode,
        effective_model: str,
        use_reranker: bool,
        t_start: float,
    ) -> Iterator[dict[str, object]]:
        early_response, outcome, query_vec = self._prepare_rag_context(
            request=request,
            request_id=request_id,
            language=language,
            effective_model=effective_model,
            use_reranker=use_reranker,
            t_start=t_start,
        )
        if early_response is not None:
            self._telemetry.log(early_response.telemetry)
            yield from _response_to_sse_events(
                early_response,
                include_citations=request.include_citations,
            )
            return
        if outcome is None:
            raise RuntimeError("RAG context preparation returned neither response nor outcome.")

        if outcome.parts:
            yield from self._part_events(
                self._stream_parts(
                    request=request,
                    request_id=request_id,
                    language=language,
                    effective_model=effective_model,
                    use_reranker=use_reranker,
                    outcome=outcome,
                    query_vec=query_vec,
                    t_start=t_start,
                )
            )
            return

        context = self._build_context(outcome.chunks)
        final_result: LLMResult | None = None
        emitted_tokens = False
        llm = self._get_llm()
        token_stream = llm.stream_answer(
            request.question,
            context,
            language,
            model=effective_model,
            **_history_kwargs(request),
        )
        for token_chunk, maybe_result in token_stream:
            if token_chunk:
                emitted_tokens = True
                yield {"event": "token", "data": {"token": token_chunk}}
            if maybe_result is not None:
                final_result = maybe_result

        if final_result is None:
            raise RuntimeError("Streaming completion terminated without final telemetry.")

        response = self._finalize_response(
            request=request,
            request_id=request_id,
            language=language,
            effective_model=effective_model,
            outcome=outcome,
            llm_result=_resolve_used_sources(final_result, outcome.chunks),
            query_vec=query_vec,
            t_start=t_start,
        )
        self._telemetry.log(response.telemetry)
        if not emitted_tokens:
            yield {"event": "token", "data": {"token": response.answer}}
        if request.include_citations and response.citations:
            yield {
                "event": "citations",
                "data": {"citations": [c.model_dump(mode="json") for c in response.citations]},
            }
        yield {
            "event": "done",
            "data": response.model_dump(mode="json"),
        }

    def ask_stream(self, request: ChatRequest) -> Iterator[dict[str, object]]:
        """Stream SSE-ready token, citations, and telemetry dicts for a ChatRequest."""
        t_start = time.perf_counter()
        request_id = uuid.uuid4().hex
        effective_model = self._settings.chatbot_model
        use_reranker = self._settings.reranker_enabled
        language = request.language_hint or detect_language(
            _drop_injected_instructions(request).question
        )

        pre_path, pre_answer = classify_pre_route(request.question, language)
        if pre_path is not None and pre_answer is not None:
            response = _build_static_response(
                answer_text=pre_answer,
                language=language,
                request_id=request_id,
                pipeline_path=pre_path,
                model="deterministic-router",
                total_ms=(time.perf_counter() - t_start) * 1000.0,
            )
            self._telemetry.log(response.telemetry)
            yield from _response_to_sse_events(
                response,
                include_citations=request.include_citations,
            )
            return

        request = _drop_injected_instructions(request)
        try:
            yield from self._stream_rag_completion(
                request=request,
                request_id=request_id,
                language=language,
                effective_model=effective_model,
                use_reranker=use_reranker,
                t_start=t_start,
            )
        except (OpenAIError, RuntimeError):
            logger.exception("Upstream failure during RAG streaming (request_id=%s)", request_id)
            fallback = _build_static_response(
                answer_text=get_upstream_error_message(language),
                language=language,
                request_id=request_id,
                pipeline_path=PipelinePath.ABSTAIN,
                model=effective_model,
                total_ms=(time.perf_counter() - t_start) * 1000.0,
            )
            self._telemetry.log(fallback.telemetry)
            yield from _response_to_sse_events(
                fallback,
                include_citations=request.include_citations,
            )


def get_default_engine(settings: Settings | None = None) -> ChatbotEngine:
    """Return the process-wide ChatbotEngine singleton, or an engine bound to custom settings."""
    global _DEFAULT_ENGINE
    if settings is not None:
        return ChatbotEngine(settings=settings)

    if _DEFAULT_ENGINE is None:
        with _DEFAULT_ENGINE_LOCK:
            if _DEFAULT_ENGINE is None:
                engine = ChatbotEngine()
                atexit.register(engine.close)
                _DEFAULT_ENGINE = engine
    return _DEFAULT_ENGINE

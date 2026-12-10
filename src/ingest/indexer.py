from __future__ import annotations

import asyncio
import logging
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from src.config import Settings, get_settings
from src.ingest.chunker import chunk_page
from src.ingest.scraper import ScrapedPage, scrape_all_pages
from src.retrieval.store import HybridIndexStore
from src.schemas.models import DocumentChunk, LanguageCode
from src.utils.language import detect_language

logger = logging.getLogger(__name__)

_EMBED_BATCH_SIZE = 64
_EMBED_CONCURRENCY = 4
_BGE_M3_PRICE_PER_TOKEN = 0.01 / 1_000_000.0


@dataclass(frozen=True)
class SmokeTestHit:
    """Summary of one post-build smoke query against the new index."""

    query: str
    language: LanguageCode
    hit_count: int
    top_title: str
    top_url: str


@dataclass(frozen=True)
class IngestSummary:
    """End-to-end ingestion, embedding, and atomic swap telemetry."""

    pages_scraped: int
    en_pages: int
    de_pages: int
    total_chunks: int
    fts_count: int
    vector_count: int
    prompt_tokens: int
    estimated_cost_usd: float
    release_dir: Path
    smoke_hits: tuple[SmokeTestHit, ...]


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential_jitter(initial=1.0, max=10.0),
    retry=retry_if_exception_type((APIConnectionError, APITimeoutError, APIStatusError)),
    reraise=True,
)
async def _embed_batch(
    client: AsyncOpenAI,
    model: str,
    texts: Sequence[str],
) -> tuple[list[list[float]], int, float]:
    response = await client.embeddings.create(model=model, input=list(texts))
    ordered = sorted(response.data, key=lambda item: item.index)
    vectors = [list(item.embedding) for item in ordered]

    usage = response.usage
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    raw_cost = getattr(usage, "cost", None)
    if isinstance(raw_cost, (int, float)):
        cost_usd = float(raw_cost)
    else:
        cost_usd = prompt_tokens * _BGE_M3_PRICE_PER_TOKEN
    return vectors, prompt_tokens, cost_usd


async def _embed_all_chunks(
    client: AsyncOpenAI,
    model: str,
    chunks: Sequence[DocumentChunk],
) -> tuple[list[list[float]], int, float]:
    batches = [
        [chunk.text for chunk in chunks[i : i + _EMBED_BATCH_SIZE]]
        for i in range(0, len(chunks), _EMBED_BATCH_SIZE)
    ]
    semaphore = asyncio.Semaphore(_EMBED_CONCURRENCY)

    async def _run(idx: int, batch_texts: list[str]) -> tuple[int, list[list[float]], int, float]:
        async with semaphore:
            vectors, tokens, cost = await _embed_batch(client, model, batch_texts)
            logger.info("Embedded batch %d/%d (%d chunks)", idx + 1, len(batches), len(batch_texts))
            return idx, vectors, tokens, cost

    results = await asyncio.gather(*(_run(idx, batch) for idx, batch in enumerate(batches)))
    results.sort(key=lambda item: item[0])

    all_vectors: list[list[float]] = []
    total_tokens = 0
    total_cost = 0.0
    for _, vecs, tokens, cost in results:
        all_vectors.extend(vecs)
        total_tokens += tokens
        total_cost += cost
    return all_vectors, total_tokens, total_cost


async def _run_smoke_queries(
    store: HybridIndexStore,
    client: AsyncOpenAI,
    embedding_model: str,
    *,
    has_en: bool,
    has_de: bool,
) -> tuple[SmokeTestHit, ...]:
    smoke_queries: list[str] = []
    if has_en:
        smoke_queries.extend(
            [
                "Where can I set the Live conversation timeout in the Widget Editor?",
                "How does Userlike WhatsApp integration work?",
            ]
        )
    if has_de:
        smoke_queries.append(
            "Wie groß dürfen Video- und PDF-Anhänge in einer WhatsApp-Vorlage sein?"
        )
    if not smoke_queries:
        return ()

    vectors, _, _ = await _embed_batch(client, embedding_model, smoke_queries)
    hits: list[SmokeTestHit] = []
    for query, vec in zip(smoke_queries, vectors, strict=True):
        lang = detect_language(query)
        results, _, _ = store.search(query=query, query_vector=vec, language=lang, top_k=3)
        if not results:
            raise RuntimeError(f"Smoke query returned 0 results against data_next: {query!r}")
        top = results[0].chunk
        hits.append(
            SmokeTestHit(
                query=query,
                language=lang,
                hit_count=len(results),
                top_title=top.title,
                top_url=str(top.url),
            )
        )
    return tuple(hits)


def _atomic_swap_release(data_dir: Path, staging_dir: Path, keep_releases: int = 2) -> Path:
    """Promote staging_dir into releases/<ts> and atomically swap data_dir/current."""
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    releases_dir = data_dir / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)

    release_dir = releases_dir / timestamp
    if release_dir.exists():
        shutil.rmtree(release_dir)
    shutil.move(str(staging_dir), str(release_dir))

    tmp_link = data_dir / f".current.tmp.{timestamp}"
    if tmp_link.exists() or tmp_link.is_symlink():
        tmp_link.unlink()
    tmp_link.symlink_to(Path("releases") / timestamp)
    os.replace(tmp_link, data_dir / "current")

    existing = sorted(
        (p for p in releases_dir.iterdir() if p.is_dir()),
        key=lambda p: p.name,
        reverse=True,
    )
    for stale in existing[keep_releases:]:
        shutil.rmtree(stale, ignore_errors=True)

    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)

    return release_dir


def _chunk_pages(pages: Sequence[ScrapedPage]) -> list[DocumentChunk]:
    all_chunks: list[DocumentChunk] = []
    for page in pages:
        all_chunks.extend(chunk_page(page))
    return all_chunks


async def run_ingestion(
    *,
    settings: Settings | None = None,
    limit: int | None = None,
    data_dir_override: Path | None = None,
) -> IngestSummary:
    """Execute full Notaku scrape -> chunk -> embed -> index -> smoke -> atomic swap."""
    cfg = settings or get_settings()
    if not cfg.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY is required to run ingestion embeddings.")

    data_dir = data_dir_override or cfg.data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = data_dir / "data_next"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)

    logger.info("Starting Notaku sitemap scrape (limit=%s)...", limit)
    pages = await scrape_all_pages(limit=limit)
    if not pages:
        raise RuntimeError("No pages were scraped from Notaku sitemaps.")

    en_pages = sum(1 for p in pages if p.language == LanguageCode.EN)
    de_pages = sum(1 for p in pages if p.language == LanguageCode.DE)
    chunks = _chunk_pages(pages)
    if not chunks:
        raise RuntimeError("Chunking produced 0 DocumentChunk records.")
    logger.info(
        "Scraped %d pages (%d EN, %d DE) -> %d chunks",
        len(pages),
        en_pages,
        de_pages,
        len(chunks),
    )

    client_kwargs: dict[str, Any] = {
        "api_key": cfg.openrouter_api_key,
        "base_url": cfg.openrouter_base_url,
        "timeout": max(30.0, cfg.embedding_timeout_seconds * 6),
    }
    async with AsyncOpenAI(**client_kwargs) as client:
        vectors, prompt_tokens, total_cost = await _embed_all_chunks(
            client, cfg.embedding_model, chunks
        )

        with HybridIndexStore(staging_dir, reranker_model=cfg.reranker_model) as store:
            store.upsert_chunks(chunks, vectors)
            fts_count, vector_count = store.count()
            smoke_hits = await _run_smoke_queries(
                store,
                client,
                cfg.embedding_model,
                has_en=en_pages > 0,
                has_de=de_pages > 0,
            )

    release_dir = _atomic_swap_release(data_dir, staging_dir)
    logger.info("Atomic index swap complete -> %s", release_dir)

    return IngestSummary(
        pages_scraped=len(pages),
        en_pages=en_pages,
        de_pages=de_pages,
        total_chunks=len(chunks),
        fts_count=fts_count,
        vector_count=vector_count,
        prompt_tokens=prompt_tokens,
        estimated_cost_usd=total_cost,
        release_dir=release_dir,
        smoke_hits=smoke_hits,
    )

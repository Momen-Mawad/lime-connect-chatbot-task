from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import HttpUrl, TypeAdapter

from src.retrieval.store import HybridIndexStore, reciprocal_rank_fusion
from src.schemas.models import DocumentChunk, LanguageCode, SourceType

_HTTP_URL = TypeAdapter(HttpUrl)


def _make_chunk(
    *,
    chunk_id: str,
    parent_id: str,
    title: str,
    text: str,
    language: LanguageCode = LanguageCode.EN,
    url: str = "https://docs.lime-connect.com/en/widget-editor",
) -> DocumentChunk:
    full_text = f"[Breadcrumb: {title}]\n\n{text}"
    return DocumentChunk(
        chunk_id=chunk_id,
        parent_id=parent_id,
        url=_HTTP_URL.validate_python(url),
        source=SourceType.DOCS,
        language=language,
        title=title,
        section_path=title,
        text=full_text,
        parent_text=full_text + " Full parent section details.",
        content_hash=hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
    )


def test_reciprocal_rank_fusion_merges_and_deduplicates_parents(tmp_path: Path) -> None:
    """RRF scores BM25 + vector ranks deterministically and deduplicates by parent_id."""
    c1_a = _make_chunk(
        chunk_id="chunk_parent1_a",
        parent_id="parent_timeout_01",
        title="Live Conversation Timeout",
        text="Set live conversation timeout under Chat > Advanced in the Widget Editor.",
    )
    c1_b = _make_chunk(
        chunk_id="chunk_parent1_b",
        parent_id="parent_timeout_01",
        title="Live Conversation Timeout",
        text="Bot conversation timeout is configured separately in chatbot settings.",
    )
    c2 = _make_chunk(
        chunk_id="chunk_parent2_a",
        parent_id="parent_files_02",
        title="Chat File Limits",
        text="Customers can upload files up to 100 MB in Lime Connect web chat.",
        url="https://faq.lime-connect.com/en/file-limits",
    )
    c3_de = _make_chunk(
        chunk_id="chunk_parent3_de",
        parent_id="parent_de_only_03",
        title="Offline-Modus",
        text="Texte im Offline-Modus können im Widget-Editor angepasst werden.",
        language=LanguageCode.DE,
        url="https://docs.lime-connect.com/de/widget-editor",
    )

    fused = reciprocal_rank_fusion([c1_a, c1_b, c2], [c2, c1_a], rrf_k=60)
    assert [item.chunk.parent_id for item in fused] == [
        "parent_timeout_01",
        "parent_files_02",
    ]
    assert fused[0].bm25_rank == 1
    assert fused[0].vector_rank == 2
    assert fused[0].score == (1.0 / 61.0) + (1.0 / 62.0)
    assert fused[1].bm25_rank == 3
    assert fused[1].vector_rank == 1

    vectors = [
        [1.0, 0.0, 0.0, 0.0],
        [0.95, 0.05, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
    ]
    with HybridIndexStore(tmp_path / "hybrid_index") as store:
        store.upsert_chunks([c1_a, c1_b, c2, c3_de], vectors)
        assert store.count() == (4, 4)

        results_en, retrieval_ms, rerank_ms = store.search(
            query="Userlike file limits 100 MB",
            query_vector=[0.0, 1.0, 0.0, 0.0],
            language=LanguageCode.EN,
            top_k=5,
            use_reranker=False,
        )
        assert retrieval_ms >= 0.0
        assert rerank_ms == 0.0
        assert len(results_en) == 3
        assert results_en[0].chunk.parent_id == "parent_files_02"
        assert results_en[0].chunk.language == LanguageCode.EN
        assert [item.chunk.parent_id for item in results_en] == [
            "parent_files_02",
            "parent_timeout_01",
            "parent_de_only_03",
        ]
        assert len({item.chunk.parent_id for item in results_en}) == len(results_en)

        results_en_strict, _, _ = store.search(
            query="Userlike file limits 100 MB",
            query_vector=[0.0, 1.0, 0.0, 0.0],
            language=LanguageCode.EN,
            top_k=2,
            use_reranker=False,
        )
        assert len(results_en_strict) == 2
        assert results_en_strict[0].chunk.parent_id == "parent_files_02"
        assert all(item.chunk.language == LanguageCode.EN for item in results_en_strict)

        results_all, _, _ = store.search(
            query="Offline-Modus",
            query_vector=[0.0, 0.0, 1.0, 0.0],
            language=None,
            top_k=5,
            use_reranker=False,
        )
        assert any(item.chunk.parent_id == "parent_de_only_03" for item in results_all)

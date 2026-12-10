from __future__ import annotations

import logging
import sqlite3
import threading
import time
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import HttpUrl, TypeAdapter
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)

from src.schemas.models import (
    DocumentChunk,
    LanguageCode,
    RetrievedChunk,
    SourceType,
)
from src.utils.language import expand_fts_query

logger = logging.getLogger(__name__)

_COLLECTION_NAME = "lime_connect_chunks"
_RRF_K = 60
_CANDIDATE_POOL = 25
_CROSS_LANG_TOP_N = 6
_MAX_CROSS_LANG_SLOTS = 1
_RERANK_CANDIDATES = 15
_MAX_INTRO_CHARS = 900
_HTTP_URL_ADAPTER = TypeAdapter(HttpUrl)

_DDL_CHUNKS = """
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    parent_id TEXT NOT NULL,
    url TEXT NOT NULL,
    source TEXT NOT NULL,
    language TEXT NOT NULL,
    title TEXT NOT NULL,
    section_path TEXT NOT NULL,
    text TEXT NOT NULL,
    parent_text TEXT NOT NULL,
    content_hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_language ON chunks(language);
CREATE INDEX IF NOT EXISTS idx_chunks_parent_id ON chunks(parent_id);
"""

_DDL_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    title,
    section_path,
    text,
    tokenize='unicode61'
);
"""


def _point_uuid(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


def reciprocal_rank_fusion(
    bm25_chunks: Sequence[DocumentChunk],
    vector_chunks: Sequence[DocumentChunk],
    *,
    rrf_k: int = _RRF_K,
    bm25_weight: float = 1.0,
    vector_weight: float = 1.0,
) -> list[RetrievedChunk]:
    """Merge ranked BM25 and vector candidates via RRF and deduplicate by parent_id."""
    chunk_by_id: dict[str, DocumentChunk] = {}
    bm25_ranks: dict[str, int] = {}
    vector_ranks: dict[str, int] = {}
    scores: dict[str, float] = {}

    for rank, chunk in enumerate(bm25_chunks, start=1):
        chunk_by_id[chunk.chunk_id] = chunk
        bm25_ranks[chunk.chunk_id] = rank
        scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + bm25_weight / (rrf_k + rank)

    for rank, chunk in enumerate(vector_chunks, start=1):
        chunk_by_id[chunk.chunk_id] = chunk
        vector_ranks[chunk.chunk_id] = rank
        scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + vector_weight / (rrf_k + rank)

    ranked = sorted(
        chunk_by_id.values(),
        key=lambda c: (-scores[c.chunk_id], bm25_ranks.get(c.chunk_id, 9999)),
    )

    deduped: list[RetrievedChunk] = []
    seen_parents: set[str] = set()
    for chunk in ranked:
        if chunk.parent_id in seen_parents:
            continue
        seen_parents.add(chunk.parent_id)
        deduped.append(
            RetrievedChunk(
                chunk=chunk,
                score=scores[chunk.chunk_id],
                bm25_rank=bm25_ranks.get(chunk.chunk_id),
                vector_rank=vector_ranks.get(chunk.chunk_id),
                rerank_score=None,
            )
        )
    return deduped


def _row_to_chunk(row: tuple[str, str, str, str, str, str, str, str, str, str]) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=row[0],
        parent_id=row[1],
        url=_HTTP_URL_ADAPTER.validate_python(row[2]),
        source=SourceType(row[3]),
        language=LanguageCode(row[4]),
        title=row[5],
        section_path=row[6],
        text=row[7],
        parent_text=row[8],
        content_hash=row[9],
    )


class HybridIndexStore:
    """Embedded SQLite FTS5 + Qdrant Local hybrid retrieval store."""

    def __init__(
        self,
        index_dir: Path,
        reranker_model: str = "ms-marco-MultiBERT-L-12",
    ) -> None:
        self.index_dir = index_dir
        self.reranker_model = reranker_model
        self.index_dir.mkdir(parents=True, exist_ok=True)

        self._sqlite_path = self.index_dir / "fts.sqlite"
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self._sqlite_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.executescript(_DDL_CHUNKS)
        self._conn.executescript(_DDL_FTS)
        self._conn.commit()

        self._qdrant = QdrantClient(path=str(self.index_dir / "qdrant"))
        self._ranker: Any = None

    def close(self) -> None:
        """Close SQLite and Qdrant Local handles cleanly."""
        with self._lock:
            self._conn.close()
            self._qdrant.close()

    def __enter__(self) -> HybridIndexStore:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _ensure_collection(self, vector_size: int) -> None:
        if self._qdrant.collection_exists(_COLLECTION_NAME):
            return
        self._qdrant.create_collection(
            collection_name=_COLLECTION_NAME,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
        )

    def upsert_chunks(
        self,
        chunks: Sequence[DocumentChunk],
        vectors: Sequence[list[float]],
    ) -> None:
        """Idempotently store chunks and dense vectors in SQLite FTS5 and Qdrant."""
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have identical lengths.")
        if not chunks:
            return

        self._ensure_collection(len(vectors[0]))

        with self._conn:
            for chunk in chunks:
                self._conn.execute(
                    """
                    INSERT INTO chunks (
                        chunk_id, parent_id, url, source, language,
                        title, section_path, text, parent_text, content_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chunk_id) DO UPDATE SET
                        parent_id=excluded.parent_id,
                        url=excluded.url,
                        source=excluded.source,
                        language=excluded.language,
                        title=excluded.title,
                        section_path=excluded.section_path,
                        text=excluded.text,
                        parent_text=excluded.parent_text,
                        content_hash=excluded.content_hash
                    """,
                    (
                        chunk.chunk_id,
                        chunk.parent_id,
                        str(chunk.url),
                        chunk.source.value,
                        chunk.language.value,
                        chunk.title,
                        chunk.section_path,
                        chunk.text,
                        chunk.parent_text,
                        chunk.content_hash,
                    ),
                )
                self._conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (chunk.chunk_id,))
                self._conn.execute(
                    "INSERT INTO chunks_fts (chunk_id, title, section_path, text) "
                    "VALUES (?, ?, ?, ?)",
                    (chunk.chunk_id, chunk.title, chunk.section_path, chunk.text),
                )

        points = [
            PointStruct(
                id=_point_uuid(chunk.chunk_id),
                vector=vector,
                payload={
                    "chunk_id": chunk.chunk_id,
                    "parent_id": chunk.parent_id,
                    "lang": chunk.language.value,
                    "source": chunk.source.value,
                    "url": str(chunk.url),
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]

        batch_size = 256
        for start in range(0, len(points), batch_size):
            self._qdrant.upsert(
                collection_name=_COLLECTION_NAME,
                points=points[start : start + batch_size],
                wait=True,
            )

    def count(self) -> tuple[int, int]:
        """Return (fts_chunk_count, vector_chunk_count)."""
        row = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()
        fts_count = int(row[0]) if row else 0
        if not self._qdrant.collection_exists(_COLLECTION_NAME):
            return fts_count, 0
        vector_count = int(self._qdrant.count(collection_name=_COLLECTION_NAME, exact=True).count)
        return fts_count, vector_count

    def _search_bm25(
        self,
        query: str,
        language: LanguageCode | None,
        limit: int,
    ) -> list[DocumentChunk]:
        fts_query = expand_fts_query(query)
        if not fts_query:
            return []

        sql = """
            SELECT
                c.chunk_id, c.parent_id, c.url, c.source, c.language,
                c.title, c.section_path, c.text, c.parent_text, c.content_hash
            FROM chunks_fts f
            JOIN chunks c ON c.chunk_id = f.chunk_id
            WHERE chunks_fts MATCH ?
        """
        params: list[object] = [fts_query]
        if language is not None:
            sql += " AND c.language = ?"
            params.append(language.value)
        sql += " ORDER BY bm25(chunks_fts, 3.0, 2.0, 1.0) ASC LIMIT ?"
        params.append(limit)

        try:
            rows = self._conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError as exc:
            logger.warning("FTS5 query failed (%s): %s", fts_query, exc)
            return []

        return [_row_to_chunk(row) for row in rows]

    def _fetch_chunks_by_ids(self, chunk_ids: Sequence[str]) -> dict[str, DocumentChunk]:
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        rows = self._conn.execute(
            f"""
            SELECT
                chunk_id, parent_id, url, source, language,
                title, section_path, text, parent_text, content_hash
            FROM chunks
            WHERE chunk_id IN ({placeholders})
            """,
            tuple(chunk_ids),
        ).fetchall()
        return {row[0]: _row_to_chunk(row) for row in rows}

    def page_intros(self, urls: Sequence[str]) -> dict[str, tuple[str, str]]:
        """Map each URL to (parent_id, text) of its first section, when that one is short.

        A page's opening usually says what it covers and how to get there, which its
        later sections take for granted.
        """
        intros: dict[str, tuple[str, str]] = {}
        with self._lock:
            for url in urls:
                row = self._conn.execute(
                    "SELECT parent_id, parent_text FROM chunks "
                    "WHERE url = ? ORDER BY rowid LIMIT 1",
                    (url,),
                ).fetchone()
                if row is not None and len(str(row[1])) <= _MAX_INTRO_CHARS:
                    intros[url] = (str(row[0]), str(row[1]))
        return intros

    def _search_vector(
        self,
        query_vector: list[float],
        language: LanguageCode | None,
        limit: int,
    ) -> list[DocumentChunk]:
        if not query_vector or not self._qdrant.collection_exists(_COLLECTION_NAME):
            return []

        query_filter = (
            Filter(must=[FieldCondition(key="lang", match=MatchValue(value=language.value))])
            if language is not None
            else None
        )
        response = self._qdrant.query_points(
            collection_name=_COLLECTION_NAME,
            query=query_vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        ordered_ids: list[str] = []
        for point in response.points:
            payload = point.payload or {}
            cid = payload.get("chunk_id")
            if isinstance(cid, str):
                ordered_ids.append(cid)

        chunk_map = self._fetch_chunks_by_ids(ordered_ids)
        return [chunk_map[cid] for cid in ordered_ids if cid in chunk_map]

    @staticmethod
    def _import_flashrank() -> tuple[Any, Any]:
        from flashrank import (  # type: ignore[import-untyped]  # - flashrank has no py.typed
            Ranker,
            RerankRequest,
        )

        return Ranker, RerankRequest

    def _get_ranker(self) -> Any:
        if self._ranker is None:
            ranker_cls, _ = self._import_flashrank()
            cache_dir = Path("/tmp/flashrank_cache")
            self._ranker = ranker_cls(model_name=self.reranker_model, cache_dir=str(cache_dir))
        return self._ranker

    def _rerank_candidates(
        self,
        query: str,
        candidates: list[RetrievedChunk],
    ) -> list[RetrievedChunk]:
        _, rerank_request_cls = self._import_flashrank()
        ranker = self._get_ranker()
        passages = [{"id": item.chunk.chunk_id, "text": item.chunk.text} for item in candidates]
        ranked = ranker.rerank(rerank_request_cls(query=query, passages=passages))
        score_by_id = {str(entry["id"]): float(entry["score"]) for entry in ranked}

        updated = [
            item.model_copy(update={"rerank_score": score_by_id.get(item.chunk.chunk_id, 0.0)})
            for item in candidates
        ]
        updated.sort(key=lambda item: item.rerank_score or 0.0, reverse=True)
        return updated

    def search(
        self,
        query: str,
        query_vector: list[float],
        language: LanguageCode | None,
        top_k: int = 8,
        use_reranker: bool = False,
    ) -> tuple[list[RetrievedChunk], float, float]:
        """Run hybrid BM25 + dense retrieval, RRF merge, parent dedup, and optional rerank."""
        t0 = time.perf_counter()
        with self._lock:
            bm25_hits = self._search_bm25(query, language, limit=_CANDIDATE_POOL)
            vector_hits = self._search_vector(query_vector, language, limit=_CANDIDATE_POOL)
            global_hits = (
                self._search_vector(query_vector, None, limit=_CROSS_LANG_TOP_N)
                if language is not None and top_k > 2
                else []
            )
        fused = reciprocal_rank_fusion(
            bm25_hits,
            vector_hits,
            rrf_k=_RRF_K,
            bm25_weight=1.0,
            vector_weight=1.2,
        )

        cross_items: list[RetrievedChunk] = []
        if language is not None and top_k > 2:
            seen_parents = {item.chunk.parent_id for item in fused[: top_k - _MAX_CROSS_LANG_SLOTS]}
            for rank, chunk in enumerate(global_hits, start=1):
                if chunk.language == language or chunk.parent_id in seen_parents:
                    continue
                seen_parents.add(chunk.parent_id)
                cross_items.append(
                    RetrievedChunk(
                        chunk=chunk,
                        score=1.0 / (_RRF_K + rank),
                        bm25_rank=None,
                        vector_rank=rank,
                        rerank_score=None,
                    )
                )
                if len(cross_items) >= _MAX_CROSS_LANG_SLOTS:
                    break
        retrieval_ms = (time.perf_counter() - t0) * 1000.0

        rerank_ms = 0.0
        if use_reranker and fused:
            t_rerank = time.perf_counter()
            with self._lock:
                head = self._rerank_candidates(query, fused[:_RERANK_CANDIDATES])
            fused = head + fused[_RERANK_CANDIDATES:]
            rerank_ms = (time.perf_counter() - t_rerank) * 1000.0

        primary_slots = max(1, top_k - len(cross_items))
        return fused[:primary_slots] + cross_items, retrieval_ms, rerank_ms

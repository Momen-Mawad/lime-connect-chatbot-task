from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from src.schemas.models import ChatResponse, LanguageCode

DEFAULT_CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
DEFAULT_MAX_CACHE_ROWS = 2000

_DDL_CACHE = """
CREATE TABLE IF NOT EXISTS query_cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    normalized_query TEXT NOT NULL,
    language TEXT NOT NULL,
    model TEXT NOT NULL,
    embedding BLOB NOT NULL,
    response_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cache_exact
    ON query_cache(normalized_query, language, model);
CREATE INDEX IF NOT EXISTS idx_cache_lang_model
    ON query_cache(language, model, expires_at);
"""


def normalize_query(question: str) -> str:
    """Lowercase, trim, and collapse internal whitespace for exact cache matching."""
    return " ".join(question.lower().split())


def _cosine_similarity(query_vec: np.ndarray, candidate_blob: bytes) -> float:
    candidate = np.frombuffer(candidate_blob, dtype=np.float32)
    if candidate.shape != query_vec.shape or candidate.size == 0:
        return 0.0
    q_norm = float(np.linalg.norm(query_vec))
    c_norm = float(np.linalg.norm(candidate))
    if q_norm == 0.0 or c_norm == 0.0:
        return 0.0
    return float(np.dot(query_vec, candidate) / (q_norm * c_norm))


class QueryCache:
    """SQLite-backed exact and semantic query cache with TTL."""

    def __init__(
        self,
        db_path: Path,
        ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        max_rows: int = DEFAULT_MAX_CACHE_ROWS,
    ) -> None:
        self.db_path = db_path
        self.ttl_seconds = ttl_seconds
        self.max_rows = max(1, max_rows)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.executescript(_DDL_CACHE)
        self._conn.commit()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    def __enter__(self) -> QueryCache:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def get_exact(
        self,
        question: str,
        language: LanguageCode,
        model: str,
    ) -> ChatResponse | None:
        """Return a non-expired cached response for an exact normalized query."""
        norm = normalize_query(question)
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT response_json
                FROM query_cache
                WHERE normalized_query = ?
                  AND language = ?
                  AND model = ?
                  AND expires_at > ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (norm, language.value, model, now),
            ).fetchone()
        if row is None:
            return None
        return ChatResponse.model_validate_json(str(row[0]))

    def get_semantic(
        self,
        query_vector: Sequence[float],
        language: LanguageCode,
        model: str,
        threshold: float,
    ) -> tuple[ChatResponse, float] | None:
        """Find the highest-similarity cached response above the cosine threshold."""
        if not query_vector:
            return None

        q_vec = np.asarray(query_vector, dtype=np.float32)
        now = time.time()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT embedding, response_json
                FROM query_cache
                WHERE language = ?
                  AND model = ?
                  AND expires_at > ?
                """,
                (language.value, model, now),
            ).fetchall()

        best_sim = -1.0
        best_json: str | None = None
        for blob, response_json in rows:
            sim = _cosine_similarity(q_vec, bytes(blob))
            if sim > best_sim:
                best_sim = sim
                best_json = str(response_json)

        if best_json is None or best_sim < threshold:
            return None
        clamped_sim = min(1.0, max(0.0, best_sim))
        return ChatResponse.model_validate_json(best_json), clamped_sim

    def put(
        self,
        question: str,
        language: LanguageCode,
        model: str,
        query_vector: Sequence[float],
        response: ChatResponse,
    ) -> None:
        """Persist a query embedding and serialized response with TTL."""
        norm = normalize_query(question)
        now = time.time()
        expires_at = now + self.ttl_seconds
        embedding_blob = np.asarray(query_vector, dtype=np.float32).tobytes()
        response_json = response.model_dump_json()

        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM query_cache WHERE expires_at <= ?",
                (now,),
            )
            self._conn.execute(
                """
                DELETE FROM query_cache
                WHERE normalized_query = ? AND language = ? AND model = ?
                """,
                (norm, language.value, model),
            )
            self._conn.execute(
                """
                INSERT INTO query_cache (
                    normalized_query, language, model, embedding,
                    response_json, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    norm,
                    language.value,
                    model,
                    embedding_blob,
                    response_json,
                    now,
                    expires_at,
                ),
            )
            self._conn.execute(
                """
                DELETE FROM query_cache
                WHERE id NOT IN (
                    SELECT id FROM query_cache
                    ORDER BY created_at DESC, id DESC
                    LIMIT ?
                )
                """,
                (self.max_rows,),
            )

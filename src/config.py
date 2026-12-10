from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    chatbot_model: str = "openai/gpt-6-luna"
    embedding_model: str = "baai/bge-m3"
    reranker_enabled: bool = False
    reranker_model: str = "ms-marco-MultiBERT-L-12"
    demo_access_password: str = ""
    cookie_secret: str = ""
    data_dir: Path = Path("./data")
    state_dir: Path | None = None
    otel_exporter_otlp_endpoint: str = ""
    retrieval_top_k: int = 12
    cross_language_slots: int = 4
    confidence_threshold: float = 0.028
    abstention_threshold: float = 0.008
    # Off by default: two questions can embed almost identically and still need different
    # answers. Exact-match caching is always on.
    semantic_cache_enabled: bool = False
    semantic_cache_threshold: float = 0.96
    llm_timeout_seconds: float = 25.0
    rewrite_timeout_seconds: float = 8.0
    embedding_timeout_seconds: float = 5.0

    @field_validator("state_dir", mode="before")
    @classmethod
    def _normalize_empty_state_dir(_cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def resolved_state_dir(self) -> Path:
        """Return writable state directory for SQLite cache/telemetry, defaulting to data_dir."""
        return self.state_dir if self.state_dir is not None else self.data_dir


def resolve_index_dir(data_dir: Path) -> Path:
    """Resolve the active index directory, preferring the atomic `current` symlink."""
    current_dir = data_dir / "current"
    if current_dir.exists() and current_dir.is_dir():
        return current_dir
    return data_dir


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings instance."""
    return Settings()

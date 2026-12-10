"""Streamed answers cite only the passages the model marked, and the marker never leaks."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.config import Settings
from src.rag.llm_client import (
    LLMResult,
    OpenRouterClient,
    _build_streaming_messages,
    _build_structured_messages,
)
from src.rag.source_marker import SourceMarkerFilter
from src.schemas.models import (
    ChatRequest,
    LanguageCode,
    PipelinePath,
    RetrievedChunk,
    SearchQueries,
)
from tests.unit.test_state_machine import (
    _FakeLLMClient,
    _FakeStore,
    _make_engine,
    _sample_retrieved_chunk,
)

_QUESTION = "How do I set live conversation timeout?"
_ANSWER = "Open the [settings](https://docs.lime-connect.com/en/a) page.\n\n- Save [1] it."


def _split(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


def _run_filter(parts: Sequence[str]) -> tuple[str, SourceMarkerFilter]:
    marker = SourceMarkerFilter()
    emitted = [marker.feed(part) for part in parts]
    emitted.append(marker.finish())
    return "".join(emitted), marker


@pytest.mark.parametrize("size", range(1, 25))
@pytest.mark.parametrize(
    "line", ["[[SOURCES: 1, 3]]", "[[sources:1,3]]", "[SOURCES: 1, 3]", "[[SOURCES: 1, 3]]\n"]
)
def test_marker_split_across_chunks_is_removed_and_parsed(size: int, line: str) -> None:
    text, marker = _run_filter(_split(f"{_ANSWER}\n\n{line}", size))
    assert text == _ANSWER
    assert marker.found is True
    assert marker.sources == (1, 3)


@pytest.mark.parametrize("size", [1, 4, 100])
def test_marker_never_appears_in_any_intermediate_output(size: int) -> None:
    marker = SourceMarkerFilter()
    seen = ""
    for part in _split(f"{_ANSWER}\n\n[[SOURCES: 2]]", size):
        seen += marker.feed(part)
        assert _ANSWER.startswith(seen)


@pytest.mark.parametrize("size", [1, 7, 100])
def test_none_marker_reports_no_sources(size: int) -> None:
    text, marker = _run_filter(_split("Not documented.\n[[SOURCES: none]]", size))
    assert text == "Not documented."
    assert marker.found is True
    assert marker.sources == ()


@pytest.mark.parametrize(
    "answer",
    [_ANSWER, "Use [[double brackets]] here.", "See [Source Code](x) now.", "Ends with ["],
)
@pytest.mark.parametrize("size", [1, 3, 100])
def test_ordinary_brackets_pass_through(answer: str, size: int) -> None:
    text, marker = _run_filter(_split(answer, size))
    assert text == answer
    assert marker.found is False


@pytest.mark.parametrize("tail", ["[[SOURCES: 1, ", "[[SOUR", "[[SOURCES: 1]"])
def test_truncated_marker_is_dropped(tail: str) -> None:
    text, marker = _run_filter(_split(f"Answer.\n\n{tail}", 2))
    assert text == "Answer."
    assert marker.sources == ()


class _StreamingLLM(OpenRouterClient):
    """Real stream parsing over canned deltas; everything else is offline."""

    def __init__(self, reply: str) -> None:
        super().__init__(Settings(openrouter_api_key="test-key"))
        self.reply = reply
        self.stream_calls = 0

    def _open_stream(self, target_model: str, messages: Any) -> Any:
        self.stream_calls += 1
        return [
            SimpleNamespace(
                usage=None,
                choices=[SimpleNamespace(delta=SimpleNamespace(content=part))],
            )
            for part in _split(self.reply, 3)
        ]

    def embed(self, text: str) -> list[float]:
        return [1.0, 0.0, 0.0]

    def rewrite_query(
        self, question: str, language: LanguageCode, history: Sequence[Any] = ()
    ) -> tuple[SearchQueries, int, int, float]:
        return SearchQueries(), 0, 0, 0.0


def _chunk(index: int, url_slug: str | None = None) -> RetrievedChunk:
    base = _sample_retrieved_chunk(score=0.032, parent_id=f"parent_{index}")
    url = f"https://docs.lime-connect.com/en/{url_slug or index}"
    return base.model_copy(update={"chunk": base.chunk.model_copy(update={"url": url})})


def _stream(
    tmp_path: Path, reply: str, chunks: list[RetrievedChunk]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], _StreamingLLM]:
    """Ask the same question twice and return both event lists."""
    llm = _StreamingLLM(reply)
    engine = _make_engine(tmp_path, store=_FakeStore([chunks, chunks]), llm=llm)  # type: ignore[arg-type]  # - offline client
    try:
        first: list[Any] = list(engine.ask_stream(ChatRequest(question=_QUESTION)))
        second: list[Any] = list(engine.ask_stream(ChatRequest(question=_QUESTION)))
    finally:
        engine.close()
    return first, second, llm


def _tokens(events: list[dict[str, Any]]) -> str:
    return "".join(e["data"]["token"] for e in events if e["event"] == "token")


def _cited(events: list[dict[str, Any]]) -> list[str]:
    return [str(c["url"]).rsplit("/", 1)[1] for c in events[-1]["data"]["citations"]]


def test_stream_cites_only_marked_sources_and_caches_clean_text(tmp_path: Path) -> None:
    chunks = [_chunk(i) for i in range(1, 6)]
    first, second, llm = _stream(tmp_path, "The answer.\n\n[[SOURCES: 4]]", chunks)

    assert _tokens(first) == "The answer."
    assert first[-1]["data"]["answer"] == "The answer."
    assert _cited(first) == ["4"]
    assert [e["event"] for e in first].count("citations") == 1

    assert second[-1]["data"]["telemetry"]["cache_hit"] is True
    assert _tokens(second) == "The answer."
    assert _cited(second) == ["4"]
    assert llm.stream_calls == 1


def test_stream_citations_are_deduped_by_url_and_capped_at_three(tmp_path: Path) -> None:
    chunks = [_chunk(1, "a"), _chunk(2, "a"), _chunk(3, "b"), _chunk(4, "c"), _chunk(5, "d")]
    first, _, _ = _stream(tmp_path, "Ok.\n[[SOURCES: 2, 1, 99, 3, 4, 5]]", chunks)
    assert _cited(first) == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("reply", "path"),
    [
        ("Not documented.\n[[SOURCES: none]]", PipelinePath.ABSTAIN),
        ("An answer without a marker.", PipelinePath.FAST_PATH),
        ("Only an invalid number.\n[[SOURCES: 42]]", PipelinePath.FAST_PATH),
    ],
    ids=["abstains", "no-marker", "invalid-number"],
)
def test_stream_without_used_sources_shows_none_and_is_not_cached(
    tmp_path: Path, reply: str, path: PipelinePath
) -> None:
    first, second, llm = _stream(tmp_path, reply, [_chunk(1), _chunk(2)])
    assert _cited(first) == []
    assert "citations" not in [e["event"] for e in first]
    assert "[[" not in _tokens(first)
    assert first[-1]["data"]["telemetry"]["pipeline_path"] == path.value
    assert second[-1]["data"]["telemetry"]["cache_hit"] is False
    assert llm.stream_calls == 2


def test_sync_answer_without_citation_urls_has_no_fallback_sources(tmp_path: Path) -> None:
    llm = _FakeLLMClient()
    engine = _make_engine(tmp_path, store=_FakeStore([[_chunk(1), _chunk(2)]]), llm=llm)
    try:
        response = engine.ask(ChatRequest(question=_QUESTION))
    finally:
        engine.close()
    assert response.citations == []


def test_only_the_streaming_prompt_asks_for_the_marker() -> None:
    streaming = _build_streaming_messages("q", "c", LanguageCode.EN)
    structured = _build_structured_messages("q", "c", LanguageCode.EN)
    assert "[[SOURCES:" in str(streaming[0]["content"])
    assert "[[SOURCES" not in str(structured[0]["content"])


def test_stream_result_defaults_keep_sync_results_cacheable() -> None:
    result = LLMResult("a", [], 0.9, 1, 1, 1.0, 1.0, 0.0)
    assert result.cacheable is True
    assert result.used_sources == ()

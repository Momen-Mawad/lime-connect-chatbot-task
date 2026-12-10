"""Every question is searched in English and German; stale cached answers are never served."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.config import Settings
from src.rag import engine as engine_module
from src.rag.engine import _merge_bilingual_results
from src.rag.llm_client import LLMResult, OpenRouterClient, _build_grounding_rules
from src.schemas.models import (
    ChatRequest,
    ChatTurn,
    LanguageCode,
    PipelinePath,
    SearchQueries,
)
from tests.unit.test_state_machine import (
    _FakeLLMClient,
    _FakeStore,
    _make_engine,
    _sample_retrieved_chunk,
)

_QUESTION = "How do I set live conversation timeout?"
_EN_QUERY = "english search query"
_DE_QUERY = "deutsche Suchanfrage"


class _BilingualLLM(_FakeLLMClient):
    def __init__(self, *, rewrite_error: Exception | None = None) -> None:
        super().__init__()
        self._rewrite_error = rewrite_error
        self.rewrite_histories: list[list[ChatTurn]] = []

    def rewrite_query(
        self,
        question: str,
        language: LanguageCode,
        history: Sequence[ChatTurn] = (),
    ) -> tuple[SearchQueries, int, int, float]:
        self.rewrite_calls += 1
        self.rewrite_histories.append(list(history))
        if self._rewrite_error is not None:
            raise self._rewrite_error
        return SearchQueries(en=_EN_QUERY, de=_DE_QUERY), 25, 10, 0.00001

    def stream_answer(
        self,
        question: str,
        context: str,
        language: LanguageCode,
        model: str | None = None,
        history: Sequence[ChatTurn] = (),
    ) -> Iterator[tuple[str, LLMResult | None]]:
        result = self.generate_answer(question, context, language, model, history)
        yield result.answer_markdown, None
        yield "", result


def _store(times: int = 1) -> _FakeStore:
    return _FakeStore([[_sample_retrieved_chunk(score=0.032)] for _ in range(times * 3)])


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            _QUESTION,
            [(_QUESTION, LanguageCode.EN), (_EN_QUERY, LanguageCode.EN), (_DE_QUERY, "de")],
        ),
        (
            "Wie kann ich das Timeout für Chats einstellen?",
            [
                ("Wie kann ich das Timeout für Chats einstellen?", LanguageCode.DE),
                (_DE_QUERY, LanguageCode.DE),
                (_EN_QUERY, LanguageCode.EN),
            ],
        ),
    ],
)
def test_every_question_searches_original_plus_both_languages(
    tmp_path: Path, question: str, expected: list[tuple[str, LanguageCode]]
) -> None:
    store, llm = _store(), _BilingualLLM()
    engine = _make_engine(tmp_path, store=store, llm=llm)
    try:
        response = engine.ask(ChatRequest(question=question))
        assert store.calls == expected
        assert llm.rewrite_calls == 1
        assert llm.generate_calls == 1
        assert response.language == expected[0][1]
    finally:
        engine.close()


def test_streaming_path_searches_both_languages(tmp_path: Path) -> None:
    store, llm = _store(), _BilingualLLM()
    engine = _make_engine(tmp_path, store=store, llm=llm)
    try:
        events = list(engine.ask_stream(ChatRequest(question=_QUESTION)))
        assert events[-1]["event"] == "done"
        assert [query for query, _ in store.calls] == [_QUESTION, _EN_QUERY, _DE_QUERY]
        assert llm.rewrite_calls == 1
    finally:
        engine.close()


def test_followup_uses_one_rewrite_call_with_history(tmp_path: Path) -> None:
    store, llm = _store(), _BilingualLLM()
    engine = _make_engine(tmp_path, store=store, llm=llm)
    history = [ChatTurn(role="user", content="Who is Lime Connect?")]
    try:
        engine.ask(ChatRequest(question="tell me more about it?", history=history))
        assert llm.rewrite_calls == 1
        assert llm.rewrite_histories == [history]
        assert store.calls == [(_EN_QUERY, LanguageCode.EN), (_DE_QUERY, LanguageCode.DE)]
    finally:
        engine.close()


@pytest.mark.parametrize("history", [[], [ChatTurn(role="user", content="Who is Lime Connect?")]])
def test_rewrite_failure_is_logged_and_original_query_is_used(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, history: list[ChatTurn]
) -> None:
    store = _store()
    llm = _BilingualLLM(rewrite_error=RuntimeError("rewrite down"))
    engine = _make_engine(tmp_path, store=store, llm=llm)
    try:
        with caplog.at_level(logging.WARNING, logger=engine_module.__name__):
            response = engine.ask(ChatRequest(question="tell me more about it?", history=history))
        assert store.calls == [("tell me more about it?", LanguageCode.EN)]
        assert llm.generate_calls == 1
        assert response.telemetry.pipeline_path == PipelinePath.FAST_PATH
        assert "Query rewrite failed" in caplog.text
    finally:
        engine.close()


def test_merge_reserves_room_for_other_language_pages_and_dedupes_parents() -> None:
    same = [_sample_retrieved_chunk(score=0.03, parent_id=f"parent_en_{i}") for i in range(12)]
    other = [
        _sample_retrieved_chunk(score=0.03, parent_id=f"parent_de_{i}", language=LanguageCode.DE)
        for i in range(6)
    ]
    merged = _merge_bilingual_results(
        [same, same[::-1], other], LanguageCode.EN, top_k=12, cross_language_slots=4
    )
    parents = [item.chunk.parent_id for item in merged]
    assert len(parents) == len(set(parents)) == 12
    assert [p for p in parents if p.startswith("parent_de_")] == [
        f"parent_de_{i}" for i in range(4)
    ]
    # Both same-language result lists contribute their best hits.
    assert {"parent_en_0", "parent_en_11"} <= set(parents)


def test_merge_fills_unused_slots_from_the_other_side() -> None:
    same = [_sample_retrieved_chunk(score=0.03, parent_id=f"parent_en_{i}") for i in range(10)]
    only_same = _merge_bilingual_results([same], LanguageCode.EN, top_k=8, cross_language_slots=3)
    assert len(only_same) == 8

    other = [
        _sample_retrieved_chunk(score=0.03, parent_id=f"parent_de_{i}", language=LanguageCode.DE)
        for i in range(10)
    ]
    mostly_other = _merge_bilingual_results(
        [same[:2], other], LanguageCode.EN, top_k=8, cross_language_slots=3
    )
    assert len(mostly_other) == 8


@pytest.mark.parametrize("changed", ["pipeline", "index"])
@pytest.mark.parametrize(
    "second_question",
    [_QUESTION, "Where do I set live conversation timeout?"],
    ids=["exact", "semantic"],
)
def test_cached_answers_are_not_served_after_pipeline_or_index_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    changed: str,
    second_question: str,
) -> None:
    (tmp_path / "releases" / "r1").mkdir(parents=True)
    (tmp_path / "releases" / "r2").mkdir()
    current = tmp_path / "current"
    current.symlink_to(Path("releases") / "r1")

    first = _make_engine(tmp_path, store=_store(), llm=_BilingualLLM(), semantic_cache=True)
    try:
        first.ask(ChatRequest(question=_QUESTION))
        assert first.ask(ChatRequest(question=second_question)).telemetry.cache_hit is True
    finally:
        first.close()

    if changed == "pipeline":
        monkeypatch.setattr(engine_module, "PIPELINE_VERSION", "next-version")
    else:
        current.unlink()
        current.symlink_to(Path("releases") / "r2")

    llm = _BilingualLLM()
    second = _make_engine(tmp_path, store=_store(), llm=llm, semantic_cache=True)
    try:
        response = second.ask(ChatRequest(question=second_question))
        assert response.telemetry.cache_hit is False
        assert llm.generate_calls == 1
    finally:
        second.close()


def _client_replying(content: str) -> tuple[OpenRouterClient, list[Any]]:
    calls: list[Any] = []

    def create(**kwargs: Any) -> Any:
        calls.append(kwargs)
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)

    client = OpenRouterClient(Settings(openrouter_api_key="test-key"))
    client._client = SimpleNamespace(  # type: ignore[assignment]  # - offline fake
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    return client, calls


def test_rewrite_query_returns_both_queries_from_one_call() -> None:
    client, calls = _client_replying('```json\n{"en": "file size", "de": "Dateigröße"}\n```')
    history = [ChatTurn(role="user", content="Can visitors upload files?")]
    queries, *_ = client.rewrite_query("how big?", LanguageCode.EN, history)
    assert queries == SearchQueries(en="file size", de="Dateigröße")
    assert len(calls) == 1
    assert "Can visitors upload files?" in calls[0]["messages"][-1]["content"]


@pytest.mark.parametrize("content", ["not json", "[1, 2]", '{"en": 5}'])
def test_rewrite_query_logs_and_returns_nothing_on_unusable_output(
    content: str, caplog: pytest.LogCaptureFixture
) -> None:
    client, _ = _client_replying(content)
    queries, *_ = client.rewrite_query("q", LanguageCode.EN)
    assert queries == SearchQueries()
    assert "unusable" in caplog.text


@pytest.mark.parametrize("language", list(LanguageCode))
def test_prompt_asks_for_complete_answers(language: LanguageCode) -> None:
    rules = _build_grounding_rules(language)
    assert "every part of the question" in rules
    assert "limits, exceptions, and workarounds" in rules

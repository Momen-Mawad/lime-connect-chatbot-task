"""A retrieved section is shown to the model with its page's short introduction."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

from pydantic import HttpUrl, TypeAdapter

from src.retrieval.store import HybridIndexStore
from src.schemas.models import ChatRequest, DocumentChunk, LanguageCode, SourceType
from tests.unit.test_state_machine import (
    _FakeLLMClient,
    _FakeStore,
    _make_engine,
    _sample_retrieved_chunk,
)

_PAGE = "https://docs.lime-connect.com/en/widget-editor"
_LONG_PAGE = "https://docs.lime-connect.com/en/long-page"


def _chunk(chunk_id: str, url: str, parent_text: str) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=f"chunk_{chunk_id}",
        parent_id=f"parent_{chunk_id}",
        url=TypeAdapter(HttpUrl).validate_python(url),
        source=SourceType.DOCS,
        language=LanguageCode.EN,
        title="Page",
        section_path="Page",
        text=parent_text,
        parent_text=parent_text,
        content_hash=hashlib.sha256(parent_text.encode("utf-8")).hexdigest(),
    )


def test_store_returns_only_short_first_sections_as_page_intros(tmp_path: Path) -> None:
    chunks = [
        _chunk("intro", _PAGE, "Open the page from the start menu."),
        _chunk("detail", _PAGE, "A later section."),
        _chunk("long", _LONG_PAGE, "x" * 5000),
        _chunk("after_long", _LONG_PAGE, "Short later section."),
    ]
    with HybridIndexStore(tmp_path) as store:
        store.upsert_chunks(chunks, [[1.0, 0.0]] * len(chunks))
        intros = store.page_intros([_PAGE, _LONG_PAGE, "https://docs.lime-connect.com/none"])

    assert intros == {_PAGE: ("parent_intro", "Open the page from the start menu.")}


class _IntroStore(_FakeStore):
    def __init__(self, intro_parent_id: str) -> None:
        super().__init__([[_sample_retrieved_chunk(score=0.032)]])
        self._intro_parent_id = intro_parent_id

    def page_intros(self, urls: Sequence[str]) -> dict[str, tuple[str, str]]:
        return {
            url: (self._intro_parent_id, "Open the editor from the start menu.") for url in urls
        }


class _ContextLLM(_FakeLLMClient):
    context = ""

    def generate_answer(self, question: str, context: str, *args, **kwargs):  # type: ignore[no-untyped-def]  # - test spy
        self.context = context
        return super().generate_answer(question, context, *args, **kwargs)


def _context_for(tmp_path: Path, intro_parent_id: str) -> str:
    llm = _ContextLLM()
    engine = _make_engine(tmp_path, store=_IntroStore(intro_parent_id), llm=llm)
    try:
        engine.ask(ChatRequest(question="How do I set live conversation timeout?"))
    finally:
        engine.close()
    return llm.context


def test_answer_context_includes_the_page_intro(tmp_path: Path) -> None:
    context = _context_for(tmp_path, "parent_page_intro")
    assert "Page introduction:\nOpen the editor from the start menu." in context
    assert context.count("[Source ") == 1


def test_intro_that_was_retrieved_itself_is_not_repeated(tmp_path: Path) -> None:
    context = _context_for(tmp_path, "parent_timeout_01")
    assert "Page introduction:" not in context

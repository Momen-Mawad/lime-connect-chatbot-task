"""Prompts must stay generic: no product facts copied from the example or eval answers."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

import pytest

from src.config import Settings
from src.rag.llm_client import (
    OpenRouterClient,
    _build_streaming_messages,
    _build_structured_messages,
)
from src.schemas.models import ChatTurn, LanguageCode

_LEAKED_LITERALS = (
    "10 minutes",
    "Live conversation timeout",
    "conversation timeout",
    "Chat > Advanced",
    "Dashboard > Channels",
    "Widget Editor",
    "Widget-Editor",
    "Kanäle",
    "Wording (Text)",
    "Offline-Modus",
    "16 MB",
    "100 MB",
    "5 MB",
    "14 characters",
    "H.264",
    "AAC",
    "transcripts",
    "add-ons",
    "chat slot",
    "inactive",
    "ended",
    "AI Agent",
    "Message Center",
)


class _CapturingCompletions:
    def __init__(self) -> None:
        self.messages: list[Any] = []

    def create(self, **kwargs: Any) -> Any:
        self.messages.extend(kwargs["messages"])
        message = SimpleNamespace(content="query")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)


def _all_prompts(language: LanguageCode) -> str:
    history = [ChatTurn(role="user", content="Hello")]
    client = OpenRouterClient(Settings(openrouter_api_key="test-key"))
    completions = _CapturingCompletions()
    client._client = SimpleNamespace(  # type: ignore[assignment]  # - offline fake
        chat=SimpleNamespace(completions=completions)
    )
    client.rewrite_query("q", language)
    client.rewrite_query("q", language, history)
    messages = [
        *_build_structured_messages("q", "c", language, history),
        *_build_streaming_messages("q", "c", language, history),
        *completions.messages,
    ]
    return "\n".join(str(m["content"]) for m in messages)


@pytest.mark.parametrize("language", list(LanguageCode))
def test_prompts_contain_no_leaked_product_facts(language: LanguageCode) -> None:
    prompts = _all_prompts(language)
    leaked = [
        literal
        for literal in _LEAKED_LITERALS
        if re.search(rf"(?<!\w){re.escape(literal)}(?!\w)", prompts, re.IGNORECASE)
    ]
    assert leaked == []


@pytest.mark.parametrize("language", list(LanguageCode))
def test_prompts_keep_the_userlike_alias(language: LanguageCode) -> None:
    prompts = _all_prompts(language)
    assert "'Userlike' is the former name of 'Lime Connect'" in prompts

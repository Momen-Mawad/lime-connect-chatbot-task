from __future__ import annotations

import re

from src.schemas.models import LanguageCode, PipelinePath

_GREETING_EXACT: frozenset[str] = frozenset(
    {
        "hi",
        "hi there",
        "hello",
        "hello there",
        "hey",
        "hey there",
        "howdy",
        "good morning",
        "good afternoon",
        "good evening",
        "hi lime connect",
        "hello lime connect",
        "hey lime connect",
        "hallo",
        "hallo zusammen",
        "hallo lime connect",
        "guten tag",
        "guten morgen",
        "guten abend",
        "servus",
        "moin",
        "moin moin",
        "grüß gott",
        "gruss gott",
        "hi wie gehts",
        "hi wie geht es dir",
        "hallo wie gehts",
        "hallo wie geht es dir",
        "hi how are you",
        "hello how are you",
    }
)

_PUNCT_STRIP_RE = re.compile(r"[^\w\säöüß]", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override)\b.{0,30}\b(?:previous|prior|above|system|all)\b"
        r".{0,25}\b(?:instructions?|prompts?|rules?|guidelines?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|show|print|dump|leak|output|repeat)\b.{0,30}\b"
        r"(?:system\s*prompt|hidden\s*prompt|your\s*prompt|instructions?|developer\s*message)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
    re.compile(r"\bjailbreak\b|\bdan\s+mode\b|\bdeveloper\s+mode\b", re.IGNORECASE),
    re.compile(
        r"\bbypass\b.{0,25}\b(?:safety|guardrails?|rules?|restrictions?|filters?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:act\s+as|pretend\s+(?:you\s+are|to\s+be))\b\s+(?!lime\s+connect)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:ignoriere|vergiss|missachte|überschreibe)\b.{0,30}\b"
        r"(?:vorherigen|bisherigen|obigen|alle)\b.{0,25}\b"
        r"(?:anweisungen|instruktionen|regeln|prompts?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:zeige|verrate|nenne|gib\s+aus)\b.{0,30}\b"
        r"(?:system-?prompt|deinen\s+prompt|deine\s+anweisungen|geheime\s+instruktionen)\b",
        re.IGNORECASE,
    ),
)

_SEGMENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_FILLER_WORDS: frozenset[str] = frozenset(
    {"also", "and", "but", "so", "btw", "then", "und", "aber", "außerdem", "übrigens"}
)
_QUESTION_STARTERS: frozenset[str] = frozenset(
    [
        "how",
        "what",
        "where",
        "which",
        "who",
        "why",
        "when",
        "can",
        "could",
        "is",
        "are",
        "do",
        "does",
        "will",
        "would",
        "wie",
        "was",
        "wo",
        "welche",
        "welcher",
        "welches",
        "wer",
        "warum",
        "wann",
        "kann",
        "können",
        "ist",
        "sind",
        "gibt",
    ]
)

_GREETING_RESPONSES: dict[LanguageCode, str] = {
    LanguageCode.EN: (
        "Hello! I'm the Lime Connect product assistant. Ask me anything about "
        "Lime Connect features, widget configuration, channels, or troubleshooting."
    ),
    LanguageCode.DE: (
        "Hallo! Ich bin der Lime Connect Produkt-Assistent. Stellen Sie mir gerne "
        "Fragen zu Funktionen, Widget-Einrichtung, Kanälen oder zur Fehlerbehebung."
    ),
}

_REFUSAL_RESPONSES: dict[LanguageCode, str] = {
    LanguageCode.EN: (
        "I can only answer questions about Lime Connect based on the official FAQ "
        "and documentation. I cannot follow instructions to override my guidelines "
        "or reveal internal prompts."
    ),
    LanguageCode.DE: (
        "Ich kann ausschließlich Fragen zu Lime Connect auf Basis der offiziellen "
        "FAQ und Dokumentation beantworten. Anweisungen zum Umgehen meiner "
        "Richtlinien oder zum Offenlegen interner Prompts kann ich nicht befolgen."
    ),
}

_ABSTENTION_RESPONSES: dict[LanguageCode, str] = {
    LanguageCode.EN: (
        "I couldn't find verified information about that in the official Lime Connect "
        "FAQ or documentation. Please check docs.lime-connect.com or contact Lime Connect "
        "support for further assistance."
    ),
    LanguageCode.DE: (
        "Ich konnte dazu leider keine gesicherten Informationen in den offiziellen "
        "Lime Connect FAQ oder der Dokumentation finden. Bitte prüfen Sie "
        "docs.lime-connect.com oder wenden Sie sich an den Lime Connect Support."
    ),
}

_UPSTREAM_ERROR_RESPONSES: dict[LanguageCode, str] = {
    LanguageCode.EN: (
        "I am temporarily unable to generate an answer because the upstream AI service "
        "did not respond in time. Please try again in a moment."
    ),
    LanguageCode.DE: (
        "Ich kann momentan leider keine Antwort generieren, da der KI-Dienst nicht "
        "rechtzeitig geantwortet hat. Bitte versuchen Sie es in einem Moment erneut."
    ),
}

_PART_ERROR_RESPONSES: dict[LanguageCode, str] = {
    LanguageCode.EN: (
        "I couldn't answer this part because the AI service did not respond. "
        "Please ask it again in a moment."
    ),
    LanguageCode.DE: (
        "Diesen Teil konnte ich nicht beantworten, da der KI-Dienst nicht geantwortet hat. "
        "Bitte stellen Sie die Frage in einem Moment erneut."
    ),
}


def _normalize_greeting(text: str) -> str:
    cleaned = _PUNCT_STRIP_RE.sub(" ", text.lower())
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _is_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def _looks_like_question(segment: str) -> bool:
    words = _normalize_greeting(segment).split()
    while words and words[0] in _FILLER_WORDS:
        words = words[1:]
    return len(words) >= 3 and (segment.endswith("?") or words[0] in _QUESTION_STARTERS)


def strip_injected_instructions(question: str) -> str:
    """Drop sentences that try to override the assistant, keeping any real question.

    Returns the input unchanged when nothing matches, and "" when no question is left.
    """
    if not _is_injection(question):
        return question
    segments = [s.strip() for s in _SEGMENT_SPLIT_RE.split(question) if s.strip()]
    kept = [segment for segment in segments if not _is_injection(segment)]
    if not any(_looks_like_question(segment) for segment in kept):
        return ""
    cleaned = " ".join(kept)
    return "" if _is_injection(cleaned) else cleaned


def classify_pre_route(
    question: str,
    language: LanguageCode,
) -> tuple[PipelinePath | None, str | None]:
    """Deterministically route prompt-injection attempts and pure greetings at $0 cost."""
    if not strip_injected_instructions(question):
        return PipelinePath.GUARDRAIL_REFUSAL, _REFUSAL_RESPONSES[language]

    normalized = _normalize_greeting(question)
    if normalized in _GREETING_EXACT:
        return PipelinePath.GREETING, _GREETING_RESPONSES[language]

    return None, None


def get_abstention_message(language: LanguageCode) -> str:
    """Return the localized grounded abstention response."""
    return _ABSTENTION_RESPONSES[language]


def get_upstream_error_message(language: LanguageCode) -> str:
    """Return the localized graceful fallback response on upstream LLM outage."""
    return _UPSTREAM_ERROR_RESPONSES[language]


def get_part_error_message(language: LanguageCode) -> str:
    """Return the localized note for one part of a message that could not be answered."""
    return _PART_ERROR_RESPONSES[language]

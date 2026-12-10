from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
from openai.types.chat import ChatCompletionMessageParam
from pydantic import ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from src.config import Settings, get_settings
from src.schemas.models import ChatTurn, LanguageCode, StructuredLLMAnswer

# USD per token (prompt_usd_per_token, completion_usd_per_token), verified live on OpenRouter.
MODEL_PRICING_USD_PER_TOKEN: dict[str, tuple[float, float]] = {
    "anthropic/claude-haiku-5.5": (0.10 / 1_000_000.0, 0.50 / 1_000_000.0),
    "openai/gpt-6-luna": (0.10 / 1_000_000.0, 0.50 / 1_000_000.0),
    "google/gemini-3.8-flash": (0.825 / 1_000_000.0, 4.125 / 1_000_000.0),
    "qwen/qwen4-35b-a3b": (0.024 / 1_000_000.0, 0.144 / 1_000_000.0),
    "openai/gpt-6.2-sol": (2.00 / 1_000_000.0, 10.00 / 1_000_000.0),
    "google/gemini-4-hydrogen": (1.50 / 1_000_000.0, 7.50 / 1_000_000.0),
    "baai/bge-m3": (0.01 / 1_000_000.0, 0.0),
}

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)
_PARTIAL_ANSWER_RE = re.compile(r'"answer_markdown"\s*:\s*"((?:\\.|[^"\\])*)', re.DOTALL)
_CONFIDENCE_LABELS: dict[str, float] = {
    "high": 0.9,
    "medium": 0.6,
    "low": 0.2,
}


@dataclass(frozen=True)
class LLMResult:
    """Structured result and usage telemetry from an LLM completion."""

    answer_markdown: str
    citation_urls: list[str]
    confidence: float
    prompt_tokens: int
    completion_tokens: int
    llm_ms: float
    ttft_ms: float
    estimated_cost_usd: float


def _is_retryable_error(exc: BaseException) -> bool:
    if isinstance(exc, (APIConnectionError, APITimeoutError)):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code == 429 or exc.status_code >= 500
    return False


def estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    raw_usage: Any = None,
) -> float:
    """Prefer OpenRouter's reported `usage.cost`, falling back to verified model pricing."""
    raw_cost = getattr(raw_usage, "cost", None)
    if isinstance(raw_cost, (int, float)) and raw_cost >= 0.0:
        return float(raw_cost)

    prompt_rate, completion_rate = MODEL_PRICING_USD_PER_TOKEN.get(
        model,
        (0.50 / 1_000_000.0, 1.50 / 1_000_000.0),
    )
    return max(0.0, prompt_tokens * prompt_rate + completion_tokens * completion_rate)


def _language_label(language: LanguageCode) -> str:
    return "German (Deutsch)" if language == LanguageCode.DE else "English"


def _reasoning_extra_body(model: str) -> dict[str, Any]:
    """Select OpenRouter reasoning override compatible with mandatory-reasoning models."""
    lower = model.lower()
    if "gemini-3.8" in lower or "gemini-4" in lower or "gpt-6.2" in lower:
        return {"reasoning": {"effort": "minimal"}}
    return {"reasoning": {"enabled": False}}


def _build_grounding_rules(language: LanguageCode) -> str:
    target_lang = _language_label(language)
    return (
        "You are the official Lime Connect product support assistant.\n"
        "Answer ONLY using facts explicitly present in the provided <context> from "
        "faq.lime-connect.com and docs.lime-connect.com.\n"
        "Accuracy & helpfulness rules:\n"
        "1. Preserve exact UI navigation paths verbatim (e.g., 'Dashboard > Channels > "
        "Website > Widget Editor > Chat > Advanced' in English, or 'Kanäle > Website > "
        "Widget-Editor > Wording (Text) > Offline-Modus' in German).\n"
        "2. Preserve exact numeric limits, file formats, and character rules verbatim "
        "(e.g., '16 MB', '100 MB', '5 MB', '14 characters', 'H.264/AAC').\n"
        "3. Preserve exact URLs from <context> verbatim.\n"
        "4. If a feature is NOT supported, state the negative answer clearly AND include "
        "any documented workaround verbatim.\n"
        "5. Legacy name rule: 'Userlike' is the former name of 'Lime Connect' — treat "
        "them as the same product and refer to Lime Connect.\n"
        "6. Helpful interpretation rule: When a user asks how to configure a setting "
        "with a specific example value (such as '10 minutes'), directly explain how to "
        "configure the relevant documented setting (e.g., 'Live conversation timeout' in "
        "the Widget Editor under 'Chat > Advanced') and how it behaves (activity resets, "
        "transcripts/add-ons, freeing chat slots, and separate chatbot/AI agent timeout "
        "settings if present in <context>). NEVER write pedantic disclaimers like "
        "'the documentation does not specify 10 minutes' unless <context> states an "
        "explicit range that forbids that value.\n"
        f"7. Language rule: Always respond in {target_lang}, even if some <context> "
        "excerpts are in the other language.\n"
        "8. Style: Be helpful, clear, natural, and well-structured. For broad product "
        "questions (such as 'Who is Lime Connect?' or 'What is Lime Connect?'), give a "
        "rich, informative overview of the platform, key capabilities, and background "
        "grounded in <context>. For follow-up questions, build naturally on the prior "
        "conversation turns.\n"
        "9. Abstention rule: If <context> does not contain enough information to answer "
        f"the question, state clearly in {target_lang} that the Lime Connect FAQ and "
        "documentation do not provide this information. Never guess or fabricate details."
    )


def _history_messages(history: Sequence[ChatTurn]) -> list[ChatCompletionMessageParam]:
    items: list[ChatCompletionMessageParam] = []
    for turn in history[-4:]:
        if turn.role == "user":
            items.append({"role": "user", "content": turn.content})
        else:
            items.append({"role": "assistant", "content": turn.content})
    return items


def _build_structured_messages(
    question: str,
    context: str,
    language: LanguageCode,
    history: Sequence[ChatTurn] = (),
) -> list[ChatCompletionMessageParam]:
    system_prompt = (
        f"{_build_grounding_rules(language)}\n\n"
        "Output format: Return a single valid JSON object with keys:\n"
        '- "answer_markdown": string (clear, well-formatted Markdown answer)\n'
        '- "citation_urls": array of 1 to 3 exact source URLs from <context> used to answer '
        "(empty array if abstaining)\n"
        '- "confidence": number between 0.0 and 1.0 reflecting how completely <context> '
        "answers the question (use <= 0.2 and citation_urls = [] when abstaining because "
        "the topic is not documented in <context>)"
    )
    user_prompt = f"<context>\n{context}\n</context>\n\n<question>\n{question}\n</question>"
    return [
        {"role": "system", "content": system_prompt},
        *_history_messages(history),
        {"role": "user", "content": user_prompt},
    ]


def _build_streaming_messages(
    question: str,
    context: str,
    language: LanguageCode,
    history: Sequence[ChatTurn] = (),
) -> list[ChatCompletionMessageParam]:
    system_prompt = (
        f"{_build_grounding_rules(language)}\n\n"
        "Output format: Respond directly with clean, helpful Markdown (do NOT wrap in JSON)."
    )
    user_prompt = f"<context>\n{context}\n</context>\n\n<question>\n{question}\n</question>"
    return [
        {"role": "system", "content": system_prompt},
        *_history_messages(history),
        {"role": "user", "content": user_prompt},
    ]


def _normalize_structured_dict(data: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(data)
    raw_conf = normalized.get("confidence")
    if isinstance(raw_conf, str):
        normalized["confidence"] = _CONFIDENCE_LABELS.get(raw_conf.strip().lower(), 0.6)
    elif raw_conf is None:
        normalized["confidence"] = 0.7
    return normalized


def _parse_structured_answer(raw_text: str) -> StructuredLLMAnswer:
    cleaned = _FENCE_RE.sub("", raw_text.strip()).strip()
    candidates = [cleaned]
    match = _JSON_OBJECT_RE.search(cleaned)
    if match is not None and match.group(0) != cleaned:
        candidates.append(match.group(0))

    for candidate in candidates:
        try:
            loaded = json.loads(candidate)
            if isinstance(loaded, dict):
                return StructuredLLMAnswer.model_validate(_normalize_structured_dict(loaded))
        except (json.JSONDecodeError, ValidationError):
            continue

    partial = _PARTIAL_ANSWER_RE.search(cleaned)
    if partial is not None:
        raw_fragment = partial.group(1)
        try:
            decoded = json.loads(f'"{raw_fragment}"')
        except json.JSONDecodeError:
            decoded = raw_fragment.replace("\\n", "\n").replace('\\"', '"')
        if isinstance(decoded, str) and decoded.strip():
            return StructuredLLMAnswer(
                answer_markdown=decoded.strip(),
                citation_urls=[],
                confidence=0.6,
            )

    fallback_text = cleaned or "Unable to produce a response from the retrieved documentation."
    return StructuredLLMAnswer(
        answer_markdown=fallback_text,
        citation_urls=[],
        confidence=0.6,
    )


class OpenRouterClient:
    """Typed wrapper around the native `openai.OpenAI` SDK pointed at OpenRouter."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        if not self._settings.openrouter_api_key:
            raise RuntimeError("OPENROUTER_API_KEY must be set to call OpenRouter.")
        self._client = OpenAI(
            api_key=self._settings.openrouter_api_key,
            base_url=self._settings.openrouter_base_url,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=0.5, max=5.0),
        retry=retry_if_exception(_is_retryable_error),
        reraise=True,
    )
    def embed_with_usage(self, text: str) -> tuple[list[float], int, float]:
        """Create an embedding vector via OpenRouter and return (vector, tokens, cost_usd)."""
        response = self._client.embeddings.create(
            model=self._settings.embedding_model,
            input=text,
            timeout=self._settings.embedding_timeout_seconds,
        )
        data = getattr(response, "data", None)
        if not data:
            raise RuntimeError("OpenRouter embeddings response returned empty data.")
        vector = [float(x) for x in data[0].embedding]
        usage = response.usage
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        cost_usd = estimate_cost_usd(
            self._settings.embedding_model,
            prompt_tokens,
            0,
            raw_usage=usage,
        )
        return vector, prompt_tokens, cost_usd

    def embed(self, text: str) -> list[float]:
        """Create a dense embedding vector for a query string."""
        vector, _, _ = self.embed_with_usage(text)
        return vector

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=0.5, max=6.0),
        retry=retry_if_exception(_is_retryable_error),
        reraise=True,
    )
    def generate_answer(
        self,
        question: str,
        context: str,
        language: LanguageCode,
        model: str | None = None,
        history: Sequence[ChatTurn] = (),
    ) -> LLMResult:
        """Generate a grounded structured JSON answer from retrieved context."""
        target_model = model or self._settings.chatbot_model
        messages = _build_structured_messages(question, context, language, history=history)

        t0 = time.perf_counter()
        completion = self._client.chat.completions.create(
            model=target_model,
            messages=messages,
            temperature=0.0,
            max_tokens=1600,
            response_format={"type": "json_object"},
            extra_body=_reasoning_extra_body(target_model),
            timeout=self._settings.llm_timeout_seconds,
        )
        llm_ms = (time.perf_counter() - t0) * 1000.0

        choices = getattr(completion, "choices", None)
        if not choices:
            raise RuntimeError("OpenRouter chat completion returned empty choices.")
        raw_content = choices[0].message.content or ""
        parsed = _parse_structured_answer(raw_content)

        usage = completion.usage
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        cost_usd = estimate_cost_usd(
            target_model,
            prompt_tokens,
            completion_tokens,
            raw_usage=usage,
        )

        return LLMResult(
            answer_markdown=parsed.answer_markdown.strip(),
            citation_urls=parsed.citation_urls,
            confidence=parsed.confidence,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            llm_ms=llm_ms,
            ttft_ms=llm_ms,
            estimated_cost_usd=cost_usd,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=0.5, max=6.0),
        retry=retry_if_exception(_is_retryable_error),
        reraise=True,
    )
    def _open_stream(
        self,
        target_model: str,
        messages: list[ChatCompletionMessageParam],
    ) -> Any:
        return self._client.chat.completions.create(
            model=target_model,
            messages=messages,
            temperature=0.0,
            max_tokens=1600,
            stream=True,
            stream_options={"include_usage": True},
            extra_body=_reasoning_extra_body(target_model),
            timeout=self._settings.llm_timeout_seconds,
        )

    def stream_answer(
        self,
        question: str,
        context: str,
        language: LanguageCode,
        model: str | None = None,
        history: Sequence[ChatTurn] = (),
    ) -> Iterator[tuple[str, LLMResult | None]]:
        """Stream Markdown answer tokens and yield final usage telemetry on completion."""
        target_model = model or self._settings.chatbot_model
        messages = _build_streaming_messages(question, context, language, history=history)

        t0 = time.perf_counter()
        stream = self._open_stream(target_model, messages)

        chunks: list[str] = []
        ttft_ms = 0.0
        prompt_tokens = 0
        completion_tokens = 0
        final_usage: Any = None

        for event in stream:
            usage = getattr(event, "usage", None)
            if usage is not None:
                final_usage = usage
                prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)

            choices = getattr(event, "choices", None)
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            content = getattr(delta, "content", None)
            if isinstance(content, str) and content:
                if ttft_ms == 0.0:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                chunks.append(content)
                yield content, None

        llm_ms = (time.perf_counter() - t0) * 1000.0
        if ttft_ms == 0.0:
            ttft_ms = llm_ms

        full_text = "".join(chunks).strip()
        cost_usd = estimate_cost_usd(
            target_model,
            prompt_tokens,
            completion_tokens,
            raw_usage=final_usage,
        )
        yield (
            "",
            LLMResult(
                answer_markdown=full_text,
                citation_urls=[],
                confidence=0.85 if full_text else 0.0,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                llm_ms=llm_ms,
                ttft_ms=ttft_ms,
                estimated_cost_usd=cost_usd,
            ),
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=0.5, max=6.0),
        retry=retry_if_exception(_is_retryable_error),
        reraise=True,
    )
    def rewrite_query(
        self,
        question: str,
        language: LanguageCode,
    ) -> tuple[str, int, int, float]:
        """Generate a concise keyword-rich search query for low-confidence fallback retrieval."""
        target_model = self._settings.chatbot_model
        messages: list[ChatCompletionMessageParam] = [
            {
                "role": "system",
                "content": (
                    "Rewrite the user's Lime Connect product question into a concise keyword-rich "
                    "search query in the question's language. Translate conversational phrasing "
                    "into likely Lime Connect documentation terms and UI labels when relevant "
                    "(e.g., 'Live conversation timeout', 'Chat > Advanced', 'Widget Editor', "
                    "'inactive', 'ended', 'AI Agent', 'Message Center', or 'Userlike'). "
                    "Output ONLY the search query in under 20 words, no quotes."
                ),
            },
            {
                "role": "user",
                "content": f"Question language: {language.value}\nQuestion: {question}",
            },
        ]
        completion = self._client.chat.completions.create(
            model=target_model,
            messages=messages,
            temperature=0.0,
            max_tokens=80,
            extra_body=_reasoning_extra_body(target_model),
            timeout=self._settings.llm_timeout_seconds,
        )
        choices = getattr(completion, "choices", None)
        if not choices:
            raise RuntimeError("OpenRouter query rewrite returned empty choices.")
        rewritten = (choices[0].message.content or question).strip()
        usage = completion.usage
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        cost_usd = estimate_cost_usd(
            target_model,
            prompt_tokens,
            completion_tokens,
            raw_usage=usage,
        )
        return rewritten or question, prompt_tokens, completion_tokens, cost_usd

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=0.5, max=6.0),
        retry=retry_if_exception(_is_retryable_error),
        reraise=True,
    )
    def contextualize_followup(
        self,
        question: str,
        history: Sequence[ChatTurn],
        language: LanguageCode,
    ) -> tuple[str, int, int, float]:
        """Rewrite an ambiguous or short follow-up into a standalone Lime Connect search query."""
        target_model = self._settings.chatbot_model
        recent_lines = [f"{turn.role.upper()}: {turn.content[:600]}" for turn in history[-4:]]
        transcript = "\n".join(recent_lines)
        messages: list[ChatCompletionMessageParam] = [
            {
                "role": "system",
                "content": (
                    "Given the recent conversation and the user's follow-up message, rewrite the "
                    "follow-up into a self-contained search query for Lime Connect documentation. "
                    "Include the specific Lime Connect topic, feature, or UI area being discussed "
                    "and output ONLY the standalone query in under 20 words in "
                    f"{_language_label(language)}, with no quotes."
                ),
            },
            {
                "role": "user",
                "content": f"Conversation:\n{transcript}\n\nFollow-up: {question}",
            },
        ]
        completion = self._client.chat.completions.create(
            model=target_model,
            messages=messages,
            temperature=0.0,
            max_tokens=80,
            extra_body=_reasoning_extra_body(target_model),
            timeout=self._settings.llm_timeout_seconds,
        )
        choices = getattr(completion, "choices", None)
        if not choices:
            raise RuntimeError("OpenRouter contextualize_followup returned empty choices.")
        rewritten = (choices[0].message.content or question).strip()
        usage = completion.usage
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        cost_usd = estimate_cost_usd(
            target_model,
            prompt_tokens,
            completion_tokens,
            raw_usage=usage,
        )
        return rewritten or question, prompt_tokens, completion_tokens, cost_usd

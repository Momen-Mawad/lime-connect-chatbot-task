from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

import chatbot
from evals.checklist import (
    JUDGE_MODEL,
    ChecklistCase,
    JudgeVerdict,
    NullCache,
    build_answer_fn,
    ensure_judge_independent,
    evaluate_case,
    load_checklist,
    parse_verdict,
    resolve_judge_endpoint,
    score_case,
    summarize_by_category,
)
from src.rag.guardrails import get_upstream_error_message
from src.schemas.models import (
    ChatRequest,
    ChatResponse,
    ChatTurn,
    LanguageCode,
    PipelinePath,
)


def _case() -> ChecklistCase:
    return ChecklistCase(
        id="case_1",
        lang=LanguageCode.EN,
        category="multi_part",
        question="How do widgets frobnicate?",
        required_facts=["Fact A", "Fact B"],
        forbidden_claims=["Claim X"],
        source_urls=["https://docs.lime-connect.com/x"],
    )


def _verdict(
    present: dict[int, bool],
    *,
    forbidden: list[int] | None = None,
    contradictions: list[str] | None = None,
    language_ok: bool = True,
) -> JudgeVerdict:
    return JudgeVerdict(
        facts=[{"index": i, "present": p} for i, p in present.items()],
        forbidden_made=forbidden or [],
        contradictions=contradictions or [],
        language_ok=language_ok,
    )


class _FakeJudge:
    def __init__(self, verdict: JudgeVerdict) -> None:
        self.verdict = verdict
        self.calls: list[tuple[str, str]] = []

    def judge(self, case: ChecklistCase, answer: str) -> tuple[JudgeVerdict, float]:
        self.calls.append((case.id, answer))
        return self.verdict, 0.001


def test_all_facts_present_and_nothing_wrong_passes() -> None:
    score = score_case(_case(), _verdict({1: True, 2: True}))
    assert score.passed
    assert score.missing_facts == []


def test_missing_fact_fails() -> None:
    score = score_case(_case(), _verdict({1: True, 2: False}))
    assert not score.passed
    assert score.missing_facts == ["Fact B"]


def test_fact_omitted_by_judge_counts_as_absent() -> None:
    score = score_case(_case(), _verdict({1: True}))
    assert not score.passed
    assert score.missing_facts == ["Fact B"]


@pytest.mark.parametrize(
    "verdict",
    [
        _verdict({1: True, 2: True}, forbidden=[1]),
        _verdict({1: True, 2: True}, contradictions=["Says the opposite of Fact A"]),
        _verdict({1: True, 2: True}, language_ok=False),
    ],
)
def test_anything_wrong_fails_even_with_all_facts(verdict: JudgeVerdict) -> None:
    assert not score_case(_case(), verdict).passed


def test_parse_verdict_accepts_fenced_json_and_rejects_garbage() -> None:
    raw = (
        '```json\n{"facts":[{"index":1,"present":true}],"forbidden_made":[],'
        '"contradictions":[],"language_ok":true}\n```'
    )
    assert parse_verdict(raw).facts[0].present
    with pytest.raises(ValueError):
        parse_verdict("not json")


def test_judge_must_be_from_another_family() -> None:
    ensure_judge_independent("openai/gpt-6-luna", JUDGE_MODEL)
    with pytest.raises(ValueError):
        ensure_judge_independent("google/gemini-3.8-flash", JUDGE_MODEL)


def test_gemini_key_sends_the_judge_to_google_directly() -> None:
    endpoint = resolve_judge_endpoint("g-key", "or-key", "https://openrouter.example/v1")
    assert endpoint.provider == "google"
    assert endpoint.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert endpoint.api_model == "gemini-4-hydrogen"
    assert endpoint.api_key == "g-key"


def test_without_gemini_key_the_same_judge_model_goes_through_openrouter() -> None:
    endpoint = resolve_judge_endpoint("", "or-key", "https://openrouter.example/v1")
    assert endpoint.provider == "openrouter"
    assert endpoint.api_model == JUDGE_MODEL
    assert endpoint.api_key == "or-key"


def test_evaluate_case_scores_the_answer_with_the_judge() -> None:
    judge = _FakeJudge(_verdict({1: True, 2: True}))
    result = evaluate_case(_case(), lambda _q: "Fact A and Fact B.", judge)
    assert result.score.passed
    assert result.answer == "Fact A and Fact B."
    assert result.judge_cost_usd == 0.001
    assert judge.calls == [("case_1", "Fact A and Fact B.")]


def test_upstream_error_answer_is_an_infra_failure_and_skips_the_judge() -> None:
    judge = _FakeJudge(_verdict({1: True, 2: True}))
    message = get_upstream_error_message(LanguageCode.EN)
    result = evaluate_case(_case(), lambda _q: message, judge)
    assert not result.score.passed
    assert result.infra_error
    assert judge.calls == []


def test_chatbot_answer_is_the_evaluated_sync_path(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    class _Engine:
        def ask(self, request: ChatRequest) -> ChatResponse:
            seen.append(request.question)
            return ChatResponse.model_validate(
                {
                    "answer": "Fact A and Fact B.",
                    "language": "en",
                    "citations": [],
                    "telemetry": {
                        "request_id": "r",
                        "pipeline_path": PipelinePath.FAST_PATH,
                        "model": "m",
                        "retrieval_ms": 0,
                        "llm_ms": 0,
                        "total_ms": 0,
                    },
                    "created_at": datetime.now(UTC),
                }
            )

    monkeypatch.setattr(chatbot, "get_default_engine", lambda: _Engine())
    result = evaluate_case(_case(), chatbot.answer, _FakeJudge(_verdict({1: True, 2: True})))
    assert result.score.passed
    assert seen == ["How do widgets frobnicate?"]


def test_null_cache_never_hits(tmp_path: Path) -> None:
    cache = NullCache(tmp_path / "cache.db")
    assert cache.get_exact("q", LanguageCode.EN, "m") is None
    assert cache.get_semantic([0.1], LanguageCode.EN, "m", 0.0) is None
    cache.close()


def _norm(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def test_datasets_load_and_holdout_does_not_repeat_known_questions() -> None:
    holdout = load_checklist(Path("evals/holdout_v1.json"))
    examples = load_checklist(Path("evals/examples_checklist_v1.json"))
    assert len(examples.cases) == 10
    assert len(holdout.cases) >= 20
    assert {c.lang for c in holdout.cases} == {LanguageCode.EN, LanguageCode.DE}
    assert {"multi_part", "negative", "not_documented"} <= {c.category for c in holdout.cases}
    ids = [c.id for c in [*holdout.cases, *examples.cases]]
    assert len(ids) == len(set(ids))

    known = _norm(Path("examples.md").read_text(encoding="utf-8"))
    known += _norm(Path("evals/dataset_v1.json").read_text(encoding="utf-8"))
    for case in holdout.cases:
        assert _norm(case.question) not in known
        assert all(url not in known for url in case.source_urls)
        assert case.category == "not_documented" or case.source_urls


def test_stress_sets_cover_every_category_in_both_splits() -> None:
    dev = load_checklist(Path("evals/stress_dev_v1.json"))
    held = load_checklist(Path("evals/stress_heldout_v1.json"))
    doc_categories = {c.category for c in dev.cases}
    assert doc_categories == {c.category for c in held.cases}
    assert len(doc_categories) == 10
    cases = [*dev.cases, *held.cases]
    assert 60 <= len(cases) <= 80
    assert len({c.id for c in cases}) == len(cases)
    assert len({c.question for c in dev.cases} & {c.question for c in held.cases}) <= 1
    for case in cases:
        ChatRequest(question=case.question, history=case.history)


def test_case_with_history_is_answered_with_its_frozen_turns() -> None:
    seen: list[ChatRequest] = []

    def ask(request: ChatRequest) -> str:
        seen.append(request)
        return "Fact A and Fact B."

    case = _case().model_copy(update={"history": [ChatTurn(role="user", content="Earlier")]})
    answer_fn = build_answer_fn(case, ask, lambda _q: "single-turn path")
    assert answer_fn(case.question) == "Fact A and Fact B."
    assert [turn.content for turn in seen[0].history] == ["Earlier"]
    assert build_answer_fn(_case(), ask, lambda _q: "single-turn path")("q") == "single-turn path"


def test_summary_counts_cases_and_facts_per_category() -> None:
    rows = [
        {"category": "a", "score": {"passed": True, "missing_facts": []}, "fact_count": 2},
        {"category": "a", "score": {"passed": False, "missing_facts": ["x"]}, "fact_count": 3},
        {"category": "b", "score": {"passed": True, "missing_facts": []}, "fact_count": 1},
    ]
    assert summarize_by_category(rows) == {
        "a": {"passed": 1, "total": 2, "facts_present": 4, "facts_total": 5},
        "b": {"passed": 1, "total": 1, "facts_present": 1, "facts_total": 1},
    }

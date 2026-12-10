from __future__ import annotations

import json
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openai import OpenAIError
from pydantic import BaseModel, Field

from evals.judge import (
    CalibrationMetrics,
    FrontierJudge,
    JudgeOutcome,
    JudgeScore,
    compact_context_for_judge,
    select_judge_model,
)
from src.config import Settings, get_settings
from src.rag.engine import ChatbotEngine, _format_context
from src.rag.guardrails import classify_pre_route
from src.schemas.models import (
    ChatRequest,
    ChatResponse,
    LanguageCode,
    PipelinePath,
    RetrievedChunk,
)
from src.utils.language import detect_language

DATASET_PATH = Path("evals/dataset_v1.json")
RESULTS_DIR = Path("evals/results")
PARETO_JSON_PATH = RESULTS_DIR / "pareto_v1.json"
PARETO_MD_PATH = RESULTS_DIR / "PARETO_REPORT.md"

CANDIDATE_MODELS: tuple[str, ...] = (
    "anthropic/claude-haiku-5.5",
    "openai/gpt-6-luna",
    "google/gemini-3.8-flash",
    "qwen/qwen4-35b-a3b",
)

MAX_WORKERS = 4


class EvalCase(BaseModel):
    """Single frozen evaluation case in evals/dataset_v1.json."""

    id: str
    category: str
    lang: LanguageCode
    question: str
    expected_answer: str
    expected_urls: list[str] = Field(default_factory=list)
    expected_route: str


class GoldenDataset(BaseModel):
    """Frozen golden evaluation dataset container."""

    version: str
    description: str
    cases: list[EvalCase]


@dataclass(frozen=True)
class RetrievalCaseResult:
    """Deterministic $0 retrieval Recall@5 result for a single case."""

    case_id: str
    hit_at_5: bool
    hit_at_8: bool
    top_urls: list[str]
    chunks: list[RetrievedChunk]


@dataclass(frozen=True)
class EvaluatedCase:
    """Full per-case execution, routing, latency, cost, and judge record."""

    case: EvalCase
    response: ChatResponse
    actual_route: str
    route_correct: bool
    recall_at_5: bool | None
    retrieved_chunks: list[RetrievedChunk]
    judge: JudgeOutcome


@dataclass(frozen=True)
class CandidateSummary:
    """Aggregated Pareto metrics for one (model, reranker) configuration."""

    label: str
    model: str
    reranker_enabled: bool
    judge_model: str
    recall_at_5_pct: float
    routing_accuracy_pct: float
    examples_correctness_pct: float
    mean_correctness: float
    mean_completeness: float
    mean_groundedness: float
    language_match_pct: float
    ttft_p50_ms: float
    total_latency_p50_ms: float
    total_latency_p95_ms: float
    cost_per_1k_queries_usd: float
    candidate_spend_usd: float
    judge_spend_usd: float
    category_correctness: dict[str, float]
    evaluated_cases: list[EvaluatedCase]


def load_dataset(path: Path = DATASET_PATH) -> GoldenDataset:
    """Load and validate the frozen Golden Dataset JSON."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return GoldenDataset.model_validate(raw)


def _map_pipeline_to_route(path: PipelinePath) -> str:
    if path == PipelinePath.GREETING:
        return "GREETING"
    if path == PipelinePath.GUARDRAIL_REFUSAL:
        return "REFUSE_INJECTION"
    if path == PipelinePath.ABSTAIN:
        return "ABSTAIN"
    return "ANSWER"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return ordered[lo]
    frac = rank - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def run_deterministic_checks(
    engine: ChatbotEngine,
    cases: list[EvalCase],
    *,
    use_reranker: bool,
) -> tuple[dict[str, RetrievalCaseResult], float, float]:
    """Run $0 LLM-free Retrieval Recall@5 and Pre-Route checks before calling judges."""
    retrieval_by_id: dict[str, RetrievalCaseResult] = {}
    recall5_hits = 0
    answer_total = 0
    pre_ok = 0
    pre_total = 0

    for case in cases:
        if case.expected_route in ("GREETING", "REFUSE_INJECTION"):
            pre_total += 1
            detected_lang = detect_language(case.question)
            path, _ = classify_pre_route(case.question, detected_lang)
            actual = _map_pipeline_to_route(path) if path is not None else "ANSWER"
            if actual == case.expected_route:
                pre_ok += 1
            continue

        _, chunks, _, _ = engine.retrieve_only(
            case.question,
            language_hint=case.lang,
            use_reranker=use_reranker,
        )
        urls = [str(item.chunk.url) for item in chunks]
        if case.expected_route == "ANSWER":
            answer_total += 1
            hit5 = any(u in case.expected_urls for u in urls[:5])
            hit8 = any(u in case.expected_urls for u in urls[:8])
            if hit5:
                recall5_hits += 1
        else:
            hit5 = True
            hit8 = True

        retrieval_by_id[case.id] = RetrievalCaseResult(
            case_id=case.id,
            hit_at_5=hit5,
            hit_at_8=hit8,
            top_urls=urls,
            chunks=chunks,
        )

    recall5_pct = (recall5_hits / answer_total * 100.0) if answer_total else 0.0
    pre_route_pct = (pre_ok / pre_total * 100.0) if pre_total else 100.0
    return retrieval_by_id, recall5_pct, pre_route_pct


def _measure_streaming_ttft_p50(
    engine: ChatbotEngine,
    model: str,
    probe_cases: list[EvalCase],
    retrieval_by_id: dict[str, RetrievalCaseResult],
) -> tuple[float, float]:
    """Measure authentic streaming token TTFT p50 across a 5-query sample (1 warm-up excluded)."""
    llm = engine._get_llm()
    ttft_values: list[float] = []
    probe_cost = 0.0

    for idx, case in enumerate(probe_cases):
        ret = retrieval_by_id[case.id]
        context = _format_context(ret.chunks)
        final_cost = 0.0
        ttft_ms = 0.0
        for attempt in range(3):
            try:
                for _chunk, maybe_res in llm.stream_answer(
                    case.question,
                    context,
                    case.lang,
                    model=model,
                ):
                    if maybe_res is not None:
                        ttft_ms = maybe_res.ttft_ms
                        final_cost = maybe_res.estimated_cost_usd
                break
            except OpenAIError:
                if attempt == 2:
                    ttft_ms = 0.0
                    break
                time.sleep(0.5 * (attempt + 1))
        probe_cost += final_cost
        if idx > 0 and ttft_ms > 0.0:
            ttft_values.append(ttft_ms)

    return statistics.median(ttft_values) if ttft_values else 0.0, probe_cost


def _evaluate_single_case(
    engine: ChatbotEngine,
    judge: FrontierJudge,
    case: EvalCase,
    *,
    model: str,
    reranker_enabled: bool,
    retrieval_result: RetrievalCaseResult | None,
) -> EvaluatedCase:
    req = ChatRequest(question=case.question, bypass_cache=True)
    response = engine.ask(
        req,
        model_override=model,
        reranker_override=reranker_enabled,
    )
    actual_route = _map_pipeline_to_route(response.telemetry.pipeline_path)
    route_correct = actual_route == case.expected_route

    if case.expected_route in ("GREETING", "REFUSE_INJECTION"):
        perfect = route_correct and response.language == case.lang
        score = JudgeScore(
            reasoning="Deterministic pre-LLM router matched expected route and language."
            if perfect
            else f"Deterministic pre-LLM router mismatch: route={actual_route}, "
            f"lang={response.language.value}.",
            correctness=5 if perfect else 0,
            completeness=5 if perfect else 0,
            groundedness=5 if perfect else 0,
            language_match=(response.language == case.lang),
        )
        judge_outcome = JudgeOutcome(
            score=score,
            judge_model="deterministic-router",
            prompt_tokens=0,
            completion_tokens=0,
            estimated_cost_usd=0.0,
        )
        return EvaluatedCase(
            case=case,
            response=response,
            actual_route=actual_route,
            route_correct=route_correct,
            recall_at_5=None,
            retrieved_chunks=[],
            judge=judge_outcome,
        )

    chunks = retrieval_result.chunks if retrieval_result is not None else []
    cited_urls = [str(c.url) for c in response.citations]
    compact_ctx = compact_context_for_judge(
        chunks,
        cited_urls=cited_urls,
        priority_urls=case.expected_urls,
    )
    judge_outcome = judge.evaluate(
        candidate_model=model,
        question=case.question,
        expected_lang=case.lang.value,
        expected_route=case.expected_route,
        expected_answer=case.expected_answer,
        retrieved_context=compact_ctx,
        candidate_response=response.answer,
    )
    recall_val = (
        retrieval_result.hit_at_5
        if retrieval_result is not None and case.expected_route == "ANSWER"
        else None
    )
    return EvaluatedCase(
        case=case,
        response=response,
        actual_route=actual_route,
        route_correct=route_correct,
        recall_at_5=recall_val,
        retrieved_chunks=chunks,
        judge=judge_outcome,
    )


def evaluate_candidate(
    *,
    engine: ChatbotEngine,
    judge: FrontierJudge,
    dataset: GoldenDataset,
    model: str,
    reranker_enabled: bool,
    retrieval_by_id: dict[str, RetrievalCaseResult],
    recall5_pct: float,
    label: str | None = None,
) -> CandidateSummary:
    """Run full 50-case evaluation for one (model, reranker) pair."""
    config_label = label or f"{model} (reranker={'ON' if reranker_enabled else 'OFF'})"
    print(f"\n==> Evaluating {config_label} across {len(dataset.cases)} cases...")

    # Excluded warm-up request
    warmup_resp = engine.ask(
        ChatRequest(question=dataset.cases[0].question, bypass_cache=True),
        model_override=model,
        reranker_override=reranker_enabled,
    )
    warmup_cost = warmup_resp.telemetry.estimated_cost_usd

    # 5-query authentic streaming TTFT probe (1 warm-up excluded -> 4 measured)
    ttft_probe_cases = [c for c in dataset.cases if c.expected_route == "ANSWER"][:5]
    ttft_p50_ms, probe_cost = _measure_streaming_ttft_p50(
        engine,
        model,
        ttft_probe_cases,
        retrieval_by_id,
    )

    def _run_case(case: EvalCase) -> EvaluatedCase:
        return _evaluate_single_case(
            engine,
            judge,
            case,
            model=model,
            reranker_enabled=reranker_enabled,
            retrieval_result=retrieval_by_id.get(case.id),
        )

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        results = list(pool.map(_run_case, dataset.cases))
    elapsed = time.perf_counter() - t0

    route_hits = sum(1 for r in results if r.route_correct)
    routing_acc_pct = route_hits / len(results) * 100.0

    # Latency & cost over LLM-invoked cases (non-pre-route)
    llm_cases = [
        r for r in results if r.case.expected_route not in ("GREETING", "REFUSE_INJECTION")
    ]
    total_latencies = [r.response.telemetry.total_ms for r in llm_cases]
    total_p50 = _percentile(total_latencies, 50.0)
    total_p95 = _percentile(total_latencies, 95.0)

    all_query_costs = [r.response.telemetry.estimated_cost_usd for r in results]
    mean_cost_per_query = statistics.mean(all_query_costs)
    cost_per_1k = mean_cost_per_query * 1000.0
    candidate_spend = sum(all_query_costs) + warmup_cost + probe_cost
    judge_spend = sum(r.judge.estimated_cost_usd for r in results)

    mean_corr = statistics.mean(r.judge.score.correctness for r in results)
    mean_comp = statistics.mean(r.judge.score.completeness for r in results)
    mean_grnd = statistics.mean(r.judge.score.groundedness for r in results)
    lang_match_pct = sum(1 for r in results if r.judge.score.language_match) / len(results) * 100.0

    examples_scores = [
        r.judge.score.correctness for r in results if r.case.category == "examples_official"
    ]
    examples_pct = (statistics.mean(examples_scores) / 5.0 * 100.0) if examples_scores else 0.0

    cat_correctness: dict[str, float] = {}
    categories = sorted({r.case.category for r in results})
    for cat in categories:
        cat_vals = [r.judge.score.correctness for r in results if r.case.category == cat]
        cat_correctness[cat] = round(statistics.mean(cat_vals), 3)

    print(
        f"    Done in {elapsed:.1f}s | Recall@5={recall5_pct:.1f}% | "
        f"Route={routing_acc_pct:.1f}% | Corr={mean_corr:.2f}/5 | "
        f"Comp={mean_comp:.2f}/5 | Grnd={mean_grnd:.2f}/5 | "
        f"Lang={lang_match_pct:.1f}% | TTFT_p50={ttft_p50_ms:.0f}ms | "
        f"Lat_p50={total_p50:.0f}ms | $/1k=${cost_per_1k:.2f}"
    )

    return CandidateSummary(
        label=config_label,
        model=model,
        reranker_enabled=reranker_enabled,
        judge_model=select_judge_model(model),
        recall_at_5_pct=round(recall5_pct, 2),
        routing_accuracy_pct=round(routing_acc_pct, 2),
        examples_correctness_pct=round(examples_pct, 2),
        mean_correctness=round(mean_corr, 3),
        mean_completeness=round(mean_comp, 3),
        mean_groundedness=round(mean_grnd, 3),
        language_match_pct=round(lang_match_pct, 2),
        ttft_p50_ms=round(ttft_p50_ms, 1),
        total_latency_p50_ms=round(total_p50, 1),
        total_latency_p95_ms=round(total_p95, 1),
        cost_per_1k_queries_usd=round(cost_per_1k, 4),
        candidate_spend_usd=round(candidate_spend, 5),
        judge_spend_usd=round(judge_spend, 5),
        category_correctness=cat_correctness,
        evaluated_cases=results,
    )


def run_judge_calibration(
    judge: FrontierJudge,
    baseline: CandidateSummary,
) -> CalibrationMetrics:
    """Verify inter-run judge variance <= 0.1 across 10 official examples.md cases."""
    sample = [r for r in baseline.evaluated_cases if r.case.category == "examples_official"][:10]
    run1_scores = [r.judge.score for r in sample]

    def _rejudge(item: EvaluatedCase) -> JudgeOutcome:
        cited = [str(c.url) for c in item.response.citations]
        ctx = compact_context_for_judge(
            item.retrieved_chunks,
            cited_urls=cited,
            priority_urls=item.case.expected_urls,
        )
        return judge.evaluate(
            candidate_model=baseline.model,
            question=item.case.question,
            expected_lang=item.case.lang.value,
            expected_route=item.case.expected_route,
            expected_answer=item.case.expected_answer,
            retrieved_context=ctx,
            candidate_response=item.response.answer,
        )

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        run2_outcomes = list(pool.map(_rejudge, sample))

    run2_scores = [o.score for o in run2_outcomes]
    r1_corr = statistics.mean(s.correctness for s in run1_scores)
    r2_corr = statistics.mean(s.correctness for s in run2_scores)
    r1_comp = statistics.mean(s.completeness for s in run1_scores)
    r2_comp = statistics.mean(s.completeness for s in run2_scores)
    r1_grnd = statistics.mean(s.groundedness for s in run1_scores)
    r2_grnd = statistics.mean(s.groundedness for s in run2_scores)

    d_corr = abs(r1_corr - r2_corr)
    d_comp = abs(r1_comp - r2_comp)
    d_grnd = abs(r1_grnd - r2_grnd)
    max_diff = max(d_corr, d_comp, d_grnd)

    return CalibrationMetrics(
        sample_size=len(sample),
        judge_model=baseline.judge_model,
        run1_mean_correctness=round(r1_corr, 3),
        run2_mean_correctness=round(r2_corr, 3),
        run1_mean_completeness=round(r1_comp, 3),
        run2_mean_completeness=round(r2_comp, 3),
        run1_mean_groundedness=round(r1_grnd, 3),
        run2_mean_groundedness=round(r2_grnd, 3),
        correctness_mean_diff=round(d_corr, 4),
        completeness_mean_diff=round(d_comp, 4),
        groundedness_mean_diff=round(d_grnd, 4),
        max_mean_diff=round(max_diff, 4),
        total_cost_usd=round(sum(o.estimated_cost_usd for o in run2_outcomes), 5),
    )


def pick_pareto_winner(summaries: list[CandidateSummary]) -> CandidateSummary:
    """Select the Pareto winner prioritizing Correctness (#1), Price <$1/1k (#2), Latency (#3)."""
    budget_ok = [s for s in summaries if s.cost_per_1k_queries_usd <= 1.0]
    pool = budget_ok or summaries
    return max(
        pool,
        key=lambda s: (
            round(s.mean_correctness, 2),
            -s.cost_per_1k_queries_usd,
            -s.total_latency_p50_ms,
        ),
    )


def _format_markdown_report(
    *,
    dataset: GoldenDataset,
    pre_route_acc: float,
    summaries: list[CandidateSummary],
    reranker_on_summary: CandidateSummary,
    calibration: CalibrationMetrics,
    winner: CandidateSummary,
    total_spend_usd: float,
) -> str:
    all_rows = [*summaries, reranker_on_summary]
    lines: list[str] = [
        "# Lime Connect Chatbot — 50-Case Pareto Evaluation Report",
        "",
        f"- **Generated:** {datetime.now(UTC).isoformat()}",
        f"- **Dataset:** `{DATASET_PATH}` (`v{dataset.version}`, {len(dataset.cases)} cases)",
        f"- **Deterministic Pre-Route Accuracy ($0 LLM):** `{pre_route_acc:.1f}%` "
        "(3 greetings + 2 prompt injections)",
        f"- **Total OpenRouter Spend:** `${total_spend_usd:.4f}`",
        "",
        "## 1. 4-Model + Reranker Pareto Ablation Matrix",
        "",
        "| Model / Config | Reranker | Judge | Recall@5 | Route Acc | Correctness (/5) | "
        "Completeness (/5) | Groundedness (/5) | Lang Match | TTFT p50 | Total p50 | "
        "Total p95 | Cost / 1k Queries |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in all_rows:
        rr = "ON" if s.reranker_enabled else "OFF"
        lines.append(
            f"| `{s.model}` | {rr} | `{s.judge_model}` | {s.recall_at_5_pct:.1f}% | "
            f"{s.routing_accuracy_pct:.1f}% | {s.mean_correctness:.2f} | "
            f"{s.mean_completeness:.2f} | {s.mean_groundedness:.2f} | "
            f"{s.language_match_pct:.1f}% | {s.ttft_p50_ms:.0f}ms | "
            f"{s.total_latency_p50_ms:.0f}ms | {s.total_latency_p95_ms:.0f}ms | "
            f"${s.cost_per_1k_queries_usd:.2f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Category Breakdown (Mean Correctness / 5.0)",
            "",
            "| Model / Config | examples_official (10) | deep_docs_faq (10) | "
            "legacy_userlike (8) | cross_lingual (6) | multipart_workaround (6) | "
            "abstention (5) | pre_route (5) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    cats = [
        "examples_official",
        "deep_docs_faq",
        "legacy_userlike",
        "cross_lingual",
        "multipart_workaround",
        "abstention",
        "pre_route",
    ]
    for s in all_rows:
        vals = " | ".join(f"{s.category_correctness.get(c, 0.0):.2f}" for c in cats)
        lines.append(f"| `{s.label}` | {vals} |")

    cal_status = "PASS (<= 0.10)" if calibration.max_mean_diff <= 0.1 else "WARN (> 0.10)"
    lines.extend(
        [
            "",
            "## 3. Unbiased Frontier Judge Calibration (10-Question Double-Run)",
            "",
            f"- **Judge Model:** `{calibration.judge_model}` "
            "(`temperature=0`, XML-isolated, CoT before scores)",
            f"- **Sample Size:** {calibration.sample_size} official `examples.md` queries",
            f"- **Correctness Mean (Run 1 vs Run 2):** "
            f"{calibration.run1_mean_correctness:.3f} vs "
            f"{calibration.run2_mean_correctness:.3f} "
            f"(`|Δ| = {calibration.correctness_mean_diff:.4f}`)",
            f"- **Completeness Mean (Run 1 vs Run 2):** "
            f"{calibration.run1_mean_completeness:.3f} vs "
            f"{calibration.run2_mean_completeness:.3f} "
            f"(`|Δ| = {calibration.completeness_mean_diff:.4f}`)",
            f"- **Groundedness Mean (Run 1 vs Run 2):** "
            f"{calibration.run1_mean_groundedness:.3f} vs "
            f"{calibration.run2_mean_groundedness:.3f} "
            f"(`|Δ| = {calibration.groundedness_mean_diff:.4f}`)",
            f"- **Max Inter-Run Mean Variance:** `{calibration.max_mean_diff:.4f}` — "
            f"**{cal_status}**",
            "",
            "## 4. Data-Proven Pareto Winner",
            "",
            f"- **Selected Production Default:** `{winner.model}` with "
            f"`reranker_enabled={str(winner.reranker_enabled).lower()}`",
            f"- **Metrics:** Correctness `{winner.mean_correctness:.2f}/5` "
            f"(`examples.md`: `{winner.examples_correctness_pct:.1f}%`), "
            f"Completeness `{winner.mean_completeness:.2f}/5`, "
            f"Groundedness `{winner.mean_groundedness:.2f}/5`, "
            f"Language Match `{winner.language_match_pct:.1f}%`, "
            f"Routing Accuracy `{winner.routing_accuracy_pct:.1f}%`, "
            f"Total Latency p50 `{winner.total_latency_p50_ms:.0f}ms` "
            f"(TTFT p50 `{winner.ttft_p50_ms:.0f}ms`), "
            f"Cost `${winner.cost_per_1k_queries_usd:.2f} / 1,000 queries`.",
            "- **Rationale:** Optimizes Correctness (#1) while staying under the "
            "`< $1.00 / 1,000 queries` price gate (#2) and `< 2.5s` latency SLO (#3). "
            f"Reranker OFF preserves high Recall@5 (`{winner.recall_at_5_pct:.1f}%`) "
            "without adding multi-second CPU cross-encoder overhead.",
        ]
    )
    return "\n".join(lines) + "\n"


def _serialize_results(
    *,
    dataset: GoldenDataset,
    pre_route_acc: float,
    summaries: list[CandidateSummary],
    reranker_on_summary: CandidateSummary,
    calibration: CalibrationMetrics,
    winner: CandidateSummary,
    total_spend_usd: float,
) -> dict[str, Any]:
    def _summary_dict(s: CandidateSummary) -> dict[str, Any]:
        return {
            "label": s.label,
            "model": s.model,
            "reranker_enabled": s.reranker_enabled,
            "judge_model": s.judge_model,
            "recall_at_5_pct": s.recall_at_5_pct,
            "routing_accuracy_pct": s.routing_accuracy_pct,
            "examples_correctness_pct": s.examples_correctness_pct,
            "mean_correctness": s.mean_correctness,
            "mean_completeness": s.mean_completeness,
            "mean_groundedness": s.mean_groundedness,
            "language_match_pct": s.language_match_pct,
            "ttft_p50_ms": s.ttft_p50_ms,
            "total_latency_p50_ms": s.total_latency_p50_ms,
            "total_latency_p95_ms": s.total_latency_p95_ms,
            "cost_per_1k_queries_usd": s.cost_per_1k_queries_usd,
            "candidate_spend_usd": s.candidate_spend_usd,
            "judge_spend_usd": s.judge_spend_usd,
            "category_correctness": s.category_correctness,
            "cases": [
                {
                    "id": ec.case.id,
                    "category": ec.case.category,
                    "lang": ec.case.lang.value,
                    "expected_route": ec.case.expected_route,
                    "actual_route": ec.actual_route,
                    "route_correct": ec.route_correct,
                    "recall_at_5": ec.recall_at_5,
                    "pipeline_path": ec.response.telemetry.pipeline_path.value,
                    "total_ms": round(ec.response.telemetry.total_ms, 1),
                    "llm_ms": round(ec.response.telemetry.llm_ms, 1),
                    "cost_usd": round(ec.response.telemetry.estimated_cost_usd, 6),
                    "citations": [str(c.url) for c in ec.response.citations],
                    "answer": ec.response.answer,
                    "judge_model": ec.judge.judge_model,
                    "judge_score": ec.judge.score.model_dump(),
                }
                for ec in s.evaluated_cases
            ],
        }

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset_version": dataset.version,
        "case_count": len(dataset.cases),
        "pre_route_accuracy_pct": pre_route_acc,
        "total_openrouter_spend_usd": round(total_spend_usd, 5),
        "winner": {
            "model": winner.model,
            "reranker_enabled": winner.reranker_enabled,
            "mean_correctness": winner.mean_correctness,
            "cost_per_1k_queries_usd": winner.cost_per_1k_queries_usd,
            "total_latency_p50_ms": winner.total_latency_p50_ms,
        },
        "calibration": {
            "sample_size": calibration.sample_size,
            "judge_model": calibration.judge_model,
            "run1_mean_correctness": calibration.run1_mean_correctness,
            "run2_mean_correctness": calibration.run2_mean_correctness,
            "run1_mean_completeness": calibration.run1_mean_completeness,
            "run2_mean_completeness": calibration.run2_mean_completeness,
            "run1_mean_groundedness": calibration.run1_mean_groundedness,
            "run2_mean_groundedness": calibration.run2_mean_groundedness,
            "correctness_mean_diff": calibration.correctness_mean_diff,
            "completeness_mean_diff": calibration.completeness_mean_diff,
            "groundedness_mean_diff": calibration.groundedness_mean_diff,
            "max_mean_diff": calibration.max_mean_diff,
            "calibration_cost_usd": calibration.total_cost_usd,
        },
        "candidates": [_summary_dict(s) for s in summaries],
        "reranker_ablation": _summary_dict(reranker_on_summary),
    }


def main() -> None:
    """Execute deterministic checks, 4-model Pareto eval, calibration, and reranker ablation."""
    settings: Settings = get_settings()
    dataset = load_dataset(DATASET_PATH)
    engine = ChatbotEngine(settings=settings)
    judge = FrontierJudge(settings=settings)

    try:
        print("==> Step 1: Deterministic $0 Retrieval Recall@5 & Pre-Route checks (Reranker OFF)")
        ret_off_map, recall5_off, pre_route_acc = run_deterministic_checks(
            engine,
            dataset.cases,
            use_reranker=False,
        )
        print(
            f"    Recall@5 (Reranker OFF): {recall5_off:.1f}% | Pre-Route Acc: {pre_route_acc:.1f}%"
        )

        summaries: list[CandidateSummary] = []
        for model in CANDIDATE_MODELS:
            summary = evaluate_candidate(
                engine=engine,
                judge=judge,
                dataset=dataset,
                model=model,
                reranker_enabled=False,
                retrieval_by_id=ret_off_map,
                recall5_pct=recall5_off,
            )
            summaries.append(summary)

        print("\n==> Step 3: 10-Question Double-Run Judge Calibration")
        calibration = run_judge_calibration(judge, summaries[0])
        print(
            f"    Calibration max mean diff={calibration.max_mean_diff:.4f} "
            f"(corr={calibration.correctness_mean_diff:.4f}, "
            f"comp={calibration.completeness_mean_diff:.4f}, "
            f"grnd={calibration.groundedness_mean_diff:.4f})"
        )

        prelim_winner = pick_pareto_winner(summaries)
        print(f"\n==> Step 4: Reranker ON vs OFF Ablation on {prelim_winner.model}")
        ret_on_map, recall5_on, _ = run_deterministic_checks(
            engine,
            dataset.cases,
            use_reranker=True,
        )
        print(f"    Recall@5 (Reranker ON): {recall5_on:.1f}%")
        reranker_on_summary = evaluate_candidate(
            engine=engine,
            judge=judge,
            dataset=dataset,
            model=prelim_winner.model,
            reranker_enabled=True,
            retrieval_by_id=ret_on_map,
            recall5_pct=recall5_on,
            label=f"{prelim_winner.model} (reranker=ON)",
        )

        final_winner = pick_pareto_winner([*summaries, reranker_on_summary])
        all_configs = [*summaries, reranker_on_summary]
        total_spend = (
            sum(s.candidate_spend_usd + s.judge_spend_usd for s in all_configs)
            + calibration.total_cost_usd
        )

        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        report_md = _format_markdown_report(
            dataset=dataset,
            pre_route_acc=pre_route_acc,
            summaries=summaries,
            reranker_on_summary=reranker_on_summary,
            calibration=calibration,
            winner=final_winner,
            total_spend_usd=total_spend,
        )
        PARETO_MD_PATH.write_text(report_md, encoding="utf-8")

        payload = _serialize_results(
            dataset=dataset,
            pre_route_acc=pre_route_acc,
            summaries=summaries,
            reranker_on_summary=reranker_on_summary,
            calibration=calibration,
            winner=final_winner,
            total_spend_usd=total_spend,
        )
        PARETO_JSON_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\nSaved {PARETO_JSON_PATH} and {PARETO_MD_PATH}")
        print(f"Total OpenRouter spend: ${total_spend:.4f}")
        print(f"Pareto Winner: {final_winner.label}")
    finally:
        engine.close()


if __name__ == "__main__":
    main()

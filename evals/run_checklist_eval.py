"""Run checklist sets through `chatbot.answer` with the query cache bypassed.

Usage: python -m evals.run_checklist_eval --label baseline [--max-usd 0.30]
       python -m evals.run_checklist_eval --rejudge evals/results/checklist_baseline.json
The judge uses GEMINI_API_KEY (Google API) when set, otherwise OpenRouter.
The index is copied to a temporary directory so the tracked data/ files are never touched.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import chatbot
from evals.checklist import (
    ChecklistCase,
    LLMJudge,
    NullCache,
    build_answer_fn,
    ensure_judge_independent,
    evaluate_case,
    load_checklist,
    summarize_by_category,
)
from src.config import Settings, resolve_index_dir
from src.rag.engine import ChatbotEngine
from src.rag.llm_client import OpenRouterClient
from src.schemas.models import ChatRequest, ChatResponse

DEFAULT_SETS = (Path("evals/holdout_v1.json"), Path("evals/examples_checklist_v1.json"))
RESULTS_DIR = Path("evals/results")


class _RecordingEngine(ChatbotEngine):
    """ChatbotEngine that remembers the last response of the current thread."""

    last = threading.local()

    def ask(
        self,
        request: ChatRequest,
        model_override: str | None = None,
        reranker_override: bool | None = None,
    ) -> ChatResponse:
        response = super().ask(request, model_override, reranker_override)
        self.last.response = response
        return response


class _RecordingClient(OpenRouterClient):
    """OpenRouterClient that remembers the contexts sent to the answer model.

    The parts of a multi-question message are answered in worker threads; cases run
    one after another, so one shared list is enough.
    """

    contexts: list[str] = []

    def generate_answer(self, question: str, context: str, *args: Any, **kwargs: Any) -> Any:
        self.contexts.append(context)
        return super().generate_answer(question, context, *args, **kwargs)


def run(paths: Sequence[Path], label: str, max_usd: float, context_dir: Path | None) -> None:
    base = Settings()
    ensure_judge_independent(base.chatbot_model)
    spent = 0.0

    with tempfile.TemporaryDirectory() as tmp:
        index_dir = Path(tmp) / "current"
        shutil.copytree(resolve_index_dir(base.data_dir).resolve(), index_dir)
        settings = base.model_copy(update={"data_dir": Path(tmp), "state_dir": Path(tmp)})
        engine = _RecordingEngine(
            settings=settings,
            llm_client=_RecordingClient(settings),
            cache=NullCache(Path(tmp) / "cache.db"),
        )
        judge = LLMJudge(settings, index_dir / "fts.sqlite")
        original_get_engine = chatbot.get_default_engine
        chatbot.get_default_engine = lambda: engine
        report: dict[str, Any] = {
            "label": label,
            "generated_at": datetime.now(UTC).isoformat(),
            "answer_model": settings.chatbot_model,
            "judge_model": judge.model,
            "judge_provider": judge.provider,
            "sets": {},
        }
        try:
            for path in paths:
                dataset = load_checklist(path)
                rows: list[dict[str, Any]] = []
                for case in dataset.cases:
                    if spent >= max_usd:
                        raise SystemExit(f"Spend cap ${max_usd:.2f} reached; run aborted.")
                    row, cost = _run_case(case, judge, context_dir, label)
                    spent += cost
                    rows.append(row)
                    status = "PASS" if row["score"]["passed"] else "FAIL"
                    print(f"{status} {case.id} (spent ${spent:.4f})", flush=True)
                passed = sum(r["score"]["passed"] for r in rows)
                report["sets"][dataset.version] = {
                    "passed": passed,
                    "total": len(rows),
                    "categories": summarize_by_category(rows),
                    "cases": rows,
                }
                print(f"== {dataset.version}: {passed}/{len(rows)}")
                for name, stats in report["sets"][dataset.version]["categories"].items():
                    print(
                        f"   {name}: {stats['passed']}/{stats['total']} cases, "
                        f"{stats['facts_present']}/{stats['facts_total']} facts"
                    )
        finally:
            chatbot.get_default_engine = original_get_engine
            engine.close()

    report["estimated_spend_usd"] = round(spent, 5)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"checklist_{label}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {out} (estimated spend ${spent:.4f})")


def _run_case(
    case: ChecklistCase,
    judge: LLMJudge,
    context_dir: Path | None,
    label: str,
) -> tuple[dict[str, Any], float]:
    _RecordingClient.contexts.clear()
    _RecordingEngine.last.response = None
    engine = chatbot.get_default_engine()
    answer_fn = build_answer_fn(case, lambda request: engine.ask(request).answer, chatbot.answer)
    result = evaluate_case(case, answer_fn, judge)
    response: ChatResponse | None = _RecordingEngine.last.response
    context = "\n\n---\n\n".join(_RecordingClient.contexts)
    if context_dir is not None:
        context_dir.mkdir(parents=True, exist_ok=True)
        (context_dir / f"{label}_{case.id}.txt").write_text(context, encoding="utf-8")

    answer_cost = response.telemetry.estimated_cost_usd if response else 0.0
    row = result.model_dump()
    row.update(
        question=case.question,
        category=case.category,
        fact_count=len(case.required_facts),
        pipeline_path=response.telemetry.pipeline_path.value if response else None,
        total_ms=round(response.telemetry.total_ms) if response else None,
        answer_cost_usd=round(answer_cost, 6),
        source_in_context=(
            any(f"URL: {url}\n" in context for url in case.source_urls)
            if case.source_urls
            else None
        ),
    )
    return row, answer_cost + result.judge_cost_usd


def rejudge(report_path: Path, paths: Sequence[Path]) -> None:
    """Re-grade the saved answers of a report with the current judge (no answer calls)."""
    settings = Settings()
    judge = LLMJudge(settings, resolve_index_dir(settings.data_dir) / "fts.sqlite")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    ensure_judge_independent(report["answer_model"])
    spent = 0.0
    for path in paths:
        dataset = load_checklist(path)
        entry = report["sets"][dataset.version]
        cases = {case.id: case for case in dataset.cases}
        for row in entry["cases"]:
            answer: str = row["answer"]
            result = evaluate_case(cases[row["case_id"]], lambda _q, a=answer: a, judge)
            row.update(result.model_dump())
            spent += result.judge_cost_usd
            print(f"{'PASS' if result.score.passed else 'FAIL'} {result.case_id}", flush=True)
        entry["passed"] = sum(r["score"]["passed"] for r in entry["cases"])
        print(f"== {dataset.version}: {entry['passed']}/{entry['total']}")
    report.update(judge_model=judge.model, judge_provider=judge.provider)
    answer_spend = sum(r["answer_cost_usd"] for s in report["sets"].values() for r in s["cases"])
    report["estimated_spend_usd"] = round(answer_spend + spent, 5)
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Rejudged {report_path} via {judge.provider} (OpenRouter judge spend ${spent:.4f})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--label", help="answer and judge, saving checklist_<label>.json")
    mode.add_argument("--rejudge", type=Path, help="re-grade the answers in a saved report")
    parser.add_argument("--set", dest="sets", type=Path, action="append")
    parser.add_argument("--max-usd", type=float, default=0.30)
    parser.add_argument("--context-dir", type=Path)
    args = parser.parse_args()
    if args.rejudge:
        rejudge(args.rejudge, args.sets or DEFAULT_SETS)
    else:
        run(args.sets or DEFAULT_SETS, args.label, args.max_usd, args.context_dir)


if __name__ == "__main__":
    main()

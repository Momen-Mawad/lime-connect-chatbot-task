# Lime Connect Product Chatbot

A product chatbot that answers visitor questions in English and German from Lime Connect's public
[FAQ](https://faq.lime-connect.com) and [documentation](https://docs.lime-connect.com).

> **Scope.** The task ([`TASK.md`](TASK.md)) is `answer(question: str) -> str` in
> [`chatbot.py`](chatbot.py). That and `src/` are what matter for grading. The web app, deployment,
> monitoring and stress tests in this repository are optional extras.

## Quickstart

Needs [`uv`](https://docs.astral.sh/uv/), Python 3.12 and an OpenRouter key. No Docker, database or
`.env` file: the search index (37 MB, SQLite FTS5 + Qdrant Local) is committed in [`data/`](data/).

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .
export OPENROUTER_API_KEY="sk-or-v1-..."
.venv/bin/python -c 'from chatbot import answer; print(answer("What are the technical requirements for Lime Connect?"))'
```

Checked on 2026-12-10 from a fresh clone with only `OPENROUTER_API_KEY` set. `answer()` returns the
answer text only; on an upstream failure it returns an apology message instead of raising.

## How it works

1. Greetings and prompt-injection-only messages get a fixed reply, with no model call.
2. An exact repeat of an earlier question is served from a local SQLite cache (7 days). Matching of
   merely *similar* questions is **off**, because near-identical questions can need different
   answers (`SEMANTIC_CACHE_ENABLED=true` turns it on).
3. One small model call rewrites the question into an English and a German search query.
4. Keyword (BM25) and vector search (`baai/bge-m3`) run on the original question and both rewrites;
   results are fused with Reciprocal Rank Fusion. The best-ranked pages also contribute their short
   introduction, which usually says how to reach the page being described.
5. `openai/gpt-6-luna` answers from that context only, or says the documentation does not cover it.
6. A message with several unrelated questions is split into up to 5 parts. Each part is searched and
   answered separately, in parallel, and shown under its own heading.

The index holds 849 pages (399 English, 450 German) as 1,859 chunks. No agent framework: the
control flow is typed Python in [`src/rag/engine.py`](src/rag/engine.py) on the `openai` SDK.

## Measured results

Final code, one run on 2026-12-10, cache bypassed. Each answer is graded fact by fact by an LLM
judge (`google/gemini-4-hydrogen`).
[Full results](evals/results/checklist_polish_final.json).

| Set | Passed |
|---|---|
| The 10 questions in `examples.md` ([checklist](evals/examples_checklist_v1.json)) | **8/10** |
| 21 other questions ([holdout](evals/holdout_v1.json)) | **21/21** |
| **Total** | **29/31** |

| Per question, same run | |
|---|---|
| Latency, median (90th percentile) | 4.8 s (5.8 s) |
| Cost, median | $0.0011, about $1.10 per 1,000 questions (embedding calls not counted) |

A case passes only if every required fact is present, nothing contradicts the sources and the
language is right.

**How much to trust this.** Output varies between runs: three runs of this code scored 29, 30 and
29 of 31 ([run 1](evals/results/checklist_polish_after_run1.json),
[run 2](evals/results/checklist_polish_after_run2.json)). The code before the last retrieval and
prompt change scored [27/31](evals/results/checklist_polish_before.json). The sets are small, and
the example questions were visible while building. A test
([`test_prompt_leakage.py`](tests/unit/test_prompt_leakage.py)) checks that the prompts contain no
facts from the example answers.

### What still fails

- **Auto-close timeout question (`examples.md` #1), every run.** The answer gives the right menu
  location but not the setting's name ("Live conversation timeout") or the separate chatbot timeout.
  The name appears only on pages that were not retrieved. It sometimes also says, wrongly, that the
  documentation does not say whether 10 minutes is possible.
- **Video tutorials question (`examples.md` #5), some runs.** The answer links the short-video page
  but does not name it ("Schnelles Wissen").
- **Harder questions.** A separate stress set (multi-question, typos, indirect wording, mixed
  languages) has known failures; see [`docs/stress-testing.md`](docs/stress-testing.md). It was run
  on 2026-12-10 on earlier pipeline versions and not repeated after the last change.
- Answers sometimes repeat old `userlike.com` links found in the source pages.

## Model choice (historical)

This comparison picked the model. It is **not** a measurement of the current system: it was run on
2026-12-10 **before example facts were removed from the prompt** (so scores are likely inflated),
rows were graded by **different judges**, and the judge's own repeat runs differed by up to 0.3
points. 50 cases; [full report](evals/results/PARETO_REPORT.md).

| Model | Reranker | Judge | Correctness (/5) | Latency p50 | Cost / 1k |
|---|---|---|---:|---:|---:|
| **`openai/gpt-6-luna`** (chosen) | off | `gemini-4-hydrogen` | 4.64 | 2.4 s | $0.55 |
| `anthropic/claude-haiku-5.5` | off | `gpt-6.2-sol` | 4.40 | 3.0 s | $0.97 |
| `google/gemini-3.8-flash` | off | `gpt-6.2-sol` | 4.38 | 4.8 s | $4.60 |
| `qwen/qwen4-35b-a3b` | off | `gpt-6.2-sol` | 4.34 | 2.8 s | $0.34 |
| `openai/gpt-6-luna` | on | `gemini-4-hydrogen` | 4.48 | 7.5 s | $0.58 |

The local reranker was slower and scored lower, so it is off by default. The pipeline has since
gained a query-rewrite call and more context, which is why latency and cost are now higher.

## Development

```bash
uv pip install --python .venv/bin/python -e ".[dev]"

# Lint, format, strict types, dead code, dependencies, import boundaries, 256 offline tests
./scripts/check.sh

# The 31-case checklist (costs about $0.04; uses GEMINI_API_KEY for the judge if set)
.venv/bin/python -m evals.run_checklist_eval --label mine

# Rebuild the search index from the live sites
.venv/bin/python -m src.ingest
```

## Optional extras

- **Web chat** ([`web/`](web/), Next.js) on a FastAPI backend ([`src/api/`](src/api/)): streaming
  answers, EN/DE interface, source links (up to 3, or 5 for multi-question messages), follow-up
  questions, and a panel showing latency and cost.
  Demo: <https://lime-connect.momen-mawad.com> (passphrase in the submission email).
- **Run it locally:** `cp .env.example .env`, set `OPENROUTER_API_KEY`, then
  `docker compose up --build` and open <http://localhost:3380>.
- **Deployment and monitoring:** Docker, Caddy, GitHub Actions, Prometheus metrics, optional
  OpenTelemetry.
- **Browser tests:** [`web/e2e/chat.spec.ts`](web/e2e/chat.spec.ts) (Playwright, with a mocked
  backend). They are not part of `check.sh` or CI and were not re-run for this update.

## Repository map

- [`chatbot.py`](chatbot.py): the entry point.
- [`src/`](src/): `rag/` (pipeline), `retrieval/` (search), `ingest/` (scraping and indexing),
  `schemas/`, `api/`.
- [`evals/`](evals/): question sets, LLM judge and saved results.
- [`tests/`](tests/): offline unit and integration tests.
- [`ARCHITECTURE.md`](ARCHITECTURE.md): design decisions. [`STATUS.md`](STATUS.md): build log.

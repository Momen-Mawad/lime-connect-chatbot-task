# SPEC: Lime Connect Product Chatbot (Production RAG + Full-Stack Showcase)

- **Status:** COMPLETED
- **Feature Slug:** lime-connect-chatbot
- **Created Date:** 2026-12-10
- **Owner:** Momen

---

## 1. Context & Scope

### Objective
Build a production-grade, bilingual (EN + DE) product chatbot for **Lime Connect** grounded exclusively in `faq.lime-connect.com` and `docs.lime-connect.com`. The system optimizes for **Correctness (#1)**, **Price (#2)**, and **Latency (#3)** while showcasing end-to-end senior AI engineering craft: Deep Module design, Hybrid RAG, an Adaptive State Machine on the native OpenRouter SDK, automated Golden Dataset + LLM-as-a-Judge evaluation with multi-model Pareto ablations, FastAPI + SSE streaming, a Lime Connect–styled Next.js/Tailwind UI, full 4-layer testing (Unit, Integration, Playwright E2E, LLM Eval), Docker + Caddy, GitHub Actions CI, and live AWS Lightsail deployment.

### In Scope
1. **Zero-Friction Evaluation Entrypoint (`chatbot.py`)**:
   - Exposes `answer(question: str) -> str` directly at repo root.
   - Works out-of-the-box with only `OPENROUTER_API_KEY` set (zero external DB servers required).
   - Uses pre-built embedded hybrid index committed/bundled in `data/` (reproducible via `python -m src.ingest`).
2. **Notaku Ingestion & Chunking Pipeline (`src/ingest/`)**:
   - Async ingestion of EN + DE sitemaps from `faq.lime-connect.com` (204 EN + 234 DE) and `docs.lime-connect.com` (~203 EN + 223 DE) — **~864 pages total**.
   - Parses structured `__NEXT_DATA__` Notion blocks / clean HTML, stripping nav chrome and "Helpful?" feedback widgets, into clean Markdown preserving headings, tables, and canonical URLs.
   - Prepends heading breadcrumbs (`H1 > H2 > H3`) to every chunk for strong lexical and semantic grounding.
   - Hierarchical **Parent-Child chunking** (small child chunks ~300–400 tokens for high-precision retrieval; parent section ~1,000–1,600 tokens returned as LLM context so step-by-step setup guides, tables, and workarounds are never truncated).
   - **Zero-Downtime Atomic Index Swap**: Builds into `./data_next`, runs automated smoke queries against the new index, and atomically swaps `./data_current` symlink (with fallback to `./data` when running standalone).
   - Incremental SHA-256 content hashing for idempotent re-indexing.
3. **Embedded Hybrid Store & Reranking (`src/retrieval/`)**:
   - **SQLite FTS5** (`unicode61` tokenizer for German compound words + exact UI labels/numbers like `"Live conversation timeout"`, `"Datenschutzerklärung"`, `"NEW"`, `"16 MB"`, `"H.264/AAC"`).
   - **Domain Alias Normalization**: Bidirectional query expansion mapping `"Userlike"` ↔ `"Lime Connect"` so legacy product queries hit exact FTS5 & dense matches.
   - **Qdrant Local** (`qdrant-client` embedded disk mode) using **`baai/bge-m3`** (or **`qwen/qwen3-embedding-8b`**) via OpenRouter Embeddings (**$0.01/M tokens** — ~$0.015 full corpus, native multilingual EN+DE strength) with strict `lang` metadata pre-filtering (`en` / `de`) + cross-lingual fallback.
   - **Reciprocal Rank Fusion (RRF)** + **Optional In-Process ONNX Multilingual Reranker** (e.g., FlashRank `ms-marco-MultiBERT-L-12` — zero PyTorch, ~40–80ms CPU, benchmarked via ablation in `evals/`) + Parent-Section deduplication & expansion.
4. **Adaptive RAG State Machine (`src/rag/`)**:
   - Pure Python, deterministic typed State Machine using the native **`openai` SDK** pointed at OpenRouter (`https://openrouter.ai/api/v1`) — deliberately avoiding heavy LangChain/LangGraph framework overhead to minimize cold-start latency, dependency bloat, and failure surface.
   - **Deterministic Pre-LLM Routing**: Handles greetings/chit-chat, prompt-injection attempts, and **Exact + Semantic Query Cache in SQLite** (normalized exact hit OR cosine similarity > 0.96 over cached query embeddings) *before* invoking an LLM.
   - **States**: `PRE_ROUTE_AND_CACHE` → `HYBRID_RETRIEVE_AND_RERANK` → `CONFIDENCE_GATE`:
     - **High confidence (fast path)**: → `GENERATE_STRUCTURED_ANSWER` (enforced JSON schema with `answer_markdown`, `citations`, `confidence`) → `POST_CHECK_AND_CACHE` (**1 LLM call, target p50 < 2.0s**).
     - **Low confidence / cross-lingual miss (fallback path)**: → `REWRITE_AND_FALLBACK_RETRIEVE` (expands/translates query across EN+DE) → if still below abstention threshold, deterministic **Grounded Abstention** (*"I couldn't find that in the Lime Connect docs"*) to prevent hallucinations; otherwise `GENERATE_STRUCTURED_ANSWER` → `POST_CHECK_AND_CACHE`.
   - Exponential backoff + jitter retries (`tenacity`), strict timeouts, and **SQLite Request Telemetry Log** (`retrieval_ms`, `rerank_ms`, `llm_ms`, `ttft_ms`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`).
   - **Lightweight OpenTelemetry Tracing**: `opentelemetry-api` + `opentelemetry-sdk` spans (`retrieve`, `rerank`, `llm_generate`), OTLP-exportable via `OTEL_EXPORTER_OTLP_ENDPOINT` (no mandatory collector daemon required).
5. **FastAPI Production Service (`src/api/`)**:
   - Modular `/api/v1` sub-application with Pydantic v2 DTOs (never exposing internal store schemas).
   - **Optional Demo Passphrase Gate (`DEMO_ACCESS_PASSWORD`)**: When set (enabled on live Lightsail prod; unset by default locally so `chatbot.py` and offline tests have zero friction), `POST /api/v1/auth/verify` validates the passphrase with constant-time `hmac.compare_digest` and sets an HMAC-signed `HttpOnly; SameSite=Lax; Secure` cookie (30-day persistence so reviewers only enter it once). `GET /api/v1/auth/status` reports `{auth_required, authenticated}`. Protected chat endpoints return `401 Unauthorized` without a valid cookie or `X-Demo-Password` header (never hardcoding the passphrase in the public repo).
   - Endpoints:
     - `POST /api/v1/auth/verify` & `GET /api/v1/auth/status` (passphrase gate + persistent signed cookie).
     - `POST /api/v1/chat` (supports `Idempotency-Key` header, returns answer, citations, language, latency breakdown, token usage, estimated USD cost).
     - `POST /api/v1/chat/stream` (SSE token streaming + final telemetry/citations event).
     - `GET /api/v1/health` (public readiness probe verifying SQLite FTS5 + Qdrant local index loaded).
     - `GET /metrics` (Prometheus metrics: request count, latency histograms, cache hit rate, token & USD counters; restricted when auth is enabled or via internal network).
   - Correlation ID middleware (`X-Request-ID`), structured JSON logging, and in-memory token-bucket rate limiting.
6. **Next.js + Tailwind + Motion UI (`web/`)**:
   - Built with **Next.js** (latest stable, standalone output) + **Tailwind CSS** + **Motion** (`motion` from `motion.dev`).
   - Lime Connect–inspired visual design (clean white canvas, crisp slate typography, signature Lime green `#00C46A` accents, subtle Motion transitions).
   - **Branded Passphrase Unlock Screen**: When `/api/v1/auth/status` indicates `auth_required && !authenticated`, renders a clean Lime Connect–styled unlock card that persists the session via the backend's 30-day `HttpOnly` cookie on first visit.
   - Interactive chat experience with EN/DE example question chips, real-time SSE streaming, clickable source citation pills (`faq.lime-connect.com` / `docs.lime-connect.com`), and a collapsible **"Engineering Inspector"** drawer showing live latency breakdown, cache status, retrieval path (fast vs fallback), and estimated query cost.
   - Clean SEO/GEO fundamentals (semantic HTML, meta tags, `/llms.txt`, WCAG 2.2 AA accessibility).
7. **Golden Dataset & LLM-as-a-Judge Eval Harness (`evals/`)**:
   - **Frozen Versioned Dataset (`evals/dataset_v1.json`) — 50 Cases**:
     - `10` official `examples.md` questions (EN + DE)
     - `10` deep Docs & FAQ cases (exact numbers, UI paths, GDPR/IT security, WhatsApp/Channels, EN + DE)
     - `8` legacy `"Userlike"` alias queries (verifying `Userlike` ↔ `Lime Connect` expansion)
     - `6` cross-lingual traps (DE query on EN-only doc & vice versa)
     - `6` multi-part & negative/workaround queries
     - `5` grounded abstention / near-miss unsupported feature queries (`ABSTAIN` route)
     - `5` deterministic pre-route cases (3 greetings + 2 prompt-injection attempts — $0 LLM cost)
   - Each case stores `question`, `expected_answer`, `lang`, `expected_urls`, and `expected_route` (`ANSWER`, `ABSTAIN`, `REFUSE_INJECTION`, `GREETING`) to compute deterministic **Retrieval Recall@5** and **Routing Accuracy** at **$0 cost** before calling the LLM judge.
   - **Unbiased Frontier Judge**: Uses a live-verified frontier judge model on OpenRouter (**`openai/gpt-6.2-sol`** at `$2.00/$10.00/M` or **`google/gemini-4-hydrogen`** at `$1.50/$7.50/M`, avoiding same-family bias) at `temperature=0`, with a 10-question double-run calibration check (`±0.1` inter-run variance).
   - **Chain-of-Thought Before Scores & XML Isolation**: Strict JSON schema requiring `reasoning` *before* integer scores (`correctness`, `completeness`, `groundedness` on explicitly anchored 0–5 rubrics + `language_match`), with `<retrieved_context>`, `<golden_reference>`, and `<candidate_response>` passed in separate XML blocks.
   - **Honest Pareto Ablation Matrix**: Runs with `bypass_cache=True`, excludes the cold warm-up call, and tracks **TTFT**, **p50/p90/p95 total latency**, and **cost per 1,000 queries** across 4 live-verified 2026 OpenRouter models (**`anthropic/claude-haiku-5.5`**, **`openai/gpt-6-luna`**, **`google/gemini-3.8-flash`**, **`qwen/qwen4-35b-a3b`**) + reranker ON/OFF ablation—auto-generating the Markdown Pareto table for `README.md` / `ARCHITECTURE.md`.
   - **CI vs. Manual Split**: PR CI runs zero-cost deterministic checks (`ruff`, `mypy`, `vulture`, `deptry`, `import-linter`, `pytest` unit/integration); full 50-query × 4-model ablation runs via CLI or manual `workflow_dispatch` to avoid wasting OpenRouter credits on every push.
8. **DevOps, CI/CD & Live Deployment**:
   - Multi-stage `Dockerfile.backend` (strictly **zero PyTorch** — ONNX Runtime only for small VPS memory footprint), `Dockerfile.frontend`, `docker-compose.yml`, `docker-compose.prod.yml`, `Caddyfile`.
   - AWS Lightsail provisioning & deploy script configuring a **2GB Linux swap file** to prevent OOMs on 1GB–2GB instances.
   - **Separated, Hardened GitHub Actions CI/CD**:
     - `.github/workflows/ci.yml` (runs on PRs & pushes, **zero secrets**): `scripts/check.sh` (`ruff`, `mypy --strict`, `vulture`, `deptry`, `import-linter`), `pytest` (unit + integration), `tsc --noEmit`, `next build`, Docker build verification.
     - `.github/workflows/deploy.yml` (runs **only** on push to protected `main` after CI passes, scoped to GitHub `production` environment secrets — external fork PRs can never access SSH keys or push to `main`): SSH deploys to Lightsail and verifies `/api/v1/health`.
   - **GitHub Branch Protection** enabled on `main` (owner-only push/merge, required CI status checks, no force-push).
   - Public GitHub repository + live AWS Lightsail VPS deployment.

### Latest Stable Dependencies & Live Documentation Mandate
- **No stale memory**: Before implementing any library (`fastapi`, `pydantic`, `openai`, `qdrant-client`, `flashrank`/`onnxruntime`, `opentelemetry-sdk`, `tenacity`, `next`, `tailwindcss`, `motion`, `playwright`), every builder MUST verify the **latest stable version** (no canary/beta/rc) and consult current official documentation online (via web search / PyPI / npm registry) to ensure up-to-date APIs and zero deprecated patterns.

### Anti-Slop Engineering & Deterministic Back-Pressure Gates (`scripts/check.sh` + CI)
- **Multi-Layer Compiler & Linter Wall**:
  - **Strict Type-Checking**: `mypy --strict` (Python) + `tsc --noEmit` (Next.js/TypeScript).
  - **Complexity & Simplification**: `ruff check` (`F`, `B`, `SIM`, `C90`, `UP`, `I`, `BLE001`, `S110`) + `ruff format --check` (Python) and ESLint/Next lint (TS).
  - **Dead-Code & Dependency Hygiene**: `vulture` + `deptry` (Python) to catch unused code and undeclared/unused dependencies.
  - **Architectural Boundary Enforcement**: `import-linter` contract enforcing Deep Module boundaries (`src.retrieval` and `src.rag` MUST NOT import from `src.api`; `chatbot.py` imports ONLY the public `src.rag` facade).
- **Anti-Tampering Gate**: `scripts/check.sh` fails on bare suppression comments (`# noqa`, `# type: ignore`, `@ts-ignore`, `eslint-disable`) lacking an explicit inline justification reason; linter/type configs are never relaxed to force green builds.
- **Subtraction Bias & Dedicated Refactoring Cadence**: Generalize or delete obsolete code before adding patches; isolate behavior-preserving refactors from feature commits.
- **Heterogeneous & Independent Review**: Builder subagents never grade their own output—isolated specialist agents (`tdd-verification-runner`, `pr-code-reviewer`, `arch-security-reviewer`, `qa-web-auditor`, `seo-geo-auditor`) independently verify tests, spec compliance, security, and Lighthouse/WCAG gates.

### Out of Scope (Anti-Requirements)
- Multi-user accounts, OAuth/SSO, or billing (single shared demo passphrase gate protects the live UI/API without adding account management overhead).
- Ingesting the 5 non-EN/DE locales (`nl`, `es`, `fr`, `it`, `pt`) in v1 (architecture supports adding them via a single config flag, but v1 scopes to EN + DE to maximize retrieval precision and stay well within the $5 budget).
- Heavy orchestration frameworks (LangChain/LangGraph) or external database daemons required to run `chatbot.answer(q)`.
- Mutating or scraping private/authenticated Lime Connect app pages (`app.lime-connect.com`).

### Deep Module Boundary & Pogrebinsky NFRs
- **Deep Module Boundary**: `ChatbotEngine.ask(request: ChatRequest) -> ChatResponse` hides all retrieval, RRF fusion, parent expansion, caching, retry logic, and OpenRouter SDK calls behind one clean Pydantic contract. Both `chatbot.py` (`answer(question) -> str`) and FastAPI (`/api/v1/chat`) are thin adapters over `ChatbotEngine`.
- **Latency SLO**: Cache hit p95 < 20ms; Cache miss fast-path p50 < 2.0s, p95 < 4.5s.
- **Cost Target**: < $0.001 per query (~$1 per 1,000 visitor questions).
- **CAP Stance**: **AP** for read-only knowledge base (embedded local snapshots bundled per container — zero shared DB contention, trivial horizontal scaling behind a load balancer).
- **Resilience**: Exponential backoff with jitter (max 3 attempts) on OpenRouter 429/5xx, explicit timeouts (`15s` LLM, `5s` embedding), and graceful fallback response on total upstream outage (never crashes or leaks stack traces).

---

## 2. Feedforward Gate (Pydantic Schemas & Contracts)

```python
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class LanguageCode(str, Enum):
    EN = "en"
    DE = "de"


class SourceType(str, Enum):
    FAQ = "faq"
    DOCS = "docs"


class PipelinePath(str, Enum):
    CACHE_HIT = "cache_hit"
    FAST_PATH = "fast_path"
    FALLBACK_REWRITE = "fallback_rewrite"
    GUARDRAIL_REFUSAL = "guardrail_refusal"


class DocumentChunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    chunk_id: str = Field(..., min_length=8, max_length=128)
    parent_id: str = Field(..., min_length=8, max_length=128)
    url: HttpUrl
    source: SourceType
    language: LanguageCode
    title: str = Field(..., min_length=1, max_length=300)
    section_path: str = Field(default="", max_length=500)
    text: str = Field(..., min_length=10)
    parent_text: str = Field(..., min_length=10)
    content_hash: str = Field(..., pattern=r"^[a-f0-9]{64}$")


class Citation(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str = Field(..., min_length=1, max_length=300)
    url: HttpUrl
    source: SourceType
    section_path: str = ""
    score: float = Field(..., ge=0.0)


class TelemetryMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    pipeline_path: PipelinePath
    model: str
    retrieval_ms: float = Field(..., ge=0.0)
    rerank_ms: float = Field(default=0.0, ge=0.0)
    llm_ms: float = Field(..., ge=0.0)
    ttft_ms: float = Field(default=0.0, ge=0.0)
    total_ms: float = Field(..., ge=0.0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    cache_hit: bool = False
    cache_similarity: float | None = Field(default=None, ge=0.0, le=1.0)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    language_hint: LanguageCode | None = None
    include_citations: bool = True
    bypass_cache: bool = False

    @field_validator("question")
    @classmethod
    def strip_and_validate_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question must contain at least 2 non-whitespace characters.")
        return cleaned


class ChatResponse(BaseModel):
    answer: str = Field(..., min_length=1)
    language: LanguageCode
    citations: list[Citation] = Field(default_factory=list)
    telemetry: TelemetryMetrics
    created_at: datetime


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    fts_chunk_count: int = Field(..., ge=0)
    vector_chunk_count: int = Field(..., ge=0)
    model: str
    version: str
```

### Public Entrypoint Contract (`chatbot.py`)
```python
def answer(question: str) -> str:
    """Answer a visitor question about Lime Connect using the hybrid RAG engine."""
```

---

## 3. Feedback Gate (Test & Eval Execution Paths)

### Layer 1: Unit Tests (`tests/unit/`) — Zero Network
- `tests/unit/test_schemas.py::test_chat_request_strips_whitespace_and_rejects_blank` — Verifies Pydantic validation rejects empty/1-char strings with `ValidationError`.
- `tests/unit/test_language.py::test_detect_language_english_and_german` — Verifies accurate EN/DE detection on all 10 `examples.md` questions and short edge cases.
- `tests/unit/test_chunker.py::test_hierarchical_chunker_preserves_tables_and_parent_context` — Ensures Markdown tables and FAQ answers are never truncated mid-row and carry valid `parent_id` + SHA-256 `content_hash`.
- `tests/unit/test_rrf.py::test_reciprocal_rank_fusion_merges_and_deduplicates_parents` — Verifies deterministic RRF scoring across BM25 + vector results and parent-section deduplication.
- `tests/unit/test_state_machine.py::test_fast_path_skips_query_rewrite_on_high_confidence` — Mocks retriever + OpenRouter client; asserts exactly 1 LLM call when retrieval score >= threshold.
- `tests/unit/test_state_machine.py::test_fallback_path_triggers_cross_lingual_rewrite_on_low_confidence` — Asserts query rewrite + second retrieval triggers when top score < threshold.
- `tests/unit/test_state_machine.py::test_cache_hit_returns_without_llm_call` — Asserts repeated normalized queries return cached response with `cache_hit=True` and 0 LLM calls.
- `tests/unit/test_state_machine.py::test_prompt_injection_and_upstream_timeout_handled_gracefully` — Verifies guardrail refusal on injection attempt and safe fallback (no unhandled crash) when OpenRouter times out after retries.

### Layer 2: API Integration Tests (`tests/integration/`) — Zero Network (Mocked OpenRouter, Real SQLite FTS5 + Qdrant Local Fixture)
- `tests/integration/test_api.py::test_health_endpoint_reports_index_counts` — `GET /api/v1/health` returns `200` with non-zero FTS5 & Qdrant counts.
- `tests/integration/test_api.py::test_auth_gate_blocks_unauthenticated_chat_and_sets_cookie` — When `DEMO_ACCESS_PASSWORD` is configured, verifies `401` on `/api/v1/chat` without cookie, `401` on wrong password, and `200` + `HttpOnly` cookie on valid `/api/v1/auth/verify`.
- `tests/integration/test_api.py::test_chat_endpoint_returns_answer_citations_and_telemetry` — `POST /api/v1/chat` returns valid `ChatResponse` DTO, `X-Request-ID` header, and citations.
- `tests/integration/test_api.py::test_chat_endpoint_rejects_invalid_payload_422` — Empty/oversized question returns `422 Unprocessable Entity`.
- `tests/integration/test_api.py::test_chat_idempotency_key_returns_consistent_response` — Duplicate `POST /api/v1/chat` with same `Idempotency-Key` returns cached response.
- `tests/integration/test_api.py::test_chat_stream_endpoint_emits_sse_events` — `POST /api/v1/chat/stream` emits `token`, `citations`, and `done` SSE events.
- `tests/integration/test_api.py::test_metrics_endpoint_exposes_prometheus_format` — `GET /metrics` returns `200` with `chatbot_requests_total` and latency histogram.
- `tests/integration/test_chatbot_entrypoint.py::test_root_chatbot_answer_signature_and_return_type` — Calls `chatbot.answer(...)` directly and verifies `str` return with non-empty grounded content.

### Layer 3: Golden Dataset & LLM-as-a-Judge Eval (`evals/`) — Live OpenRouter
- `evals/run_eval.py` runs all 50 frozen cases in `evals/dataset_v1.json` (10 official `examples.md` + 40 curated EN/DE/legacy/cross-lingual/negative/adversarial cases) across candidate OpenRouter models.
- Target acceptance gate: **>= 90% mean factual correctness** on `examples.md`, **100% language match**, **p50 latency < 2.5s**, **< $0.001/query**.

### Layer 4: Playwright E2E Tests (`web/e2e/`)
- `web/e2e/chat.spec.ts`:
  - Renders Lime Connect–styled landing & chat interface with zero console/network errors.
  - Submits an English question chip → streams answer → displays clickable citation links + Engineering Inspector telemetry.
  - Submits a German question → returns German answer with German citations.
  - Handles API error state gracefully with user-friendly retry UI.

### Layer 5: Automated Specialist Audits (Before Final Delivery)
- **`qa-web-auditor`**: Headless Lighthouse (`>=85` Perf / `>=95` A11y / `>=90` Best Practices / `>=90` SEO) + axe-core WCAG 2.2 AA check.
- **`arch-security-reviewer`**: Pogrebinsky NFRs, Deep Module Pydantic boundaries, and OWASP security review.
- **`pr-code-reviewer`**: Dual-axis Spec Compliance & Code Quality review.
- **`seo-geo-auditor`**: Meta tags, structured data, and `/llms.txt` check.

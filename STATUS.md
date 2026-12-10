# Project Status & Execution Roadmap

**Last Updated:** 2026-12-10  
**Current Milestone / Focus:** Wave 5B Complete — Public GitHub Repo, Green CI & Live AWS Lightsail Production (`https://lime-connect.momen-mawad.com`)  
**Spec:** [`docs/exec-plans/completed/lime-connect-chatbot.md`](docs/exec-plans/completed/lime-connect-chatbot.md) (`COMPLETED`)

## Current State (2026-12-10, pipeline `page-intro-1`)

The ticket list below is the original build log; its details describe the system as first built.
Since then:

- Similar-question (semantic) caching is off by default; exact-match caching stays.
- Retrieved pages include their short introduction, and two generic prompt rules ask for fuller
  answers.
- `./scripts/check.sh` passes with 256 tests. The 31-case checklist scored 29/31
  (`evals/results/checklist_polish_final.json`); two earlier runs of the same code scored 29 and 30.
- Not re-run on this version: stress sets, 50-case model comparison, Playwright, Lighthouse, axe.

---

## Dependency & Wave Execution Graph

```text
Wave 0: [Ticket 1] ──┐
        [Ticket 2] ──┼──▶ [Ticket 3]
                     │
Wave 1: [Ticket 4] ◀─┘
          ├──▶ [Ticket 5] ──┐
          └──▶ [Ticket 6] ──┼──▶ [Ticket 7]
                            │
Wave 2:   ┌─────────────────┼─────────────────┐
          ▼                 ▼                 ▼
      [Ticket 8]        [Ticket 9]       [Ticket 10]
      (Core RAG)        (FastAPI)        (Next.js UI)
          │                 │                 │
Wave 3:   ├──▶ [Ticket 11]  │                 │
          ├──▶ [Ticket 13]  │                 │
          └───────┬─────────┴──▶ [Ticket 12]  │
                            └────────┬────────┘
                                     ▼
                                 [Ticket 14]
                                     │
Wave 4:   ┌──────────┬──────────┬────┴─────┬──────────┐
          ▼          ▼          ▼          ▼          ▼
      [Ticket 15] [Ticket 16] [Ticket 17] [Ticket 18] [Ticket 19]
          │          │          │          │          │
Wave 5:   └──────────┴──────────┴────┬─────┴──────────┘
                                     ▼
                                 [Ticket 20] ──▶ [Ticket 21] ──▶ [Ticket 22]
```

> **Invariants for All Builders:**
> - **Latest Stable Verification:** Before pinning or writing code for any library, verify its latest stable version (no canary/beta/rc) and official docs online.
> - **Zero Disjoint Collision:** Never modify files outside your assigned ticket's **Owned Files** list.
> - **Anti-Slop Gate:** No bare `# noqa`, `# type: ignore`, `@ts-ignore`, or `eslint-disable` comments without explicit inline justification; never relax linter/type configs.

---

## Wave 0: Scaffold & CI/Gates

- [x] **Ticket 1: Python Project Scaffold, Tooling Config & Quality Gate (`scripts/check.sh`)** — `DONE`
  - **Owner:** `fastapi-backend-builder`
  - **Dependencies:** None
  - **Owned Files:**
    - `pyproject.toml`
    - `scripts/check.sh`
    - `.env.example`, `.gitignore`, `.python-version`
    - `src/__init__.py`, `src/schemas/__init__.py`, `src/utils/__init__.py`, `src/ingest/__init__.py`, `src/retrieval/__init__.py`, `src/rag/__init__.py`, `src/api/__init__.py`
  - **Acceptance Criteria:**
    - Pins latest stable Python dependencies (`fastapi`, `pydantic`, `pydantic-settings`, `openai`, `qdrant-client`, `flashrank`, `onnxruntime`, `opentelemetry-api`, `opentelemetry-sdk`, `tenacity`, `httpx`, `beautifulsoup4`, `prometheus-client`, `ruff`, `mypy`, `vulture`, `deptry`, `import-linter`, `pytest`, `pytest-asyncio`) with **zero PyTorch**.
    - Configures `ruff` (`F`, `B`, `SIM`, `C90`, `UP`, `I`, `BLE001`, `S110`), `mypy --strict`, `vulture`, `deptry`, and `import-linter` contracts (`src.retrieval` & `src.rag` MUST NOT import `src.api`; `chatbot.py` imports ONLY `src.rag`).
    - `scripts/check.sh` enforces anti-tampering (fails on bare `# noqa`, `# type: ignore`, `@ts-ignore`, `eslint-disable` lacking inline reason) and exits `0` on the empty scaffold.

- [x] **Ticket 2: Next.js Standalone Frontend Scaffold (`web/`)** — `DONE`
  - **Owner:** `nextjs-react-builder`
  - **Dependencies:** None (parallel with Ticket 1)
  - **Owned Files:**
    - `web/package.json`, `web/package-lock.json`
    - `web/tsconfig.json`, `web/next.config.ts`
    - `web/eslint.config.mjs`, `web/postcss.config.mjs`
    - `web/playwright.config.ts`
    - `web/src/app/layout.tsx`, `web/src/app/globals.css`, `web/src/app/page.tsx`
  - **Acceptance Criteria:**
    - Pins latest stable `next` (`output: "standalone"`), `react`, `react-dom`, `tailwindcss`, `motion`, `lucide-react`, `@playwright/test`, `@axe-core/playwright`, and `typescript`.
    - `npx tsc --noEmit`, `npm run lint`, and `npm run build` exit `0` inside `web/`.

- [x] **Ticket 3: Dockerfiles, Caddyfile & Hardened GitHub Actions CI/CD** — `DONE`
  - **Owner:** `devops-infra-builder`
  - **Dependencies:** `Ticket 1, Ticket 2`
  - **Owned Files:**
    - `Dockerfile.backend`, `Dockerfile.frontend`
    - `docker-compose.yml`, `docker-compose.prod.yml`
    - `Caddyfile`
    - `.github/workflows/ci.yml`, `.github/workflows/deploy.yml`
  - **Acceptance Criteria:**
    - `Dockerfile.backend` is multi-stage and verified to contain **zero PyTorch** (ONNX Runtime only).
    - `.github/workflows/ci.yml` runs on PRs/pushes with **zero secrets**: executes `scripts/check.sh`, `pytest` (unit + integration), `tsc --noEmit`, `next build`, and Docker image builds.
    - `.github/workflows/deploy.yml` triggers **only** on push to `main` scoped to `production` environment secrets, SSH-deploys via `docker-compose.prod.yml`, and verifies `GET /api/v1/health`.

---

## Wave 1: Schemas & Notaku Ingestion/Hybrid Index

- [x] **Ticket 4: Core Pydantic v2 Contracts, Engine Protocol, Config & EN/DE Language Utilities** — `DONE`
  - **Owner:** `fastapi-backend-builder`
  - **Dependencies:** `Ticket 1`
  - **Owned Files:**
    - `src/schemas/models.py`, `src/schemas/protocols.py`, `src/schemas/__init__.py`
    - `src/config.py`
    - `src/utils/language.py`, `src/utils/__init__.py`
  - **Acceptance Criteria:**
    - Implements exact SPEC Feedforward Gate DTOs (`LanguageCode`, `SourceType`, `PipelinePath`, `DocumentChunk`, `Citation`, `TelemetryMetrics`, `ChatRequest`, `ChatResponse`, `HealthResponse`) plus `AuthVerifyRequest`, `AuthStatusResponse`, and `ChatbotEngineProtocol` (enabling parallel Wave 2 work).
    - `src/config.py` resolves `./data_current` symlink with fallback to `./data` and reads `OPENROUTER_API_KEY`, `DEMO_ACCESS_PASSWORD`, timeouts (`15s` LLM, `5s` embedding), and `OTEL_EXPORTER_OTLP_ENDPOINT`.
    - `src/utils/language.py` provides deterministic EN/DE detection and bidirectional `"Userlike"` ↔ `"Lime Connect"` alias normalization.
    - `scripts/check.sh` passes cleanly.

- [x] **Ticket 5: Notaku Async Sitemap Ingestion & Hierarchical Parent-Child Chunker (`src/ingest/`)** — `DONE`
  - **Owner:** `rag-pipeline-builder`
  - **Dependencies:** `Ticket 4`
  - **Owned Files:**
    - `src/ingest/sitemap.py`
    - `src/ingest/parser.py`
    - `src/ingest/chunker.py`
    - `src/ingest/pipeline.py`, `src/ingest/__main__.py`
  - **Acceptance Criteria:**
    - Asynchronously fetches EN + DE sitemaps from `faq.lime-connect.com` and `docs.lime-connect.com` (~864 pages total, excluding non-EN/DE locales).
    - Parses `__NEXT_DATA__` Notion blocks / HTML fallback into clean Markdown preserving headings, Markdown tables, and canonical URLs while stripping nav chrome and `"Helpful?"` widgets.
    - Emits immutable `DocumentChunk` records with `H1 > H2 > H3` heading breadcrumbs, ~300–400 token child chunks, ~1,000–1,600 token parent sections (never splitting Markdown tables mid-row), and SHA-256 `content_hash`.

- [x] **Ticket 6: Embedded Hybrid Store (SQLite FTS5 + Qdrant Local), RRF & ONNX Reranker (`src/retrieval/`)** — `DONE`
  - **Owner:** `rag-pipeline-builder`
  - **Dependencies:** `Ticket 4` (parallel with Ticket 5 via `DocumentChunk` contract)
  - **Owned Files:**
    - `src/retrieval/fts_store.py`
    - `src/retrieval/vector_store.py`
    - `src/retrieval/hybrid.py`
    - `src/retrieval/atomic_swap.py`
    - `src/retrieval/__init__.py`
  - **Acceptance Criteria:**
    - `fts_store.py` builds SQLite FTS5 (`unicode61`) + parent-section table with incremental SHA-256 upsert.
    - `vector_store.py` configures Qdrant Local embedded disk mode using OpenRouter embeddings (`baai/bge-m3` / `qwen/qwen3-embedding-8b`) with retry/backoff, `5s` timeout, strict `lang` metadata pre-filtering, and cross-lingual fallback.
    - `hybrid.py` implements bidirectional `"Userlike"` ↔ `"Lime Connect"` query expansion, Reciprocal Rank Fusion (RRF), optional FlashRank ONNX `ms-marco-MultiBERT-L-12` reranker (`reranker_enabled` flag), and parent-section deduplication.
    - `atomic_swap.py` builds into `./data_next`, runs smoke queries, and atomically swaps `./data_current` symlink (with `./data` fallback).

- [x] **Ticket 7: Full Corpus Index Build & Committed Knowledge Snapshot (`data/`)** — `DONE`
  - **Owner:** `rag-pipeline-builder`
  - **Dependencies:** `Ticket 5, Ticket 6`
  - **Owned Files:**
    - `src/ingest/indexer.py` (wires `pipeline.py` → `fts_store` + `vector_store` + `atomic_swap`)
    - `data/` (pre-built embedded SQLite FTS5 + Qdrant Local index for EN + DE FAQ & Docs)
  - **Acceptance Criteria:**
    - `python -m src.ingest` completes full EN + DE ingestion (~864 pages, ~$0.015 embedding cost), passes automated smoke queries, and leaves idempotent re-runs at `0` new embeddings when content hashes match.
    - `data/` contains verified non-zero FTS5 and Qdrant Local chunk counts ready for zero-friction `chatbot.answer(q)`.

---

## Wave 2: Parallel Core RAG + FastAPI + Next.js UI

- [x] **Ticket 8: Adaptive RAG State Machine, SQLite Cache/Telemetry, OpenTelemetry & `chatbot.py`** — `DONE`
  - **Owner:** `rag-pipeline-builder`
  - **Dependencies:** `Ticket 4, Ticket 7` (parallel with Tickets 9 & 10)
  - **Owned Files:**
    - `src/rag/cache.py`
    - `src/rag/telemetry.py`
    - `src/rag/prompts.py`
    - `src/rag/engine.py`
    - `src/rag/__init__.py`
    - `chatbot.py`
  - **Acceptance Criteria:**
    - Implements Deep Module `ChatbotEngine.ask(request: ChatRequest) -> ChatResponse` and `ChatbotEngine.stream(...)` satisfying `ChatbotEngineProtocol` on the native `openai` SDK pointed at OpenRouter (zero LangChain/LangGraph).
    - Deterministic pre-LLM router handles greetings, prompt-injection refusals, and SQLite exact + semantic (cosine > 0.96) query cache before calling any LLM.
    - Executes `PRE_ROUTE_AND_CACHE` → `HYBRID_RETRIEVE_AND_RERANK` → `CONFIDENCE_GATE` → `GENERATE_STRUCTURED_ANSWER` (fast path: 1 LLM call) or `REWRITE_AND_FALLBACK_RETRIEVE` → grounded abstention / answer → `POST_CHECK_AND_CACHE`.
    - Uses `tenacity` exponential backoff + jitter (max 3 attempts, `15s` LLM timeout), logs SQLite Request Telemetry, and emits OpenTelemetry spans (`retrieve`, `rerank`, `llm_generate`).
    - `chatbot.py` exposes `answer(question: str) -> str` importing ONLY from `src.rag`, working with only `OPENROUTER_API_KEY` set.

- [x] **Ticket 9: FastAPI Production Service, Passphrase Auth Gate, SSE & Prometheus (`src/api/`)** — `DONE`
  - **Owner:** `fastapi-backend-builder`
  - **Dependencies:** `Ticket 4, Ticket 7` (parallel with Tickets 8 & 10 via `ChatbotEngineProtocol`)
  - **Owned Files:**
    - `src/api/auth.py`
    - `src/api/middleware.py`
    - `src/api/metrics.py`
    - `src/api/routes.py`
    - `src/api/app.py`
    - `src/api/__init__.py`
  - **Acceptance Criteria:**
    - Exposes `/api/v1` sub-application returning Pydantic v2 DTOs: `POST /api/v1/auth/verify`, `GET /api/v1/auth/status`, `POST /api/v1/chat` (`Idempotency-Key` support), `POST /api/v1/chat/stream` (SSE `token`, `citations`, `done` events), `GET /api/v1/health`, and `GET /metrics` (Prometheus format).
    - When `DEMO_ACCESS_PASSWORD` is set, validates passphrase using `hmac.compare_digest`, sets 30-day HMAC-signed `HttpOnly; SameSite=Lax; Secure` cookie, supports `X-Demo-Password` header, and blocks unauthenticated `/api/v1/chat*` & restricted `/metrics` with `401`.
    - Includes `X-Request-ID` correlation middleware, structured JSON logging, and in-memory token-bucket rate limiting.

- [x] **Ticket 10: Lime Connect–Styled Next.js + Tailwind + Motion UI (`web/`)** — `DONE`
  - **Owner:** `nextjs-react-builder`
  - **Dependencies:** `Ticket 2, Ticket 4` (parallel with Tickets 8 & 9)
  - **Owned Files:**
    - `web/src/lib/types.ts`, `web/src/lib/api.ts`
    - `web/src/components/UnlockGate.tsx`, `web/src/components/ChatShell.tsx`, `web/src/components/MessageList.tsx`, `web/src/components/CitationPills.tsx`, `web/src/components/EngineeringInspector.tsx`
    - `web/src/app/page.tsx`, `web/src/app/layout.tsx`, `web/src/app/globals.css`
    - `web/public/llms.txt`, `web/public/robots.txt`
  - **Acceptance Criteria:**
    - Lime Connect visual theme (clean white canvas, slate typography, `#00C46A` Lime green accents, `motion` transitions).
    - Queries `/api/v1/auth/status` on mount; renders branded `UnlockGate` if `auth_required && !authenticated` and persists 30-day `HttpOnly` session cookie via `/api/v1/auth/verify`.
    - Supports EN/DE example question chips, real-time SSE streaming, clickable `faq.lime-connect.com` / `docs.lime-connect.com` citation pills, collapsible Engineering Inspector (latency breakdown, cache status, pipeline path, USD cost), and accessible retry banner on API failures.
    - Implements semantic HTML, meta tags, JSON-LD, `/llms.txt`, `/robots.txt`, and WCAG 2.2 AA compliance; `tsc --noEmit` and `next build` pass cleanly.

---

## Wave 3: 4-Layer Tests + 50-Case Pareto Eval + Playwright E2E

- [x] **Ticket 11: Layer 1 Unit Tests (`tests/unit/`) — Zero Network** — `DONE`
  - **Owner:** `tdd-verification-runner`
  - **Dependencies:** `Ticket 4, Ticket 5, Ticket 6, Ticket 8`
  - **Owned Files:**
    - `tests/conftest.py`
    - `tests/unit/test_schemas.py`, `tests/unit/test_language.py`, `tests/unit/test_chunker.py`, `tests/unit/test_rrf.py`, `tests/unit/test_state_machine.py`
  - **Acceptance Criteria:**
    - Implements all 8 SPEC Layer 1 unit test cases (`test_chat_request_strips_whitespace_and_rejects_blank`, `test_detect_language_english_and_german`, `test_hierarchical_chunker_preserves_tables_and_parent_context`, `test_reciprocal_rank_fusion_merges_and_deduplicates_parents`, `test_fast_path_skips_query_rewrite_on_high_confidence`, `test_fallback_path_triggers_cross_lingual_rewrite_on_low_confidence`, `test_cache_hit_returns_without_llm_call`, `test_prompt_injection_and_upstream_timeout_handled_gracefully`).
    - Runs 100% offline with zero network calls and passes `pytest tests/unit`.

- [x] **Ticket 12: Layer 2 API & `chatbot.py` Integration Tests (`tests/integration/`) — Zero Network** — `DONE`
  - **Owner:** `tdd-verification-runner`
  - **Dependencies:** `Ticket 8, Ticket 9`
  - **Owned Files:**
    - `tests/integration/conftest.py`
    - `tests/integration/test_api.py`
    - `tests/integration/test_chatbot_entrypoint.py`
  - **Acceptance Criteria:**
    - Uses real temporary SQLite FTS5 + Qdrant Local index fixtures and mocked OpenRouter client (zero network).
    - Implements all 8 SPEC Layer 2 tests (`test_health_endpoint_reports_index_counts`, `test_auth_gate_blocks_unauthenticated_chat_and_sets_cookie`, `test_chat_endpoint_returns_answer_citations_and_telemetry`, `test_chat_endpoint_rejects_invalid_payload_422`, `test_chat_idempotency_key_returns_consistent_response`, `test_chat_stream_endpoint_emits_sse_events`, `test_metrics_endpoint_exposes_prometheus_format`, `test_root_chatbot_answer_signature_and_return_type`).
    - Passes `pytest tests/integration`.

- [x] **Ticket 13: Layer 3 Golden Dataset (`evals/dataset_v1.json`) & 4-Model Pareto LLM-as-a-Judge Eval** — `DONE`
  - **Owner:** `evals-harness-builder`
  - **Dependencies:** `Ticket 7, Ticket 8`
  - **Owned Files:**
    - `evals/__init__.py`, `evals/dataset_v1.json`, `evals/judge.py`, `evals/run_eval.py`
    - `evals/results/pareto_report.md`, `evals/results/pareto_results.json`
  - **Acceptance Criteria:**
    - `evals/dataset_v1.json` contains exactly 50 frozen cases (`10` `examples.md`, `10` deep Docs/FAQ, `8` `"Userlike"` alias, `6` cross-lingual traps, `6` multi-part/workaround, `5` `ABSTAIN`, `5` deterministic pre-route).
    - Computes deterministic **Retrieval Recall@5** and **Routing Accuracy** at $0 LLM cost before invoking the judge.
    - Frontier judge (`openai/gpt-6.2-sol` or `google/gemini-4-hydrogen`, `temperature=0`) outputs Chain-of-Thought `reasoning` before 0–5 rubric scores (`correctness`, `completeness`, `groundedness`, `language_match`) using XML isolation blocks and passes 10-question double-run calibration (`±0.1` variance).
    - Runs 4-model Pareto matrix (`anthropic/claude-haiku-5.5`, `openai/gpt-6-luna`, `google/gemini-3.8-flash`, `qwen/qwen4-35b-a3b`) + reranker ON/OFF ablation (`bypass_cache=True`, warm-up excluded), outputting Markdown Pareto table and meeting acceptance gate (`>= 90%` correctness on `examples.md`, `100%` language match, `p50 < 2.5s`, `< $0.001/query`).

- [x] **Ticket 14: Layer 4 Playwright E2E Suite (`web/e2e/chat.spec.ts`)** — `DONE`
  - **Owner:** `nextjs-react-builder`
  - **Dependencies:** `Ticket 9, Ticket 10`
  - **Owned Files:**
    - `web/e2e/chat.spec.ts`
  - **Acceptance Criteria:**
    - Verifies Lime Connect UI renders with zero console/network errors, EN chip streams answer + clickable citations + Engineering Inspector telemetry, DE question returns German answer + German citations, passphrase unlock gate persists session cookie when enabled, and API failure renders accessible retry UI.
    - `npx playwright test` exits `0`.

---

## Wave 4: Independent Specialist Audits

- [x] **Ticket 15: Independent TDD & Anti-Slop Gate Verification** — `DONE`
  - **Owner:** `tdd-verification-runner`
  - **Dependencies:** `Ticket 11, Ticket 12, Ticket 13, Ticket 14`
  - **Owned Files:**
    - `docs/audits/verification-report.md`
  - **Acceptance Criteria:**
    - Runs full `scripts/check.sh`, `pytest tests/unit tests/integration`, `tsc --noEmit`, `npm run lint`, `next build`, and `npx playwright test` end-to-end and logs exact exit codes and counts.

- [x] **Ticket 16: Independent Headless Lighthouse & WCAG 2.2 AA Accessibility Audit** — `DONE`
  - **Owner:** `qa-web-auditor`
  - **Dependencies:** `Ticket 14` (parallel with Tickets 15, 17, 18, 19)
  - **Owned Files:**
    - `docs/audits/qa-web-audit.md`
  - **Acceptance Criteria:**
    - Verifies Lighthouse scores (`>=85` Performance, `>=95` Accessibility, `>=90` Best Practices, `>=90` SEO) and zero critical/serious axe-core WCAG 2.2 AA violations.

- [x] **Ticket 17: Independent Architecture, Pogrebinsky NFR & OWASP Security Review** — `DONE`
  - **Owner:** `arch-security-reviewer`
  - **Dependencies:** `Ticket 11, Ticket 12` (parallel with Tickets 15, 16, 18, 19)
  - **Owned Files:**
    - `docs/audits/arch-security-audit.md`
  - **Acceptance Criteria:**
    - Verifies Deep Module boundaries, Pogrebinsky NFRs (latency SLO, cost target, AP stance, OpenRouter retry/timeout resilience), `hmac.compare_digest` + `HttpOnly` cookie gate, prompt-injection guardrails, zero-PyTorch container footprint, and fork-safe CI secret isolation.

- [x] **Ticket 18: Independent Dual-Axis PR Code Review (Spec Compliance + Code Quality)** — `DONE`
  - **Owner:** `pr-code-reviewer`
  - **Dependencies:** `Ticket 11, Ticket 12, Ticket 13, Ticket 14` (parallel with Tickets 15, 16, 17, 19)
  - **Owned Files:**
    - `docs/audits/pr-code-review.md`
  - **Acceptance Criteria:**
    - Confirms 100% alignment with `docs/exec-plans/active/lime-connect-chatbot.md` contracts and Anti-Requirements, zero duplicated logic, and zero unaddressed critical/major findings.

- [x] **Ticket 19: Independent SEO & GEO Audit (Meta Tags, Structured Data & `/llms.txt`)** — `DONE`
  - **Owner:** `seo-geo-auditor`
  - **Dependencies:** `Ticket 10, Ticket 14` (parallel with Tickets 15, 16, 17, 18)
  - **Owned Files:**
    - `docs/audits/seo-geo-audit.md`
  - **Acceptance Criteria:**
    - Validates semantic HTML landmarks, OpenGraph/canonical meta tags, JSON-LD schema, `/robots.txt`, and `/llms.txt`.

---

## Wave 5: Docs + Public GitHub Repo + AWS Lightsail Deploy

- [x] **Ticket 20: Repository System-of-Record Documentation & Pareto Report Sync** — `DONE`
  - **Owner:** `docs-release-builder`
  - **Dependencies:** `Ticket 13, Ticket 15, Ticket 16, Ticket 17, Ticket 18, Ticket 19`
  - **Owned Files:**
    - `README.md`, `AGENTS.md`, `ARCHITECTURE.md`
    - `docs/references/UBIQUITOUS_LANGUAGE.md`
    - `docs/generated/api-routes.md`
    - `docs/memory/lessons_learned.md`
  - **Acceptance Criteria:**
    - `README.md` documents zero-friction `chatbot.answer(q)` usage, live demo unlock notes, architecture summary, and embeds the auto-generated 4-model Pareto ablation table from `evals/results/pareto_report.md`.
    - `AGENTS.md` stays concise (~100 lines) as Map-and-Pointer router; `ARCHITECTURE.md` and `docs/generated/api-routes.md` match implemented code 1:1.

- [x] **Ticket 21: Public GitHub Repository, Branch Protection & Green CI** — `DONE`
  - **Owner:** `devops-infra-builder`
  - **Dependencies:** `Ticket 3, Ticket 15, Ticket 20`
  - **Owned Files:**
    - `scripts/setup_github.sh`
  - **Acceptance Criteria:**
    - Public GitHub repo created and pushed; `main` branch protection enabled (owner-only push/merge, required `ci.yml` status checks, no force-push).
    - GitHub `production` environment secrets configured without hardcoding any passphrase or API key in git; `.github/workflows/ci.yml` passes green on GitHub.

- [x] **Ticket 22: AWS Lightsail Provisioning (2GB Swap), Live Deployment & Smoke Verification** — `DONE`
  - **Owner:** `devops-infra-builder`
  - **Dependencies:** `Ticket 21`
  - **Owned Files:**
    - `scripts/deploy_lightsail.sh`
  - **Acceptance Criteria:**
    - AWS Lightsail instance provisioned with **2GB Linux swap file**, Docker + Compose, and Caddy TLS.
    - `.github/workflows/deploy.yml` completes successfully; live `GET /api/v1/health` returns `200 ok`.
    - Live passphrase gate returns `401` unauthenticated, sets 30-day `HttpOnly` cookie on `/api/v1/auth/verify`, and streams grounded EN/DE answers with citations in production.

---

## Tech Debt & Deferred Items
- *2026-12-10*: Additional 5 locales (`nl`, `es`, `fr`, `it`, `pt`) deferred beyond v1 per SPEC Anti-Requirements (supported via config flag in `src/ingest/` when prioritized).

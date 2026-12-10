# Lime Connect Product Chatbot

Bilingual (**EN + DE**) production Hybrid RAG product chatbot grounded exclusively in Lime Connect's public knowledge bases ([`faq.lime-connect.com`](https://faq.lime-connect.com) and [`docs.lime-connect.com`](https://docs.lime-connect.com)). Engineered to optimize **Correctness (#1)**, **Cost (#2)**, and **Latency (#3)** behind a single Deep Module boundary ([`ChatbotEngine`](src/rag/engine.py)).

---

## Live Demo

- **URL:** [`https://lime-connect.momen-mawad.com`](https://lime-connect.momen-mawad.com)
- **Access Gate:** Protected by a shared demo passphrase (provided in the submission email). Verified once via `POST /api/v1/auth/verify` (`hmac.compare_digest`) and persisted in a 30-day HMAC-signed `HttpOnly; SameSite=Lax; Secure` cookie.
- **UI Features:** Instant `EN | DE` interface switcher, real-time SSE token streaming, clickable FAQ/Docs citation pills, and a collapsible **Engineering Inspector** showing pipeline path, latency breakdown, cache status, token counts, and per-query USD cost.

---

## Zero-Friction Evaluation Quickstart (`chatbot.py`)

No Docker, Postgres, or external vector database is required to evaluate [`chatbot.py`](chatbot.py). The repository bundles a compact **37 MB** embedded SQLite FTS5 + Qdrant Local index in [`data/`](data/).

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .
export OPENROUTER_API_KEY="sk-or-v1-..."
.venv/bin/python -c 'from chatbot import answer; print(answer("What are the technical requirements for Lime Connect?"))'
```

`answer(question: str) -> str` delegates directly to `get_default_engine().ask(ChatRequest(question=question))` and stays strictly isolated from `src.api` (enforced by `import-linter`).

---

## Key Engineering Highlights

| Layer | Implementation | Key Numbers & Design Choices |
|---|---|---|
| **Corpus & Chunking** | [`src/ingest/`](src/ingest/) | **854 EN+DE pages** (`405` EN: `203` FAQ + `202` Docs; `449` DE: `231` FAQ + `218` Docs) → **1,800 hierarchical Parent-Child chunks** (`1,007` EN, `793` DE). Preserves Markdown tables intact, prepends `H1 > H2 > H3` breadcrumbs, strips nav chrome, and embeds via `baai/bge-m3` for **$0.0083** total corpus cost. |
| **Hybrid Retrieval** | [`src/retrieval/store.py`](src/retrieval/store.py) | Embedded **SQLite FTS5 (`unicode61`)** + **Qdrant Local** fused via **Reciprocal Rank Fusion (`k=60`)**, bidirectional **`Userlike` ↔ `Lime Connect`** alias expansion ([`src/utils/language.py`](src/utils/language.py)), parent-section deduplication, and cross-lingual supplement slots. |
| **Adaptive State Machine** | [`src/rag/engine.py`](src/rag/engine.py) | Pure Python typed state machine on the native **`openai` SDK** pointed at OpenRouter (zero LangChain/LangGraph): deterministic pre-route (greetings + prompt-injection refusals at **$0**) → SQLite exact + semantic cache (`cosine > 0.96`, keyed by model, pipeline version, and index release) → one small LLM call rewriting the question into English and German search queries → merged bilingual retrieval → one answer call (`FAST_PATH` / `FALLBACK_REWRITE` by retrieval confidence) or grounded `ABSTAIN`. |
| **Caching & Telemetry** | [`src/rag/cache.py`](src/rag/cache.py), [`src/rag/telemetry.py`](src/rag/telemetry.py) | SQLite WAL query cache (`cache.db`, 7-day TTL) + per-request telemetry (`telemetry.db`), Prometheus `/metrics`, and optional OpenTelemetry OTLP spans (`query_rewrite`, `retrieve`, `llm_generate`). |
| **Backend API** | [`src/api/`](src/api/) | FastAPI `/api/v1` sub-app on port **`:3301`** with Pydantic v2 DTOs, real SSE streaming (`POST /api/v1/chat/stream`), `Idempotency-Key` support, `X-Request-ID` correlation middleware, and per-IP token-bucket rate limiting (`X-Real-IP`). |
| **Frontend & Edge** | [`web/`](web/), [`Caddyfile`](Caddyfile) | **Next.js 16.5.1** (standalone) + **Tailwind CSS 4.3.5** + **Motion 15.0.2** on port **`:3300`**, fronted by **Caddy** (`:3380` local HTTP / `:443` prod TLS) with OWASP security headers and SSE buffer flushing (`flush_interval -1`). |

---

## 50-Case Golden Dataset & Multi-Model Pareto Ablation

Evaluated on [`evals/dataset_v1.json`](evals/dataset_v1.json) (`50` curated EN/DE cases across `examples.md`, deep FAQ/Docs, legacy `Userlike` aliases, cross-lingual traps, multi-part workarounds, grounded abstentions, and deterministic pre-routes) with `bypass_cache=True` and warm-up calls excluded. Full report: [`evals/results/PARETO_REPORT.md`](evals/results/PARETO_REPORT.md).

- **Deterministic Pre-Route Accuracy ($0 LLM):** `100.0%` (3 greetings + 2 prompt injections)
- **Total Evaluation OpenRouter Spend:** `$1.9688`

### 4-Model + Reranker Pareto Ablation Matrix

| Model / Config | Reranker | Judge | Recall@5 | Route Acc | Correctness (/5) | Completeness (/5) | Groundedness (/5) | Lang Match | TTFT p50 | Total p50 | Total p95 | Cost / 1k Queries |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`openai/gpt-6-luna` (Default)** | **OFF** | `google/gemini-4-hydrogen` | **100.0%** | **96.0%** | **4.64** | **4.60** | **4.74** | **100.0%** | **896ms** | **2417ms** | **4916ms** | **$0.55** |
| `anthropic/claude-haiku-5.5` | OFF | `openai/gpt-6.2-sol` | 100.0% | 94.0% | 4.40 | 4.60 | 3.74 | 100.0% | 1157ms | 2978ms | 7387ms | $0.97 |
| `qwen/qwen4-35b-a3b` | OFF | `openai/gpt-6.2-sol` | 100.0% | 92.0% | 4.34 | 4.66 | 3.72 | 100.0% | 1023ms | 2806ms | 5951ms | $0.34 |
| `google/gemini-3.8-flash` | OFF | `openai/gpt-6.2-sol` | 100.0% | 92.0% | 4.38 | 4.60 | 4.12 | 100.0% | 2004ms | 4787ms | 12039ms | $4.60 |
| `openai/gpt-6-luna` | ON | `google/gemini-4-hydrogen` | 75.0% | 90.0% | 4.48 | 4.44 | 4.86 | 100.0% | 1023ms | 7452ms | 16407ms | $0.58 |

**Key Ablation Findings:**
1. **Selected Production Default (`openai/gpt-6-luna`, `RERANKER_ENABLED=false`):** Achieves the highest Correctness (`4.64/5`), highest Groundedness (`4.74/5`), highest Routing Accuracy (`96.0%`), `100.0%` Recall@5, `100.0%` Language Match, fastest TTFT (`896ms` p50) and Total Latency (`2417ms` p50), at **$0.55 / 1,000 queries** (well below the `$1.00 / 1,000` budget target).
2. **Data-Proven Reranker Decision (OFF):** Enabling the FlashRank ONNX `ms-marco-MultiBERT-L-12` reranker degraded Recall@5 from **`100.0%` → `75.0%`**, lowered Correctness (`4.64` → `4.48`) and Routing Accuracy (`96.0%` → `90.0%`), and added **`+5.0s`** of CPU latency (`2417ms` → `7452ms` p50). It remains opt-in via `RERANKER_ENABLED=true` and disabled by default.

---

## Verified Quality & Audit Scorecard

| Gate / Audit | Scope | Result |
|---|---|---|
| **[`./scripts/check.sh`](scripts/check.sh)** | 8/8 deterministic quality gates (`anti-tampering`, `ruff check`, `ruff format --check`, `mypy --strict`, `vulture`, `deptry`, `import-linter`, `pytest`) | **8/8 passed — 46/46 unit + integration tests** |
| **Playwright E2E** ([`web/e2e/chat.spec.ts`](web/e2e/chat.spec.ts)) | Landing render, EN streaming + citations + Inspector, DE query + citations, passphrase unlock gate, 502 error retry UI, EN/DE chrome toggle | **6/6 passed** |
| **Headless Lighthouse (Mobile)** | Production standalone Next.js build (`16.5.1`) | **100 / 100 / 96 / 100** (Perf / A11y / Best Practices / SEO) — LCP `775ms`, TBT `78ms`, CLS `0` |
| **Headless Lighthouse (Desktop)** | Production standalone Next.js build (`16.5.1`) | **100 / 100 / 96 / 100** (Perf / A11y / Best Practices / SEO) — LCP `213ms`, TBT `0ms`, CLS `0` |
| **`@axe-core/playwright` WCAG 2.2 AA** | Mobile & Desktop accessibility scans | **0 violations** |

---

## Running Locally

### 1. Full Stack via Docker Compose (Caddy `:3380` → Next.js `:3300` & FastAPI `:3301`)

```bash
cp .env.example .env
# Set OPENROUTER_API_KEY in .env (leave DEMO_ACCESS_PASSWORD empty for friction-free local dev)
docker compose up --build
```

Open `http://localhost:3380` (Caddy reverse proxy) or `http://localhost:3300` (Next.js directly).

### 2. Backend & Frontend Dev Servers (Without Docker)

```bash
# Terminal 1 — FastAPI backend (:3301)
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/uvicorn src.api.main:app --host 0.0.0.0 --port 3301

# Terminal 2 — Next.js frontend (:3300)
cd web
npm ci
npm run dev
```

### 3. Quality Gates, Re-Ingestion & Evaluations

```bash
# Run all 8 Python quality gates + 46 offline unit/integration tests
./scripts/check.sh

# Run frontend typecheck, lint, and Playwright E2E tests
cd web && npx tsc --noEmit && npm run lint && npx playwright test

# Rebuild the embedded EN+DE hybrid index atomically (data_next -> releases/<ts> -> data/current)
.venv/bin/python -m src.ingest

# Run the 50-case 4-model Pareto evaluation + reranker ablation (requires OPENROUTER_API_KEY)
.venv/bin/python -m evals.run_eval
```

---

## Repository Map

- [`chatbot.py`](chatbot.py) — Zero-friction evaluation entrypoint (`answer(question: str) -> str`).
- [`src/`](src/) — Modular Python core (`schemas/`, `utils/`, `ingest/`, `retrieval/`, `rag/`, `api/`).
- [`web/`](web/) — Next.js 16 + Tailwind CSS 4 + Motion 15 frontend and Playwright E2E suite.
- [`data/`](data/) — Committed 37 MB embedded SQLite FTS5 + Qdrant Local index (`data/current` symlink).
- [`evals/`](evals/) — 50-case Golden Dataset (`dataset_v1.json`), XML-isolated LLM judge, and Pareto runner.
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — System diagram, Pogrebinsky NFRs, ADRs, security model, and 10M+ scale roadmap.
- [`STATUS.md`](STATUS.md) — Ticket-by-ticket implementation & deployment tracker.

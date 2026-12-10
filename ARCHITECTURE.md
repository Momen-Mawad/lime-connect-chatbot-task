# System Architecture — Lime Connect Product Chatbot

This document captures the runtime topology, quality-attribute trade-offs, Architecture Decision Records (ADRs), public-repo security controls, and production scaling roadmap for the Lime Connect Product Chatbot.

---

## 1. System Topology

```mermaid
flowchart TD
    Visitor["Visitor Browser (EN / DE)"] -->|"HTTPS :443 (Prod) / HTTP :3380 (Local)"| Caddy["Caddy Edge Proxy (TLS + OWASP Headers + X-Real-IP)"]
    Caddy -->|"/* (gzip)"| NextJS["Next.js 16 Standalone UI (:3300)"]
    Caddy -->|"/api/* (flush_interval -1 SSE)"| FastAPI["FastAPI Service (:3301)"]
    NextJS -->|"Server / Browser API calls"| FastAPI

    FastAPI -->|"Auth Gate + Rate Limit + Idempotency"| Engine["ChatbotEngine Deep Module (src/rag/engine.py)"]
    Eval["chatbot.py::answer(q)"] -->|"Direct in-process call"| Engine

    Engine -->|"Exact-match Cache & Telemetry"| StateDB["STATE_DIR SQLite WAL (cache.db + telemetry.db)"]
    Engine -->|"BM25 (unicode61) + Vector + RRF (k=60)"| HybridStore["HybridIndexStore (data/current -> SQLite FTS5 + Qdrant Local)"]
    Engine -->|"Embeddings (baai/bge-m3) + Synthesis (openai/gpt-6-luna)"| OpenRouter["OpenRouter API (openai SDK + tenacity backoff)"]
```

### Deep Module & Boundary Enforcement

- **`ChatbotEngine.ask(request: ChatRequest) -> ChatResponse`** (and `ask_stream(...)`) in [`src/rag/engine.py`](src/rag/engine.py) hides pre-routing, SQLite exact-match caching, bilingual normalization, hybrid FTS5 + Qdrant retrieval, RRF fusion, English + German query rewriting, splitting multi-question messages into up to 5 separately answered parts, page-introduction expansion, OpenRouter retries, and telemetry logging behind a strict Pydantic v2 boundary ([`src/schemas/models.py`](src/schemas/models.py)).
- **`import-linter` contracts** in [`pyproject.toml`](pyproject.toml) mechanically enforce separation of concerns:
  1. `src.rag`, `src.retrieval`, `src.ingest`, and `src.schemas` **cannot** import `src.api`.
  2. `src.schemas` **cannot** import any higher application layer.
  3. [`chatbot.py`](chatbot.py) imports only from the public `src.rag` facade (`ChatRequest`, `get_default_engine`).

---

## 2. Pogrebinsky Quality Attributes & Trade-Offs

| Quality Attribute | Design Choice & Measured Behavior |
|---|---|
| **Latency (`Response Time = Processing + Waiting`)** | • **Pre-LLM Deterministic Route:** Greetings & prompt-injection refusals execute in sub-millisecond local CPU at `$0` LLM cost.<br>• **Exact-Match Cache:** A normalized exact repeat (`cache.db`) skips all model calls. Similar-question matching exists but is off by default (`SEMANTIC_CACHE_ENABLED=false`) because it can return the answer to a different question.<br>• **Model calls:** A single question uses one query-rewrite call and one answer call (`openai/gpt-6-luna`), plus embeddings. Measured on 2026-12-10 over 31 questions: median `4.8s`, 90th percentile `5.8s`, median `$0.0011` per question ([results](evals/results/checklist_polish_final.json)).<br>• **Real SSE Streaming:** `POST /api/v1/chat/stream` streams `token`, `citations`, and `done` frames through Caddy with `flush_interval -1` and `X-Accel-Buffering: no`. |
| **CAP Stance (`AP` Read-Only Knowledge Snapshots)** | • The 849-page (`1,859`-chunk) knowledge base is baked as an immutable, self-contained **37 MB** snapshot (`fts.sqlite` + `qdrant/`) inside the container image.<br>• Zero shared database contention across replicas: horizontal instances scale independently and remain available even during upstream network partitions. |
| **Fault Tolerance & Resilience** | • [`OpenRouterClient`](src/rag/llm_client.py) uses `tenacity` exponential backoff + jitter on `APIConnectionError`, `APITimeoutError`, and `429`/`5xx` `APIStatusError`, with strict per-call timeouts (`25.0s` LLM, `5.0s` embedding).<br>• Unrecoverable upstream failures degrade cleanly to a localized EN/DE fallback message (and HTTP `502` / SSE `error` event at the API boundary) without leaking stack traces.<br>• `POST /api/v1/chat` supports `Idempotency-Key` (600s TTL, payload hash verified with `hmac.compare_digest`, `409 Conflict` on payload mismatch). |
| **Memory Discipline & Zero-Downtime Index Swaps** | • **Strictly Zero PyTorch:** Verified in both CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) and [`Dockerfile.backend`](Dockerfile.backend) (`! python -c "import torch"`).<br>• **Production Container Caps** ([`docker-compose.prod.yml`](docker-compose.prod.yml)): `900m` backend, `384m` frontend, `128m` Caddy — tailored to a 2 GB AWS Lightsail host backed by a **2 GB Linux swap file** (`vm.swappiness=10` in [`scripts/lightsail_setup.sh`](scripts/lightsail_setup.sh)).<br>• **Atomic Index Swaps** ([`src/ingest/indexer.py`](src/ingest/indexer.py)): `python -m src.ingest` builds into `data_next`, runs EN+DE smoke queries against the candidate store, moves it to `releases/<timestamp>`, and atomically replaces `data/current` via `os.replace` while retaining recent releases. |

---

## 3. Key Architectural Decisions (ADRs)

### ADR-1: Typed Adaptive State Machine on the Native OpenRouter SDK (vs. LangGraph / LangChain)
- **Decision:** Implement the RAG control flow directly in typed Python (`ChatbotEngine`) over the official `openai` SDK pointed at `https://openrouter.ai/api/v1`.
- **Rationale:** Avoids framework cold-start latency, hidden prompt wrappers, abstraction drift, and bloated dependency trees. Gives explicit control over pre-route and cache → query rewrite → hybrid retrieval → answer (`FAST_PATH` / `FALLBACK_REWRITE`) or `ABSTAIN`, exact SSE frame parsing, `mypy --strict` verification, and deterministic unit testing with mocked clients.

### ADR-2: Embedded SQLite FTS5 + Qdrant Local (vs. External Postgres / pgvector)
- **Decision:** Bundle SQLite FTS5 (`unicode61`) + Qdrant Local disk storage directly inside [`data/`](data/) (`37 MB` total).
- **Rationale:** Guarantees zero-friction evaluation via `python -c 'from chatbot import answer; ...'` with only `OPENROUTER_API_KEY` set, eliminates external DB daemon memory overhead on a compact Lightsail instance, preserves exact German compound-word/UI-token matching (`unicode61` + `Userlike` ↔ `Lime Connect` expansion), and measured `100.0%` Recall@5 on the 50-case dataset (2026-12-10, an earlier pipeline version).

### ADR-3: ONNX Cross-Encoder Reranker OFF by Default (Data-Backed Ablation)
- **Decision:** Keep `RERANKER_ENABLED=false` in production defaults ([`src/config.py`](src/config.py), [`.env.example`](.env.example)), leaving FlashRank `ms-marco-MultiBERT-L-12` available as an opt-in flag.
- **Rationale (historical, measured 2026-12-10 on an earlier pipeline version):** On the 50-case evaluation in [`evals/results/PARETO_REPORT.md`](evals/results/PARETO_REPORT.md), enabling the CPU cross-encoder reranker **reduced** Recall@5 from **`100.0%` → `75.0%`**, lowered Correctness (`4.64` → `4.48/5`) and Routing Accuracy (`96.0%` → `90.0%`), and added **`+5.0s`** to p50 latency (`2417ms` → `7452ms`). Hybrid RRF + parent-section deduplication + cross-lingual slot reservation already outperformed the cross-encoder on both quality and latency.

---

## 4. Public-Repo Security & CI/CD Architecture

- **Branch Protection & Split Workflows:**
  - [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on all PRs and pushes with **`contents: read` and zero secrets**: verifies zero PyTorch, executes all 8 gates in [`scripts/check.sh`](scripts/check.sh), runs `tsc --noEmit` + `npm run lint` + `next build`, and verifies both Docker image builds.
  - [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) runs **only** after `CI` succeeds on `main` (never from fork PRs), scoped to the `production` GitHub Environment secrets (`LIGHTSAIL_HOST`, `LIGHTSAIL_USER`, `LIGHTSAIL_SSH_KEY`), SSH-deploys via `docker-compose.prod.yml`, and polls `GET /api/v1/health` until `200 OK`.
- **Constant-Time Demo Auth Gate ([`src/api/auth.py`](src/api/auth.py)):**
  - When `DEMO_ACCESS_PASSWORD` is configured, `POST /api/v1/auth/verify` compares passphrases via `hmac.compare_digest` and issues a 30-day HMAC-SHA256-signed `HttpOnly; SameSite=Lax; Secure` cookie (auto-enabled on HTTPS / `X-Forwarded-Proto: https`). Unauthenticated calls to `/api/v1/chat`, `/api/v1/chat/stream`, and `/metrics` return `401 Unauthorized`.
- **Writable State Isolation (`STATE_DIR`) & Proxy-Aware Rate Limiting:**
  - [`Dockerfile.backend`](Dockerfile.backend) sets `DATA_DIR=/app/data` (read-only knowledge snapshot) and `STATE_DIR=/app/state` (mounted Docker volume `backend_state`), isolating SQLite WAL writes (`cache.db`, `telemetry.db`) from the bundled corpus index.
  - [`Caddyfile`](Caddyfile) injects `X-Real-IP {remote_host}` and OWASP response headers (`nosniff`, `DENY`, `strict-origin-when-cross-origin`, `Permissions-Policy`, `HSTS`). [`src/api/rate_limit.py`](src/api/rate_limit.py) enforces per-IP token-bucket limits (`30 req/min` on chat, `10 req/min` on `/auth/verify`) using `X-Real-IP`.

---

## 5. Scaling to Production (10M+ Monthly Visitor Chats)

At ~10M chats/month (~4 req/sec average, ~25–40 req/sec peak), the stateless `ChatbotEngine` design scales cleanly with targeted infrastructure upgrades:

1. **Horizontal Stateless Replicas + Object-Store Snapshots:** Keep the AP read-only knowledge snapshot model—publish versioned `fts.sqlite` + Qdrant snapshots from CI/CD ingestion jobs to S3/R2, and pull on container boot or sidecar sync behind an AWS ALB / Cloudflare Load Balancer.
2. **Distributed Cache & Rate Limiting (Redis / Valkey):** Replace per-process SQLite `cache.db`, `IdempotencyCache`, and in-memory `RateLimiter` with Redis/Valkey so cache hits and rate limits share state across all API replicas.
3. **Async Telemetry & Observability Pipeline:** Route `telemetry.db` events and OpenTelemetry spans (`OTEL_EXPORTER_OTLP_ENDPOINT`) to ClickHouse/Grafana Tempo instead of local SQLite, keeping request hot paths non-blocking.
4. **Dedicated Embedding & Vector Tier (When Corpus > 100k Chunks):** Move Qdrant Local to a managed Qdrant cluster with quantized HNSW indexes and batch/stream ingestion via a worker queue (`SQS`/`Temporal`) triggered by Notaku webhook or nightly sitemap diffing.

# Lime Connect Chatbot — 50-Case Pareto Evaluation Report

- **Generated:** 2026-12-10T14:56:51.762707+00:00
- **Dataset:** `evals/dataset_v1.json` (`v1.0`, 50 cases)
- **Deterministic Pre-Route Accuracy ($0 LLM):** `100.0%` (3 greetings + 2 prompt injections)
- **Total OpenRouter Spend:** `$1.9688`

## 1. 4-Model + Reranker Pareto Ablation Matrix

| Model / Config | Reranker | Judge | Recall@5 | Route Acc | Correctness (/5) | Completeness (/5) | Groundedness (/5) | Lang Match | TTFT p50 | Total p50 | Total p95 | Cost / 1k Queries |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `anthropic/claude-haiku-5.5` | OFF | `openai/gpt-6.2-sol` | 100.0% | 94.0% | 4.40 | 4.60 | 3.74 | 100.0% | 1157ms | 2978ms | 7387ms | $0.97 |
| `openai/gpt-6-luna` | OFF | `google/gemini-4-hydrogen` | 100.0% | 96.0% | 4.64 | 4.60 | 4.74 | 100.0% | 896ms | 2417ms | 4916ms | $0.55 |
| `google/gemini-3.8-flash` | OFF | `openai/gpt-6.2-sol` | 100.0% | 92.0% | 4.38 | 4.60 | 4.12 | 100.0% | 2004ms | 4787ms | 12039ms | $4.60 |
| `qwen/qwen4-35b-a3b` | OFF | `openai/gpt-6.2-sol` | 100.0% | 92.0% | 4.34 | 4.66 | 3.72 | 100.0% | 1023ms | 2806ms | 5951ms | $0.34 |
| `openai/gpt-6-luna` | ON | `google/gemini-4-hydrogen` | 75.0% | 90.0% | 4.48 | 4.44 | 4.86 | 100.0% | 1023ms | 7452ms | 16407ms | $0.58 |

## 2. Category Breakdown (Mean Correctness / 5.0)

| Model / Config | examples_official (10) | deep_docs_faq (10) | legacy_userlike (8) | cross_lingual (6) | multipart_workaround (6) | abstention (5) | pre_route (5) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `anthropic/claude-haiku-5.5 (reranker=OFF)` | 4.20 | 4.90 | 4.38 | 3.83 | 4.00 | 4.40 | 5.00 |
| `openai/gpt-6-luna (reranker=OFF)` | 4.20 | 4.80 | 5.00 | 4.17 | 4.50 | 5.00 | 5.00 |
| `google/gemini-3.8-flash (reranker=OFF)` | 4.10 | 4.90 | 4.88 | 4.00 | 4.00 | 3.40 | 5.00 |
| `qwen/qwen4-35b-a3b (reranker=OFF)` | 4.10 | 4.70 | 4.50 | 3.83 | 4.17 | 4.00 | 5.00 |
| `openai/gpt-6-luna (reranker=ON)` | 4.00 | 4.80 | 4.75 | 3.50 | 4.50 | 5.00 | 5.00 |

## 3. Unbiased Frontier Judge Calibration (10-Question Double-Run)

- **Judge Model:** `openai/gpt-6.2-sol` (`temperature=0`, XML-isolated, CoT before scores)
- **Sample Size:** 10 official `examples.md` queries
- **Correctness Mean (Run 1 vs Run 2):** 4.200 vs 4.400 (`|Δ| = 0.2000`)
- **Completeness Mean (Run 1 vs Run 2):** 4.300 vs 4.500 (`|Δ| = 0.2000`)
- **Groundedness Mean (Run 1 vs Run 2):** 4.100 vs 3.800 (`|Δ| = 0.3000`)
- **Max Inter-Run Mean Variance:** `0.3000` — **WARN (> 0.10)**

## 4. Data-Proven Pareto Winner

- **Selected Production Default:** `openai/gpt-6-luna` with `reranker_enabled=false`
- **Metrics:** Correctness `4.64/5` (`examples.md`: `84.0%`), Completeness `4.60/5`, Groundedness `4.74/5`, Language Match `100.0%`, Routing Accuracy `96.0%`, Total Latency p50 `2417ms` (TTFT p50 `896ms`), Cost `$0.55 / 1,000 queries`.
- **Rationale:** Optimizes Correctness (#1) while staying under the `< $1.00 / 1,000 queries` price gate (#2) and `< 2.5s` latency SLO (#3). Reranker OFF preserves high Recall@5 (`100.0%`) without adding multi-second CPU cross-encoder overhead.

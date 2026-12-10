export type LanguageCode = "en" | "de";

export type SourceType = "faq" | "docs";

export type PipelinePath =
  | "cache_hit"
  | "fast_path"
  | "fallback_rewrite"
  | "guardrail_refusal"
  | "greeting"
  | "abstain";

export interface Citation {
  title: string;
  url: string;
  source: SourceType;
  section_path: string;
  score: number;
}

export interface TelemetryMetrics {
  request_id: string;
  pipeline_path: PipelinePath;
  model: string;
  retrieval_ms: number;
  rerank_ms: number;
  llm_ms: number;
  ttft_ms: number;
  total_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd: number;
  cache_hit: boolean;
  cache_similarity?: number | null;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatRequest {
  question: string;
  language_hint?: LanguageCode | null;
  include_citations?: boolean;
  bypass_cache?: boolean;
  history?: ChatTurn[];
}

export interface ChatResponse {
  answer: string;
  language: LanguageCode;
  citations: Citation[];
  telemetry: TelemetryMetrics;
  created_at: string;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  fts_chunk_count: number;
  vector_chunk_count: number;
  model: string;
  version: string;
}

export interface AuthStatusResponse {
  auth_required: boolean;
  authenticated: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  language?: LanguageCode;
  citations?: Citation[];
  telemetry?: TelemetryMetrics;
  isStreaming?: boolean;
  error?: string;
  retryQuestion?: string;
  createdAt: string;
}

export interface ExamplePrompt {
  id: string;
  label: string;
  language: LanguageCode;
  question: string;
  category: string;
}

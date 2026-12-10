import type {
  AuthStatusResponse,
  ChatRequest,
  ChatResponse,
  Citation,
  HealthResponse,
  LanguageCode,
  PipelinePath,
  TelemetryMetrics,
} from "@/lib/types";

export class ApiError extends Error {
  public readonly status: number;
  public readonly isAuthError: boolean;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.isAuthError = status === 401;
  }
}

export interface StreamCallbacks {
  onToken: (token: string) => void;
  onCitations: (citations: Citation[]) => void;
  onDone: (payload: {
    telemetry?: TelemetryMetrics;
    language?: LanguageCode;
    answer?: string;
    citations?: Citation[];
  }) => void;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function createIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

async function extractErrorMessage(
  response: Response,
  fallbackMessage: string
): Promise<string> {
  try {
    const text = await response.text();
    if (!text) {
      return fallbackMessage;
    }
    const parsed: unknown = JSON.parse(text);
    if (isRecord(parsed)) {
      if (typeof parsed.detail === "string" && parsed.detail.length > 0) {
        return parsed.detail;
      }
      if (typeof parsed.message === "string" && parsed.message.length > 0) {
        return parsed.message;
      }
      if (typeof parsed.error === "string" && parsed.error.length > 0) {
        return parsed.error;
      }
    }
    return text.slice(0, 240);
  } catch {
    // Plain-text or truncated error bodies are handled via the fallback message.
    return fallbackMessage;
  }
}

function parseJsonSafe(raw: string): unknown {
  try {
    return JSON.parse(raw);
  } catch {
    // Plain-text SSE data frames are passed through as raw strings.
    return raw;
  }
}

function isHttpUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

function isCitation(value: unknown): value is Citation {
  return (
    isRecord(value) &&
    typeof value.title === "string" &&
    typeof value.url === "string" &&
    isHttpUrl(value.url) &&
    (value.source === "faq" || value.source === "docs") &&
    typeof value.score === "number"
  );
}

function parseCitationsPayload(data: unknown): Citation[] {
  if (Array.isArray(data)) {
    return data.filter(isCitation);
  }
  if (isRecord(data) && Array.isArray(data.citations)) {
    return data.citations.filter(isCitation);
  }
  return [];
}

function isPipelinePath(value: unknown): value is PipelinePath {
  return (
    value === "cache_hit" ||
    value === "fast_path" ||
    value === "fallback_rewrite" ||
    value === "guardrail_refusal" ||
    value === "greeting" ||
    value === "abstain"
  );
}

function parseTelemetry(value: unknown): TelemetryMetrics | undefined {
  if (!isRecord(value)) {
    return undefined;
  }
  if (
    typeof value.request_id !== "string" ||
    !isPipelinePath(value.pipeline_path) ||
    typeof value.model !== "string" ||
    typeof value.total_ms !== "number"
  ) {
    return undefined;
  }
  return {
    request_id: value.request_id,
    pipeline_path: value.pipeline_path,
    model: value.model,
    retrieval_ms:
      typeof value.retrieval_ms === "number" ? value.retrieval_ms : 0,
    rerank_ms: typeof value.rerank_ms === "number" ? value.rerank_ms : 0,
    llm_ms: typeof value.llm_ms === "number" ? value.llm_ms : 0,
    ttft_ms: typeof value.ttft_ms === "number" ? value.ttft_ms : 0,
    total_ms: value.total_ms,
    prompt_tokens:
      typeof value.prompt_tokens === "number" ? value.prompt_tokens : 0,
    completion_tokens:
      typeof value.completion_tokens === "number" ? value.completion_tokens : 0,
    estimated_cost_usd:
      typeof value.estimated_cost_usd === "number"
        ? value.estimated_cost_usd
        : 0,
    cache_hit: Boolean(value.cache_hit),
    cache_similarity:
      typeof value.cache_similarity === "number" ? value.cache_similarity : null,
  };
}

function parseTokenValue(data: unknown): string {
  if (typeof data === "string") {
    return data;
  }
  if (isRecord(data)) {
    if (typeof data.token === "string") {
      return data.token;
    }
    if (typeof data.delta === "string") {
      return data.delta;
    }
    if (typeof data.text === "string") {
      return data.text;
    }
  }
  return "";
}

export async function fetchHealth(
  signal?: AbortSignal
): Promise<HealthResponse> {
  const response = await fetch("/api/v1/health", {
    method: "GET",
    cache: "no-store",
    credentials: "include",
    signal,
  });

  if (!response.ok) {
    const message = await extractErrorMessage(
      response,
      `Health check failed (${response.status})`
    );
    throw new ApiError(message, response.status);
  }

  const data: unknown = await response.json();
  if (!isRecord(data)) {
    throw new ApiError("Invalid health response payload", 502);
  }

  return {
    status: data.status === "ok" ? "ok" : "degraded",
    fts_chunk_count:
      typeof data.fts_chunk_count === "number" ? data.fts_chunk_count : 0,
    vector_chunk_count:
      typeof data.vector_chunk_count === "number" ? data.vector_chunk_count : 0,
    model: typeof data.model === "string" ? data.model : "unknown",
    version: typeof data.version === "string" ? data.version : "1.0.0",
  };
}

export async function fetchAuthStatus(
  signal?: AbortSignal
): Promise<AuthStatusResponse> {
  const response = await fetch("/api/v1/auth/status", {
    method: "GET",
    cache: "no-store",
    credentials: "include",
    signal,
  });

  if (!response.ok) {
    const message = await extractErrorMessage(
      response,
      `Auth status check failed (${response.status})`
    );
    throw new ApiError(message, response.status);
  }

  const data: unknown = await response.json();
  if (!isRecord(data)) {
    throw new ApiError("Invalid auth status payload", 502);
  }

  return {
    auth_required: Boolean(data.auth_required),
    authenticated: Boolean(data.authenticated),
  };
}

export async function verifyPassphrase(
  password: string
): Promise<AuthStatusResponse> {
  const response = await fetch("/api/v1/auth/verify", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ password }),
  });

  if (!response.ok) {
    const message = await extractErrorMessage(
      response,
      response.status === 401
        ? "Incorrect passphrase. Please try again."
        : `Verification failed (${response.status})`
    );
    throw new ApiError(message, response.status);
  }

  const data: unknown = await response.json();
  if (!isRecord(data)) {
    return { auth_required: true, authenticated: true };
  }

  return {
    auth_required:
      typeof data.auth_required === "boolean" ? data.auth_required : true,
    authenticated:
      typeof data.authenticated === "boolean" ? data.authenticated : true,
  };
}

export async function sendChatSync(
  request: ChatRequest,
  signal?: AbortSignal
): Promise<ChatResponse> {
  const response = await fetch("/api/v1/chat", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": createIdempotencyKey(),
    },
    body: JSON.stringify({
      question: request.question,
      language_hint: request.language_hint ?? null,
      include_citations: request.include_citations ?? true,
      bypass_cache: request.bypass_cache ?? false,
      history: request.history ?? [],
    }),
    signal,
  });

  if (!response.ok) {
    const message = await extractErrorMessage(
      response,
      `Request failed (${response.status})`
    );
    throw new ApiError(message, response.status);
  }

  const data: unknown = await response.json();
  if (!isRecord(data) || typeof data.answer !== "string") {
    throw new ApiError("Invalid chat response format", 502);
  }

  const telemetry = parseTelemetry(data.telemetry);
  if (!telemetry) {
    throw new ApiError("Missing telemetry in chat response", 502);
  }

  return {
    answer: data.answer,
    language: data.language === "de" ? "de" : "en",
    citations: parseCitationsPayload(data.citations),
    telemetry,
    created_at:
      typeof data.created_at === "string"
        ? data.created_at
        : new Date().toISOString(),
  };
}

export async function streamChat(
  request: ChatRequest,
  callbacks: StreamCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch("/api/v1/chat/stream", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      "Idempotency-Key": createIdempotencyKey(),
    },
    body: JSON.stringify({
      question: request.question,
      language_hint: request.language_hint ?? null,
      include_citations: request.include_citations ?? true,
      bypass_cache: request.bypass_cache ?? false,
      history: request.history ?? [],
    }),
    signal,
  });

  if (response.status === 401) {
    const message = await extractErrorMessage(
      response,
      "Passphrase authentication required."
    );
    throw new ApiError(message, 401);
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (!response.ok || !response.body || !contentType.includes("text/event-stream")) {
    if (
      response.status === 404 ||
      response.status === 405 ||
      response.status === 501 ||
      (response.ok && !contentType.includes("text/event-stream"))
    ) {
      const syncResult = await sendChatSync(request, signal);
      callbacks.onToken(syncResult.answer);
      if (syncResult.citations.length > 0) {
        callbacks.onCitations(syncResult.citations);
      }
      callbacks.onDone({
        telemetry: syncResult.telemetry,
        language: syncResult.language,
        answer: syncResult.answer,
        citations: syncResult.citations,
      });
      return;
    }

    const message = await extractErrorMessage(
      response,
      `Streaming request failed (${response.status})`
    );
    throw new ApiError(message, response.status);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  const streamState = {
    receivedTokens: false,
    receivedDone: false,
  };

  const processFrame = (rawFrame: string): void => {
    const lines = rawFrame.split("\n");
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith(":")) {
        continue;
      }
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    if (dataLines.length === 0) {
      return;
    }

    const rawData = dataLines.join("\n");
    const parsed = parseJsonSafe(rawData);

    if (eventName === "token" || eventName === "message") {
      const token = parseTokenValue(parsed);
      if (token.length > 0) {
        streamState.receivedTokens = true;
        callbacks.onToken(token);
      }
      return;
    }

    if (eventName === "citations") {
      const citations = parseCitationsPayload(parsed);
      if (citations.length > 0) {
        callbacks.onCitations(citations);
      }
      return;
    }

    if (eventName === "error") {
      const errMessage =
        typeof parsed === "string"
          ? parsed
          : isRecord(parsed) && typeof parsed.detail === "string"
            ? parsed.detail
            : isRecord(parsed) && typeof parsed.message === "string"
              ? parsed.message
              : isRecord(parsed) && typeof parsed.error === "string"
                ? parsed.error
                : "An upstream error occurred while generating the answer.";
      throw new ApiError(errMessage, 502);
    }

    if (eventName === "done") {
      streamState.receivedDone = true;
      if (isRecord(parsed)) {
        const telemetry = parseTelemetry(parsed.telemetry ?? parsed);
        const citations = parseCitationsPayload(parsed.citations);
        const language: LanguageCode | undefined =
          parsed.language === "de"
            ? "de"
            : parsed.language === "en"
              ? "en"
              : undefined;
        const answer =
          typeof parsed.answer === "string" ? parsed.answer : undefined;
        callbacks.onDone({
          telemetry,
          language,
          answer,
          citations: citations.length > 0 ? citations : undefined,
        });
      } else {
        callbacks.onDone({});
      }
    }
  };

  let streamEnded = false;
  while (!streamEnded) {
    const { done, value } = await reader.read();
    if (done) {
      streamEnded = true;
      continue;
    }

    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let separatorIndex = buffer.indexOf("\n\n");
    while (separatorIndex !== -1) {
      const frame = buffer.slice(0, separatorIndex);
      buffer = buffer.slice(separatorIndex + 2);
      if (frame.trim().length > 0) {
        processFrame(frame);
      }
      separatorIndex = buffer.indexOf("\n\n");
    }
  }

  buffer += decoder.decode().replace(/\r\n/g, "\n");
  if (buffer.trim().length > 0) {
    processFrame(buffer);
  }

  if (!streamState.receivedDone && !streamState.receivedTokens) {
    const syncResult = await sendChatSync(request, signal);
    callbacks.onToken(syncResult.answer);
    if (syncResult.citations.length > 0) {
      callbacks.onCitations(syncResult.citations);
    }
    callbacks.onDone({
      telemetry: syncResult.telemetry,
      language: syncResult.language,
      answer: syncResult.answer,
      citations: syncResult.citations,
    });
  } else if (!streamState.receivedDone) {
    callbacks.onDone({});
  }
}

"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent, SyntheticEvent } from "react";
import dynamic from "next/dynamic";
import { AnimatePresence, LazyMotion, MotionConfig } from "motion/react";
import * as m from "motion/react-m";
import {
  Activity,
  ExternalLink,
  MessageSquarePlus,
  SendHorizontal,
  Square,
} from "lucide-react";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import {
  ApiError,
  fetchAuthStatus,
  fetchHealth,
  streamChat,
} from "@/lib/api";
import { EXAMPLE_PROMPTS_BY_LOCALE } from "@/lib/examples";
import { useUiLocale } from "@/lib/i18n";
import type {
  ChatMessage,
  ChatTurn,
  Citation,
  HealthResponse,
  TelemetryMetrics,
} from "@/lib/types";

const loadMotionFeatures = () =>
  import("@/lib/motionFeatures").then((mod) => mod.default);

const EngineeringInspector = dynamic(
  () =>
    import("@/components/EngineeringInspector").then(
      (mod) => mod.EngineeringInspector
    ),
  { ssr: false }
);

const MessageList = dynamic(
  () => import("@/components/MessageList").then((mod) => mod.MessageList),
  { ssr: false }
);

const UnlockGate = dynamic(
  () => import("@/components/UnlockGate").then((mod) => mod.UnlockGate),
  { ssr: false }
);

type HealthState =
  | { status: "loading" }
  | { status: "ready"; data: HealthResponse }
  | { status: "offline" };

function createMessageId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function ChatWorkspace() {
  const { locale, setLocale, t } = useUiLocale();

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [inputValue, setInputValue] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [hasOpenedInspector, setHasOpenedInspector] = useState(false);
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(
    null
  );
  const [healthState, setHealthState] = useState<HealthState>({
    status: "loading",
  });
  const [authLocked, setAuthLocked] = useState(false);

  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const messagesRef = useRef<ChatMessage[]>(messages);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const applyBootstrapResults = useCallback(
    (
      healthResult: PromiseSettledResult<HealthResponse>,
      authResult: PromiseSettledResult<{
        auth_required: boolean;
        authenticated: boolean;
      }>,
      signal?: AbortSignal
    ) => {
      if (signal?.aborted) {
        return;
      }

      if (healthResult.status === "fulfilled") {
        setHealthState({ status: "ready", data: healthResult.value });
      } else {
        setHealthState({ status: "offline" });
      }

      if (authResult.status === "fulfilled") {
        setAuthLocked(
          authResult.value.auth_required && !authResult.value.authenticated
        );
      }
    },
    []
  );

  const refreshBootstrapState = useCallback(
    (signal?: AbortSignal) => {
      void Promise.allSettled([
        fetchHealth(signal),
        fetchAuthStatus(signal),
      ]).then(([healthResult, authResult]) =>
        applyBootstrapResults(healthResult, authResult, signal)
      );
    },
    [applyBootstrapResults]
  );

  useEffect(() => {
    const controller = new AbortController();
    void Promise.allSettled([
      fetchHealth(controller.signal),
      fetchAuthStatus(controller.signal),
    ]).then(([healthResult, authResult]) =>
      applyBootstrapResults(healthResult, authResult, controller.signal)
    );
    return () => controller.abort();
  }, [applyBootstrapResults]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const activeTurn = useMemo(() => {
    const assistantTurns = messages.filter(
      (msg) => msg.role === "assistant" && msg.telemetry !== undefined
    );
    if (assistantTurns.length === 0) {
      return null;
    }
    if (selectedMessageId) {
      const matched = assistantTurns.find(
        (msg) => msg.id === selectedMessageId
      );
      if (matched) {
        return matched;
      }
    }
    return assistantTurns[assistantTurns.length - 1] ?? null;
  }, [messages, selectedMessageId]);

  const activeTurnNumber = useMemo(() => {
    if (!activeTurn) {
      return undefined;
    }
    const assistantTurns = messages.filter((msg) => msg.role === "assistant");
    const idx = assistantTurns.findIndex((msg) => msg.id === activeTurn.id);
    return idx >= 0 ? t.inspector.turnLabel(idx + 1) : undefined;
  }, [activeTurn, messages, t.inspector]);

  const submitQuestion = useCallback(
    async (rawQuestion: string) => {
      const trimmed = rawQuestion.trim();
      if (trimmed.length < 2 || isStreaming) {
        return;
      }

      const history: ChatTurn[] = messagesRef.current
        .filter(
          (msg) =>
            !msg.isStreaming &&
            !msg.error &&
            msg.content.trim().length > 0
        )
        .slice(-6)
        .map((msg) => ({
          role: msg.role,
          content: msg.content.trim().slice(0, 4000),
        }));

      const userMessageId = createMessageId();
      const assistantMessageId = createMessageId();
      const nowIso = new Date().toISOString();

      const userMessage: ChatMessage = {
        id: userMessageId,
        role: "user",
        content: trimmed,
        createdAt: nowIso,
      };

      const placeholderAssistant: ChatMessage = {
        id: assistantMessageId,
        role: "assistant",
        content: "",
        citations: [],
        isStreaming: true,
        createdAt: nowIso,
      };

      setMessages((prev) => [...prev, userMessage, placeholderAssistant]);
      setInputValue("");
      setIsStreaming(true);

      const controller = new AbortController();
      abortControllerRef.current = controller;

      try {
        await streamChat(
          {
            question: trimmed,
            language_hint: null,
            include_citations: true,
            history,
          },
          {
            onToken: (token) => {
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMessageId
                    ? { ...msg, content: msg.content + token }
                    : msg
                )
              );
            },
            onCitations: (citations: Citation[]) => {
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMessageId ? { ...msg, citations } : msg
                )
              );
            },
            onDone: (payload) => {
              setMessages((prev) =>
                prev.map((msg) => {
                  if (msg.id !== assistantMessageId) {
                    return msg;
                  }
                  const nextContent =
                    msg.content.length > 0
                      ? msg.content
                      : (payload.answer ?? msg.content);
                  const nextCitations =
                    payload.citations && payload.citations.length > 0
                      ? payload.citations
                      : msg.citations;
                  return {
                    ...msg,
                    content: nextContent,
                    citations: nextCitations,
                    language: payload.language ?? msg.language,
                    telemetry: payload.telemetry ?? msg.telemetry,
                    isStreaming: false,
                  };
                })
              );
              if (payload.telemetry) {
                setSelectedMessageId(assistantMessageId);
              }
            },
          },
          controller.signal
        );
      } catch (error) {
        if (controller.signal.aborted) {
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMessageId
                ? {
                    ...msg,
                    isStreaming: false,
                    content:
                      msg.content.length > 0
                        ? msg.content
                        : t.composer.generationStopped,
                  }
                : msg
            )
          );
          return;
        }

        if (error instanceof ApiError && error.isAuthError) {
          setAuthLocked(true);
        }

        const errMessage =
          error instanceof Error
            ? error.message
            : t.composer.unexpectedError;

        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantMessageId
              ? {
                  ...msg,
                  isStreaming: false,
                  error: errMessage,
                  retryQuestion: trimmed,
                }
              : msg
          )
        );
      } finally {
        abortControllerRef.current = null;
        setIsStreaming(false);
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantMessageId && msg.isStreaming
              ? { ...msg, isStreaming: false }
              : msg
          )
        );
      }
    },
    [isStreaming, t.composer.generationStopped, t.composer.unexpectedError]
  );

  const handleFormSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submitQuestion(inputValue);
  };

  const handleTextareaKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitQuestion(inputValue);
    }
  };

  const handleStopStreaming = () => {
    abortControllerRef.current?.abort();
  };

  const handleResetChat = () => {
    abortControllerRef.current?.abort();
    setMessages([]);
    setSelectedMessageId(null);
    composerRef.current?.focus();
  };

  const totalIndexedChunks =
    healthState.status === "ready"
      ? Math.max(
          healthState.data.fts_chunk_count,
          healthState.data.vector_chunk_count
        )
      : 0;

  const numberLocale = locale === "de" ? "de-DE" : "en-US";
  const inspectorTelemetry: TelemetryMetrics | null =
    activeTurn?.telemetry ?? null;
  const inspectorCitations: Citation[] = activeTurn?.citations ?? [];

  return (
    <MotionConfig reducedMotion="user">
      <LazyMotion features={loadMotionFeatures} strict>
      <div className="flex min-h-screen flex-col bg-[#F8FAFC] text-[#0F172A]">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-[#047857] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-white focus:shadow-lg"
        >
          {t.skipToMain}
        </a>

        <AnimatePresence>
          {authLocked ? (
            <UnlockGate
              key="unlock-gate"
              locale={locale}
              onLocaleChange={setLocale}
              onUnlocked={() => {
                setAuthLocked(false);
                refreshBootstrapState();
              }}
            />
          ) : null}
        </AnimatePresence>

      <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-center gap-3 px-4 py-3 sm:justify-between sm:px-6">
          <div className="flex items-center gap-3">
            <div
              className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#00A859] text-white shadow-xs"
              aria-hidden="true"
            >
              <svg
                viewBox="0 0 24 24"
                className="h-5 w-5"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                <path d="M8 10h8" />
                <path d="M8 14h5" />
              </svg>
            </div>
            <span className="text-sm font-bold tracking-tight text-slate-900 sm:text-base">
              {t.header.brandName}
            </span>
          </div>

          <div className="flex w-full flex-wrap items-center justify-center gap-2 sm:w-auto sm:justify-end">
            <div
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-700"
              aria-label={t.header.healthAriaLabel}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  healthState.status === "ready" &&
                  healthState.data.status === "ok"
                    ? "bg-[#00A859]"
                    : healthState.status === "loading"
                      ? "animate-pulse bg-amber-500"
                      : "bg-slate-400"
                }`}
                aria-hidden="true"
              />
              {healthState.status === "ready" ? (
                <span>
                  {t.header.chunksIndexed(
                    totalIndexedChunks.toLocaleString(numberLocale)
                  )}
                </span>
              ) : healthState.status === "loading" ? (
                <span>{t.header.checkingIndex}</span>
              ) : (
                <span>{t.header.backendOffline}</span>
              )}
            </div>

            <LocaleSwitcher locale={locale} onChange={setLocale} />

            {messages.length > 0 ? (
              <button
                type="button"
                onClick={handleResetChat}
                aria-label={t.header.newChat}
                className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
              >
                <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">{t.header.newChat}</span>
              </button>
            ) : null}

            <button
              type="button"
              onClick={() => {
                setHasOpenedInspector(true);
                setInspectorOpen((prev) => !prev);
              }}
              aria-expanded={inspectorOpen}
              aria-controls="engineering-inspector"
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857] ${
                inspectorOpen
                  ? "border-[#047857] bg-[#047857] text-white hover:bg-[#065F46]"
                  : "border-slate-200 bg-white text-slate-800 hover:border-[#047857]/40 hover:bg-emerald-50 hover:text-[#065F46]"
              }`}
            >
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t.header.inspector}</span>
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-7xl flex-1 overflow-x-clip">
        <main
          id="main-content"
          className="flex min-w-0 flex-1 flex-col justify-between px-3 py-5 sm:px-6 sm:py-6"
        >
          <div className="mx-auto w-full min-w-0 max-w-3xl flex-1">
            <h1
              id="assistant-hero-heading"
              className={
                messages.length === 0
                  ? "pt-4 text-2xl font-bold tracking-tight text-slate-900 sm:pt-8 sm:text-3xl"
                  : "sr-only"
              }
            >
              {t.emptyState.headline}
            </h1>

            {messages.length === 0 ? (
              <m.section
                initial={false}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
                aria-labelledby="assistant-hero-heading"
                className="pb-4 sm:pb-8"
              >
                <p className="mt-2.5 max-w-2xl text-sm leading-relaxed text-slate-700 sm:text-base">
                  {t.emptyState.subheadline}
                </p>

                <ul
                  aria-label={t.emptyState.sourcesListAriaLabel}
                  className="mt-4 flex flex-wrap gap-2 text-xs"
                >
                  <li>
                    <a
                      href="https://faq.lime-connect.com"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-[#065F46] shadow-2xs underline-offset-2 transition-colors hover:border-[#00A859] hover:bg-emerald-50/50 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
                    >
                      <span>{t.emptyState.faqSourceDesc}</span>
                      <ExternalLink
                        className="h-3 w-3 shrink-0 opacity-70"
                        aria-hidden="true"
                      />
                    </a>
                  </li>
                  <li>
                    <a
                      href="https://docs.lime-connect.com"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-medium text-[#065F46] shadow-2xs underline-offset-2 transition-colors hover:border-[#00A859] hover:bg-emerald-50/50 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
                    >
                      <span>{t.emptyState.docsSourceDesc}</span>
                      <ExternalLink
                        className="h-3 w-3 shrink-0 opacity-70"
                        aria-hidden="true"
                      />
                    </a>
                  </li>
                </ul>

                <div className="mt-7">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                    {t.emptyState.examplesHeading}
                  </h2>
                  <AnimatePresence mode="wait" initial={false}>
                    <m.div
                      key={locale}
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -6 }}
                      transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
                      className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2"
                    >
                      {EXAMPLE_PROMPTS_BY_LOCALE[locale].map(
                        (example, index) => (
                          <m.button
                            key={example.id}
                            type="button"
                            initial={{ opacity: 0, y: 12, scale: 0.985 }}
                            animate={{ opacity: 1, y: 0, scale: 1 }}
                            transition={{
                              duration: 0.28,
                              delay: index * 0.045,
                              ease: [0.16, 1, 0.3, 1],
                            }}
                            whileHover={{
                              y: -3,
                              transition: { duration: 0.16 },
                            }}
                            whileTap={{ scale: 0.985 }}
                            onClick={() => void submitQuestion(example.question)}
                            disabled={isStreaming}
                            className="group flex flex-col items-start justify-between rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-xs transition-colors hover:border-[#00A859] hover:shadow-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
                          >
                            <div className="flex w-full items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-[#065F46]">
                                {example.label}
                              </span>
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold uppercase text-slate-700">
                                {example.language}
                              </span>
                            </div>
                            <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-slate-700 group-hover:text-slate-900">
                              {example.question}
                            </p>
                          </m.button>
                        )
                      )}
                    </m.div>
                  </AnimatePresence>
                </div>
              </m.section>
            ) : (
              <div className="pb-6">
                <MessageList
                  messages={messages}
                  locale={locale}
                  activeTelemetryId={activeTurn?.id ?? null}
                  onSelectTelemetry={(messageId) => {
                    setSelectedMessageId(messageId);
                    setHasOpenedInspector(true);
                    setInspectorOpen(true);
                  }}
                  onRetry={(question) => void submitQuestion(question)}
                />
                <div ref={messagesEndRef} />
              </div>
            )}
          </div>

          <div className="sticky bottom-0 mx-auto w-full max-w-3xl bg-gradient-to-t from-[#F8FAFC] via-[#F8FAFC] to-transparent pt-4">
            <form
              onSubmit={handleFormSubmit}
              className="rounded-2xl border border-slate-300/90 bg-white p-2 shadow-sm transition-shadow focus-within:border-[#047857] focus-within:ring-2 focus-within:ring-[#047857]/15"
            >
              <label htmlFor="chat-question-input" className="sr-only">
                {t.composer.inputLabel}
              </label>
              <div className="flex items-end gap-2">
                <textarea
                  ref={composerRef}
                  id="chat-question-input"
                  rows={2}
                  maxLength={2000}
                  value={inputValue}
                  onChange={(event) => setInputValue(event.target.value)}
                  onKeyDown={handleTextareaKeyDown}
                  placeholder={t.composer.inputPlaceholder}
                  disabled={authLocked}
                  className="max-h-40 min-h-[52px] flex-1 resize-none bg-transparent px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 focus:outline-none disabled:cursor-not-allowed"
                />

                {isStreaming ? (
                  <m.button
                    type="button"
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.96 }}
                    onClick={handleStopStreaming}
                    aria-label={t.composer.stopAriaLabel}
                    className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl bg-slate-800 px-3.5 text-xs font-semibold text-white transition-colors hover:bg-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
                  >
                    <Square className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
                    <span>{t.composer.stopButton}</span>
                  </m.button>
                ) : (
                  <m.button
                    type="submit"
                    whileHover={
                      authLocked || inputValue.trim().length < 2
                        ? undefined
                        : { scale: 1.02 }
                    }
                    whileTap={
                      authLocked || inputValue.trim().length < 2
                        ? undefined
                        : { scale: 0.96 }
                    }
                    disabled={authLocked || inputValue.trim().length < 2}
                    aria-label={t.composer.sendAriaLabel}
                    className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl bg-[#047857] px-4 text-xs font-semibold text-white transition-colors hover:bg-[#065F46] disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
                  >
                    <span>{t.composer.sendButton}</span>
                    <SendHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                  </m.button>
                )}
              </div>
            </form>
            <p className="mt-2 text-center text-xs text-slate-600">
              {t.composer.hintEnterPrefix}{" "}
              <kbd className="rounded border border-slate-300 bg-white px-1 font-mono text-[11px]">
                Enter
              </kbd>{" "}
              {t.composer.hintSendMiddle}{" "}
              <kbd className="rounded border border-slate-300 bg-white px-1 font-mono text-[11px]">
                Shift+Enter
              </kbd>{" "}
              {t.composer.hintNewlineSuffix}
            </p>
          </div>
        </main>

        {hasOpenedInspector ? (
          <EngineeringInspector
            isOpen={inspectorOpen}
            onClose={() => setInspectorOpen(false)}
            telemetry={inspectorTelemetry}
            citations={inspectorCitations}
            locale={locale}
            turnLabel={activeTurnNumber}
          />
        ) : null}
      </div>
    </div>
      </LazyMotion>
    </MotionConfig>
  );
}

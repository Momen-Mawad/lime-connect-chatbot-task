"use client";

import { useEffect, useState } from "react";
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import {
  AlertTriangle,
  Bot,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  User,
} from "lucide-react";
import { CitationPills } from "@/components/CitationPills";
import { getDictionary, type UiDictionary, type UiLocale } from "@/lib/i18n";
import type { ChatMessage, TelemetryMetrics } from "@/lib/types";

interface MessageListProps {
  messages: ChatMessage[];
  locale: UiLocale;
  activeTelemetryId: string | null;
  onSelectTelemetry: (messageId: string) => void;
  onRetry: (question: string) => void;
}

function formatDurationBadge(totalMs: number): string {
  if (totalMs >= 1000) {
    return `${(totalMs / 1000).toFixed(1)}s`;
  }
  return `${Math.round(totalMs)}ms`;
}

function formatCostBadge(costUsd: number): string {
  if (costUsd === 0) {
    return "$0.0000";
  }
  if (costUsd < 0.0001) {
    return `$${costUsd.toFixed(5)}`;
  }
  return `$${costUsd.toFixed(4)}`;
}

function formatTelemetrySummary(
  telemetry: TelemetryMetrics,
  t: UiDictionary
): string {
  const pathLabel = t.messages.pipelineShort[telemetry.pipeline_path];
  return `${formatDurationBadge(telemetry.total_ms)} · ${formatCostBadge(
    telemetry.estimated_cost_usd
  )} · ${pathLabel}`;
}

const MARKDOWN_COMPONENTS: Components = {
  h1: ({ children }) => (
    <h2 className="mt-4 mb-2 text-base font-bold text-slate-900 first:mt-0">
      {children}
    </h2>
  ),
  h2: ({ children }) => (
    <h3 className="mt-4 mb-2 text-base font-bold text-slate-900 first:mt-0">
      {children}
    </h3>
  ),
  h3: ({ children }) => (
    <h4 className="mt-3 mb-1.5 text-sm font-semibold text-slate-900 first:mt-0">
      {children}
    </h4>
  ),
  p: ({ children }) => (
    <p className="mb-3 leading-relaxed text-slate-800 last:mb-0">{children}</p>
  ),
  ul: ({ children }) => (
    <ul className="mb-3 list-disc space-y-1.5 pl-5 text-slate-800 last:mb-0">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="mb-3 list-decimal space-y-1.5 pl-5 text-slate-800 last:mb-0">
      {children}
    </ol>
  ),
  li: ({ children }) => <li className="leading-relaxed">{children}</li>,
  strong: ({ children }) => (
    <strong className="font-semibold text-slate-900">{children}</strong>
  ),
  a: ({ href, children }) => (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="font-medium text-[#047857] underline decoration-[#047857]/40 underline-offset-2 hover:text-[#065F46] hover:decoration-[#065F46] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
    >
      {children}
    </a>
  ),
  blockquote: ({ children }) => (
    <blockquote className="my-3 border-l-2 border-[#00A859] bg-emerald-50/40 py-1.5 pl-3 text-sm text-slate-700">
      {children}
    </blockquote>
  ),
  code: ({ className, children }) => {
    const isBlock = Boolean(className && className.includes("language-"));
    if (isBlock) {
      return (
        <code className="block overflow-x-auto rounded-lg bg-slate-900 p-3 font-mono text-xs leading-relaxed text-slate-100">
          {children}
        </code>
      );
    }
    return (
      <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[13px] text-slate-900 ring-1 ring-slate-200/80">
        {children}
      </code>
    );
  },
  pre: ({ children }) => <pre className="my-3 overflow-x-auto">{children}</pre>,
  table: ({ children }) => (
    <div className="my-3 overflow-x-auto rounded-lg border border-slate-200">
      <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
        {children}
      </table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="bg-slate-50 font-semibold text-slate-800">
      {children}
    </thead>
  ),
  th: ({ children }) => (
    <th className="px-3 py-2 font-semibold text-slate-900">{children}</th>
  ),
  td: ({ children }) => (
    <td className="border-t border-slate-200 px-3 py-2 text-slate-700">
      {children}
    </td>
  ),
};

function StreamingStageIndicator({
  stages,
  ariaLabel,
}: {
  stages: readonly [string, string, string];
  ariaLabel: string;
}) {
  const [stageIndex, setStageIndex] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setStageIndex((prev) => (prev < stages.length - 1 ? prev + 1 : prev));
    }, 1100);
    return () => window.clearInterval(timer);
  }, [stages.length]);

  return (
    <div className="space-y-2.5 py-1" aria-label={ariaLabel}>
      <div className="flex items-center gap-2 text-xs font-medium text-[#065F46]">
        <Sparkles className="h-3.5 w-3.5 animate-pulse text-[#00A859]" aria-hidden="true" />
        <AnimatePresence mode="wait">
          <m.span
            key={stageIndex}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.2 }}
          >
            {stages[stageIndex]}
          </m.span>
        </AnimatePresence>
      </div>
      <div className="relative h-1.5 w-full overflow-hidden rounded-full bg-emerald-100/80">
        <m.div
          className="h-full w-1/3 rounded-full bg-gradient-to-r from-[#047857] via-[#00A859] to-[#047857]"
          initial={{ x: "-100%" }}
          animate={{ x: "300%" }}
          transition={{
            duration: 1.35,
            repeat: Infinity,
            ease: "easeInOut",
          }}
        />
      </div>
    </div>
  );
}

export function MessageList({
  messages,
  locale,
  activeTelemetryId,
  onSelectTelemetry,
  onRetry,
}: MessageListProps) {
  const t = getDictionary(locale);

  return (
    <div
      className="space-y-5"
      role="log"
      aria-label={t.messages.logAriaLabel}
      aria-live="polite"
      aria-relevant="additions text"
    >
      {messages.map((message) => {
        const isUser = message.role === "user";
        const isSelectedForInspector = activeTelemetryId === message.id;

        return (
          <m.article
            key={message.id}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}
            className={`flex min-w-0 gap-2 sm:gap-3 ${isUser ? "justify-end" : "justify-start"}`}
          >
            {!isUser ? (
              <div
                className="mt-0.5 hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-[#047857] ring-1 ring-emerald-700/20 sm:flex"
                aria-hidden="true"
              >
                <Bot className="h-4 w-4" />
              </div>
            ) : null}

            <div
              className={`min-w-0 ${
                isUser
                  ? "max-w-[90%] rounded-2xl rounded-tr-sm bg-[#0F172A] px-3.5 py-2.5 text-sm text-white shadow-sm sm:max-w-[82%] sm:px-4 sm:py-3"
                  : "w-full flex-1 rounded-2xl rounded-tl-sm border border-slate-200 bg-white px-3.5 py-3 text-sm text-slate-800 shadow-xs sm:max-w-[82%] sm:px-4 sm:py-3.5"
              }`}
            >
              {isUser ? (
                <p className="whitespace-pre-wrap break-words leading-relaxed">
                  {message.content}
                </p>
              ) : (
                <div className="min-w-0">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {t.messages.assistantName}
                      </span>
                      {message.language ? (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold uppercase text-slate-700">
                          {message.language}
                        </span>
                      ) : null}
                      {message.isStreaming ? (
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#065F46]">
                          <span
                            className="relative flex h-2 w-2"
                            aria-hidden="true"
                          >
                            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#00A859] opacity-75" />
                            <span className="relative inline-flex h-2 w-2 rounded-full bg-[#00A859]" />
                          </span>
                          {t.messages.streamingStatus}
                        </span>
                      ) : null}
                    </div>

                    {message.telemetry ? (
                      <m.button
                        type="button"
                        initial={{ opacity: 0, scale: 0.92 }}
                        animate={{ opacity: 1, scale: 1 }}
                        transition={{
                          type: "spring",
                          stiffness: 420,
                          damping: 28,
                        }}
                        whileHover={{ scale: 1.03 }}
                        whileTap={{ scale: 0.97 }}
                        onClick={() => onSelectTelemetry(message.id)}
                        title={t.messages.inspectTurnTitle}
                        aria-pressed={isSelectedForInspector}
                        className={`inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857] ${
                          isSelectedForInspector
                            ? "border-[#047857]/40 bg-emerald-50 text-[#065F46]"
                            : "border-slate-200 bg-slate-50 text-slate-700 hover:border-slate-300 hover:bg-slate-100"
                        }`}
                      >
                        <SlidersHorizontal
                          className="h-3 w-3 shrink-0 text-[#047857]"
                          aria-hidden="true"
                        />
                        <span className="truncate">
                          {formatTelemetrySummary(message.telemetry, t)}
                        </span>
                      </m.button>
                    ) : null}
                  </div>

                  {message.error ? (
                    <div
                      role="alert"
                      className="rounded-xl border border-red-200 bg-red-50/90 p-3.5 text-red-900"
                    >
                      <div className="flex items-start gap-2.5">
                        <AlertTriangle
                          className="mt-0.5 h-4 w-4 shrink-0 text-red-700"
                          aria-hidden="true"
                        />
                        <div className="flex-1">
                          <p className="text-xs font-semibold">
                            {t.messages.errorHeading}
                          </p>
                          <p className="mt-1 text-xs text-red-800">
                            {message.error}
                          </p>
                          {message.retryQuestion ? (
                            <button
                              type="button"
                              onClick={() =>
                                onRetry(message.retryQuestion ?? "")
                              }
                              className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-[#047857] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#065F46] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
                            >
                              <RefreshCw
                                className="h-3.5 w-3.5"
                                aria-hidden="true"
                              />
                              {t.messages.retryButton}
                            </button>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  ) : message.content.length > 0 ? (
                    <div className="min-w-0 break-words text-sm leading-relaxed">
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={MARKDOWN_COMPONENTS}
                      >
                        {message.content}
                      </ReactMarkdown>
                    </div>
                  ) : message.isStreaming ? (
                    <StreamingStageIndicator
                      stages={t.messages.streamingStages}
                      ariaLabel={t.messages.generatingAriaLabel}
                    />
                  ) : null}

                  {message.citations && message.citations.length > 0 ? (
                    <m.div
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
                    >
                      <CitationPills citations={message.citations} locale={locale} />
                    </m.div>
                  ) : null}
                </div>
              )}
            </div>

            {isUser ? (
              <div
                className="mt-0.5 hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-slate-200 text-slate-700 sm:flex"
                aria-hidden="true"
              >
                <User className="h-4 w-4" />
              </div>
            ) : null}
          </m.article>
        );
      })}
    </div>
  );
}

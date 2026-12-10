"use client";

import { useEffect } from "react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import {
  Activity,
  Cpu,
  Database,
  DollarSign,
  ExternalLink,
  Gauge,
  Layers,
  X,
} from "lucide-react";
import { getDictionary, type UiLocale } from "@/lib/i18n";
import type { Citation, PipelinePath, TelemetryMetrics } from "@/lib/types";

interface EngineeringInspectorProps {
  isOpen: boolean;
  onClose: () => void;
  telemetry: TelemetryMetrics | null;
  citations: Citation[];
  locale: UiLocale;
  turnLabel?: string;
}

const PIPELINE_BADGE_CLASSES: Record<PipelinePath, string> = {
  cache_hit: "bg-emerald-100 text-[#064E3B] border-emerald-300",
  fast_path: "bg-emerald-50 text-[#065F46] border-emerald-200",
  fallback_rewrite: "bg-amber-50 text-amber-900 border-amber-300",
  guardrail_refusal: "bg-slate-100 text-slate-800 border-slate-300",
  greeting: "bg-emerald-50 text-[#065F46] border-emerald-200",
  abstain: "bg-slate-100 text-slate-800 border-slate-300",
};

function formatMs(value: number): string {
  if (value >= 1000) {
    return `${(value / 1000).toFixed(2)} s`;
  }
  return `${Math.round(value)} ms`;
}

function formatUsd(value: number): string {
  if (value === 0) {
    return "$0.0000";
  }
  if (value < 0.0001) {
    return `$${value.toFixed(6)}`;
  }
  return `$${value.toFixed(4)}`;
}

interface MetricRowProps {
  label: string;
  value: string;
  highlight?: boolean;
}

function MetricRow({ label, value, highlight = false }: MetricRowProps) {
  return (
    <div className="flex items-center justify-between gap-2 py-1.5 text-xs">
      <dt className="text-slate-600">{label}</dt>
      <dd
        className={`font-mono font-medium ${
          highlight ? "text-[#065F46] font-semibold" : "text-slate-900"
        }`}
      >
        {value}
      </dd>
    </div>
  );
}

export function EngineeringInspector({
  isOpen,
  onClose,
  telemetry,
  citations,
  locale,
  turnLabel,
}: EngineeringInspectorProps) {
  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  const t = getDictionary(locale);
  const numberLocale = locale === "de" ? "de-DE" : "en-US";

  const pipelineCopy = telemetry
    ? t.inspector.pipelineDetails[telemetry.pipeline_path]
    : null;
  const pipelineBadgeClass = telemetry
    ? PIPELINE_BADGE_CLASSES[telemetry.pipeline_path]
    : "";

  const cacheStatusValue = telemetry
    ? telemetry.cache_hit
      ? t.inspector.cacheHitLabel(
          telemetry.cache_similarity != null
            ? (telemetry.cache_similarity * 100).toFixed(1)
            : null
        )
      : t.inspector.cacheMissLabel
    : "";

  const maxCitationScore = citations.reduce(
    (max, item) => (item.score > max ? item.score : max),
    0
  );

  return (
    <AnimatePresence>
      {isOpen ? (
        <>
          <m.div
            key="inspector-backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            onClick={onClose}
            className="fixed inset-0 z-30 bg-slate-900/30 backdrop-blur-[2px] lg:hidden"
            aria-hidden="true"
          />

          <m.aside
            key="inspector-panel"
            id="engineering-inspector"
            aria-label={t.inspector.title}
            initial={{ opacity: 0, x: 24 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 24 }}
            transition={{ duration: 0.24, ease: [0.16, 1, 0.3, 1] }}
            className="fixed inset-y-0 right-0 z-40 flex w-full max-w-sm flex-col border-l border-slate-200 bg-white shadow-xl lg:static lg:z-auto lg:h-full lg:w-[360px] lg:shrink-0 lg:shadow-none"
          >
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3.5">
              <div className="flex items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-50 text-[#047857] ring-1 ring-emerald-700/15">
                  <Activity className="h-4 w-4" aria-hidden="true" />
                </span>
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    {t.inspector.title}
                  </h2>
                  <p className="text-xs text-slate-600">
                    {turnLabel ?? t.inspector.defaultSubtitle}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label={t.inspector.closeAriaLabel}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {!telemetry ? (
                <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-5 text-center">
                  <Gauge
                    className="mx-auto mb-2 h-6 w-6 text-slate-500"
                    aria-hidden="true"
                  />
                  <p className="text-sm font-medium text-slate-800">
                    {t.inspector.emptyTitle}
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-slate-600">
                    {t.inspector.emptyDescription}
                  </p>
                </div>
              ) : (
                <>
                  <section
                    aria-labelledby="inspector-route-heading"
                    className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <h3
                        id="inspector-route-heading"
                        className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-600"
                      >
                        <Layers className="h-3.5 w-3.5" aria-hidden="true" />
                        {t.inspector.routingHeading}
                      </h3>
                      {pipelineCopy ? (
                        <span
                          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${pipelineBadgeClass}`}
                        >
                          {pipelineCopy.label}
                        </span>
                      ) : null}
                    </div>
                    {pipelineCopy ? (
                      <p className="mt-2 text-xs leading-relaxed text-slate-700">
                        {pipelineCopy.description}
                      </p>
                    ) : null}
                    <dl className="mt-3 divide-y divide-slate-200/80 border-t border-slate-200/80 pt-1">
                      <MetricRow
                        label={t.inspector.pipelinePathLabel}
                        value={telemetry.pipeline_path}
                      />
                      <MetricRow
                        label={t.inspector.modelLabel}
                        value={telemetry.model}
                      />
                      <MetricRow
                        label={t.inspector.cacheStatusLabel}
                        value={cacheStatusValue}
                        highlight={telemetry.cache_hit}
                      />
                      <MetricRow
                        label={t.inspector.requestIdLabel}
                        value={telemetry.request_id}
                      />
                    </dl>
                  </section>

                  <section
                    aria-labelledby="inspector-latency-heading"
                    className="rounded-xl border border-slate-200 bg-white p-3.5"
                  >
                    <h3
                      id="inspector-latency-heading"
                      className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-600"
                    >
                      <Gauge className="h-3.5 w-3.5" aria-hidden="true" />
                      {t.inspector.latencyHeading}
                    </h3>
                    <dl className="mt-2 divide-y divide-slate-100">
                      <MetricRow
                        label={t.inspector.retrievalLabel}
                        value={formatMs(telemetry.retrieval_ms)}
                      />
                      <MetricRow
                        label={t.inspector.rerankLabel}
                        value={formatMs(telemetry.rerank_ms)}
                      />
                      <MetricRow
                        label={t.inspector.ttftLabel}
                        value={formatMs(telemetry.ttft_ms)}
                      />
                      <MetricRow
                        label={t.inspector.llmLabel}
                        value={formatMs(telemetry.llm_ms)}
                      />
                      <MetricRow
                        label={t.inspector.totalLatencyLabel}
                        value={formatMs(telemetry.total_ms)}
                        highlight
                      />
                    </dl>
                  </section>

                  <section
                    aria-labelledby="inspector-cost-heading"
                    className="rounded-xl border border-slate-200 bg-white p-3.5"
                  >
                    <h3
                      id="inspector-cost-heading"
                      className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-600"
                    >
                      <DollarSign className="h-3.5 w-3.5" aria-hidden="true" />
                      {t.inspector.tokensCostHeading}
                    </h3>
                    <dl className="mt-2 divide-y divide-slate-100">
                      <MetricRow
                        label={t.inspector.promptTokensLabel}
                        value={telemetry.prompt_tokens.toLocaleString(
                          numberLocale
                        )}
                      />
                      <MetricRow
                        label={t.inspector.completionTokensLabel}
                        value={telemetry.completion_tokens.toLocaleString(
                          numberLocale
                        )}
                      />
                      <MetricRow
                        label={t.inspector.estimatedCostLabel}
                        value={formatUsd(telemetry.estimated_cost_usd)}
                        highlight
                      />
                    </dl>
                  </section>

                  <section
                    aria-labelledby="inspector-citations-heading"
                    className="rounded-xl border border-slate-200 bg-white p-3.5"
                  >
                    <h3
                      id="inspector-citations-heading"
                      className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-600"
                    >
                      <Database className="h-3.5 w-3.5" aria-hidden="true" />
                      {t.inspector.citationsHeading(citations.length)}
                    </h3>
                    {citations.length === 0 ? (
                      <p className="mt-2 text-xs text-slate-600">
                        {t.inspector.noCitations}
                      </p>
                    ) : (
                      <ul className="mt-2.5 space-y-2.5">
                        {citations.map((citation, idx) => {
                          const widthPct =
                            maxCitationScore > 0
                              ? Math.min(
                                  100,
                                  Math.max(
                                    8,
                                    Math.round(
                                      (citation.score / maxCitationScore) * 100
                                    )
                                  )
                                )
                              : 100;

                          return (
                            <li
                              key={`${citation.url}-${idx}`}
                              className="rounded-lg border border-slate-200/80 bg-slate-50/60 p-2.5"
                            >
                              <div className="flex items-start justify-between gap-2">
                                <a
                                  href={citation.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 text-xs font-medium text-slate-900 hover:text-[#047857] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
                                >
                                  <span className="line-clamp-2">
                                    {citation.title}
                                  </span>
                                  <ExternalLink
                                    className="h-3 w-3 shrink-0 text-slate-500"
                                    aria-hidden="true"
                                  />
                                </a>
                                <span className="shrink-0 rounded bg-white px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#065F46] ring-1 ring-slate-200">
                                  {citation.score.toFixed(4)}
                                </span>
                              </div>
                              <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-slate-600">
                                <span className="uppercase font-semibold">
                                  {citation.source}
                                </span>
                                {citation.section_path ? (
                                  <span className="truncate">
                                    {citation.section_path}
                                  </span>
                                ) : null}
                              </div>
                              <div
                                className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-200"
                                aria-hidden="true"
                              >
                                <div
                                  className="h-full rounded-full bg-[#00A859]"
                                  style={{ width: `${widthPct}%` }}
                                />
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </section>
                </>
              )}

              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <p className="flex items-center gap-1.5 font-semibold text-slate-900">
                  <Cpu className="h-3.5 w-3.5 text-[#047857]" aria-hidden="true" />
                  {t.inspector.architectureTitle}
                </p>
                <p className="mt-1 leading-relaxed">
                  {t.inspector.architecturePrefix}
                  <code className="font-mono">unicode61</code>
                  {t.inspector.architectureSuffix}
                </p>
              </div>
            </div>
          </m.aside>
        </>
      ) : null}
    </AnimatePresence>
  );
}

"use client";

import { useEffect, useId, useState } from "react";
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

const TERM_BUTTON_CLASS =
  "cursor-help text-left underline decoration-dotted decoration-slate-400 underline-offset-4 transition-colors hover:text-slate-900 hover:decoration-[#047857] focus-visible:rounded-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]";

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
  termId: string;
  label: string;
  helpText: string;
  value: string;
  highlight?: boolean;
  isTooltipOpen: boolean;
  onHoverStart: (id: string) => void;
  onHoverEnd: (id: string) => void;
  onToggle: (id: string) => void;
}

function MetricRow({
  termId,
  label,
  helpText,
  value,
  highlight = false,
  isTooltipOpen,
  onHoverStart,
  onHoverEnd,
  onToggle,
}: MetricRowProps) {
  const tooltipId = useId();

  return (
    <div
      className="relative flex items-center justify-between gap-2 py-1.5 text-xs"
      onMouseLeave={() => onHoverEnd(termId)}
    >
      <dt className="text-slate-600">
        <button
          type="button"
          onClick={(event) => {
            event.stopPropagation();
            onToggle(termId);
          }}
          onMouseEnter={() => onHoverStart(termId)}
          onFocus={() => onHoverStart(termId)}
          onBlur={() => onHoverEnd(termId)}
          aria-expanded={isTooltipOpen}
          aria-describedby={isTooltipOpen ? tooltipId : undefined}
          className={TERM_BUTTON_CLASS}
        >
          {label}
        </button>
      </dt>
      <dd
        className={`font-mono font-medium ${
          highlight ? "font-semibold text-[#065F46]" : "text-slate-900"
        }`}
      >
        {value}
      </dd>
      <AnimatePresence>
        {isTooltipOpen ? (
          <m.div
            key={tooltipId}
            id={tooltipId}
            role="tooltip"
            initial={{ opacity: 0, y: 4, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 3, scale: 0.98 }}
            transition={{ duration: 0.15, ease: [0.16, 1, 0.3, 1] }}
            onClick={(event) => event.stopPropagation()}
            className="absolute left-0 right-0 top-full z-50 mt-1 rounded-lg border border-slate-700/80 bg-slate-900 px-3 py-2 text-[11px] font-normal normal-case leading-relaxed tracking-normal text-slate-100 shadow-lg"
          >
            {helpText}
          </m.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}

interface InlineTermButtonProps {
  termId: string;
  label: string;
  code?: boolean;
  isTooltipOpen: boolean;
  tooltipId: string;
  onHoverStart: (id: string) => void;
  onHoverEnd: (id: string) => void;
  onToggle: (id: string) => void;
}

function InlineTermButton({
  termId,
  label,
  code = false,
  isTooltipOpen,
  tooltipId,
  onHoverStart,
  onHoverEnd,
  onToggle,
}: InlineTermButtonProps) {
  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation();
        onToggle(termId);
      }}
      onMouseEnter={() => onHoverStart(termId)}
      onMouseLeave={() => onHoverEnd(termId)}
      onFocus={() => onHoverStart(termId)}
      onBlur={() => onHoverEnd(termId)}
      aria-expanded={isTooltipOpen}
      aria-describedby={isTooltipOpen ? tooltipId : undefined}
      className={`inline ${TERM_BUTTON_CLASS} ${code ? "font-mono" : ""}`}
    >
      {label}
    </button>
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
  const [pinnedTermId, setPinnedTermId] = useState<string | null>(null);
  const [hoveredTermId, setHoveredTermId] = useState<string | null>(null);

  const citationsTooltipId = useId();
  const architectureTooltipId = useId();

  const activeTermId = pinnedTermId ?? hoveredTermId;

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (pinnedTermId !== null || hoveredTermId !== null) {
          setPinnedTermId(null);
          setHoveredTermId(null);
          return;
        }
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose, pinnedTermId, hoveredTermId]);

  const handleHoverStart = (id: string) => {
    setHoveredTermId(id);
  };

  const handleHoverEnd = (id: string) => {
    setHoveredTermId((current) => (current === id ? null : current));
  };

  const handleToggle = (id: string) => {
    setPinnedTermId((current) => (current === id ? null : id));
  };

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

  const archHelpMap: Record<string, string> = {
    "arch-fts5": t.inspector.termHelp.fts5,
    "arch-unicode61": t.inspector.termHelp.unicode61,
    "arch-qdrant": t.inspector.termHelp.qdrant,
    "arch-rrf": t.inspector.termHelp.rrf,
    "arch-parent-child": t.inspector.termHelp.parentChild,
  };
  const activeArchHelp =
    activeTermId && activeTermId in archHelpMap
      ? archHelpMap[activeTermId]
      : null;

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
            onClick={() => setPinnedTermId(null)}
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

            <div className="flex-1 space-y-4 overflow-y-auto p-4">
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
                    <dl className="mt-3 divide-y divide-slate-200/80 border-t border-slate-200/80 pt-1">
                      <MetricRow
                        termId="pipeline-path"
                        label={t.inspector.pipelinePathLabel}
                        helpText={t.inspector.termHelp.pipelinePath}
                        value={telemetry.pipeline_path}
                        isTooltipOpen={activeTermId === "pipeline-path"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="model"
                        label={t.inspector.modelLabel}
                        helpText={t.inspector.termHelp.model}
                        value={telemetry.model}
                        isTooltipOpen={activeTermId === "model"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="cache-status"
                        label={t.inspector.cacheStatusLabel}
                        helpText={t.inspector.termHelp.cacheStatus}
                        value={cacheStatusValue}
                        highlight={telemetry.cache_hit}
                        isTooltipOpen={activeTermId === "cache-status"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="request-id"
                        label={t.inspector.requestIdLabel}
                        helpText={t.inspector.termHelp.requestId}
                        value={telemetry.request_id}
                        isTooltipOpen={activeTermId === "request-id"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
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
                        termId="retrieval"
                        label={t.inspector.retrievalLabel}
                        helpText={t.inspector.termHelp.retrieval}
                        value={formatMs(telemetry.retrieval_ms)}
                        isTooltipOpen={activeTermId === "retrieval"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="rerank"
                        label={t.inspector.rerankLabel}
                        helpText={t.inspector.termHelp.rerank}
                        value={formatMs(telemetry.rerank_ms)}
                        isTooltipOpen={activeTermId === "rerank"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="ttft"
                        label={t.inspector.ttftLabel}
                        helpText={t.inspector.termHelp.ttft}
                        value={formatMs(telemetry.ttft_ms)}
                        isTooltipOpen={activeTermId === "ttft"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="llm"
                        label={t.inspector.llmLabel}
                        helpText={t.inspector.termHelp.llm}
                        value={formatMs(telemetry.llm_ms)}
                        isTooltipOpen={activeTermId === "llm"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="total-latency"
                        label={t.inspector.totalLatencyLabel}
                        helpText={t.inspector.termHelp.totalLatency}
                        value={formatMs(telemetry.total_ms)}
                        highlight
                        isTooltipOpen={activeTermId === "total-latency"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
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
                        termId="prompt-tokens"
                        label={t.inspector.promptTokensLabel}
                        helpText={t.inspector.termHelp.promptTokens}
                        value={telemetry.prompt_tokens.toLocaleString(
                          numberLocale
                        )}
                        isTooltipOpen={activeTermId === "prompt-tokens"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="completion-tokens"
                        label={t.inspector.completionTokensLabel}
                        helpText={t.inspector.termHelp.completionTokens}
                        value={telemetry.completion_tokens.toLocaleString(
                          numberLocale
                        )}
                        isTooltipOpen={activeTermId === "completion-tokens"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                      <MetricRow
                        termId="estimated-cost"
                        label={t.inspector.estimatedCostLabel}
                        helpText={t.inspector.termHelp.estimatedCost}
                        value={formatUsd(telemetry.estimated_cost_usd)}
                        highlight
                        isTooltipOpen={activeTermId === "estimated-cost"}
                        onHoverStart={handleHoverStart}
                        onHoverEnd={handleHoverEnd}
                        onToggle={handleToggle}
                      />
                    </dl>
                  </section>

                  <section
                    aria-labelledby="inspector-citations-heading"
                    className="rounded-xl border border-slate-200 bg-white p-3.5"
                  >
                    <div
                      className="relative"
                      onMouseLeave={() => handleHoverEnd("citation-scores")}
                    >
                      <h3
                        id="inspector-citations-heading"
                        className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-600"
                      >
                        <Database className="h-3.5 w-3.5" aria-hidden="true" />
                        <button
                          type="button"
                          onClick={(event) => {
                            event.stopPropagation();
                            handleToggle("citation-scores");
                          }}
                          onMouseEnter={() =>
                            handleHoverStart("citation-scores")
                          }
                          onFocus={() => handleHoverStart("citation-scores")}
                          onBlur={() => handleHoverEnd("citation-scores")}
                          aria-expanded={activeTermId === "citation-scores"}
                          aria-describedby={
                            activeTermId === "citation-scores"
                              ? citationsTooltipId
                              : undefined
                          }
                          className={`uppercase tracking-wider ${TERM_BUTTON_CLASS}`}
                        >
                          {t.inspector.citationsHeading(citations.length)}
                        </button>
                      </h3>
                      <AnimatePresence>
                        {activeTermId === "citation-scores" ? (
                          <m.div
                            key={citationsTooltipId}
                            id={citationsTooltipId}
                            role="tooltip"
                            initial={{ opacity: 0, y: 4, scale: 0.97 }}
                            animate={{ opacity: 1, y: 0, scale: 1 }}
                            exit={{ opacity: 0, y: 3, scale: 0.98 }}
                            transition={{
                              duration: 0.15,
                              ease: [0.16, 1, 0.3, 1],
                            }}
                            onClick={(event) => event.stopPropagation()}
                            className="absolute left-0 right-0 top-full z-50 mt-1.5 rounded-lg border border-slate-700/80 bg-slate-900 px-3 py-2 text-[11px] font-normal normal-case leading-relaxed tracking-normal text-slate-100 shadow-lg"
                          >
                            {t.inspector.termHelp.citationScores}
                          </m.div>
                        ) : null}
                      </AnimatePresence>
                    </div>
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
                                <span className="font-semibold uppercase">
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
                                <m.div
                                  key={`${telemetry.request_id}-${citation.url}-${idx}`}
                                  initial={{ width: "0%" }}
                                  animate={{ width: `${widthPct}%` }}
                                  transition={{
                                    duration: 0.55,
                                    delay: 0.08 + idx * 0.06,
                                    ease: [0.16, 1, 0.3, 1],
                                  }}
                                  className="h-full rounded-full bg-[#00A859]"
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

              <div className="relative rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <AnimatePresence>
                  {activeArchHelp ? (
                    <m.div
                      key={activeTermId ?? "arch-tooltip"}
                      id={architectureTooltipId}
                      role="tooltip"
                      initial={{ opacity: 0, y: 4, scale: 0.97 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: 3, scale: 0.98 }}
                      transition={{ duration: 0.15, ease: [0.16, 1, 0.3, 1] }}
                      onClick={(event) => event.stopPropagation()}
                      className="absolute bottom-full left-0 right-0 z-50 mb-1.5 rounded-lg border border-slate-700/80 bg-slate-900 px-3 py-2 text-[11px] font-normal leading-relaxed text-slate-100 shadow-lg"
                    >
                      {activeArchHelp}
                    </m.div>
                  ) : null}
                </AnimatePresence>
                <p className="flex items-center gap-1.5 font-semibold text-slate-900">
                  <Cpu className="h-3.5 w-3.5 text-[#047857]" aria-hidden="true" />
                  {t.inspector.architectureTitle}
                </p>
                <p className="mt-1 leading-relaxed">
                  <InlineTermButton
                    termId="arch-fts5"
                    label={t.inspector.architectureTerms.fts5Label}
                    isTooltipOpen={activeTermId === "arch-fts5"}
                    tooltipId={architectureTooltipId}
                    onHoverStart={handleHoverStart}
                    onHoverEnd={handleHoverEnd}
                    onToggle={handleToggle}
                  />{" "}
                  (
                  <InlineTermButton
                    termId="arch-unicode61"
                    label={t.inspector.architectureTerms.unicode61Label}
                    code
                    isTooltipOpen={activeTermId === "arch-unicode61"}
                    tooltipId={architectureTooltipId}
                    onHoverStart={handleHoverStart}
                    onHoverEnd={handleHoverEnd}
                    onToggle={handleToggle}
                  />
                  ) +{" "}
                  <InlineTermButton
                    termId="arch-qdrant"
                    label={t.inspector.architectureTerms.qdrantLabel}
                    isTooltipOpen={activeTermId === "arch-qdrant"}
                    tooltipId={architectureTooltipId}
                    onHoverStart={handleHoverStart}
                    onHoverEnd={handleHoverEnd}
                    onToggle={handleToggle}
                  />{" "}
                  +{" "}
                  <InlineTermButton
                    termId="arch-rrf"
                    label={t.inspector.architectureTerms.rrfLabel}
                    isTooltipOpen={activeTermId === "arch-rrf"}
                    tooltipId={architectureTooltipId}
                    onHoverStart={handleHoverStart}
                    onHoverEnd={handleHoverEnd}
                    onToggle={handleToggle}
                  />{" "}
                  +{" "}
                  <InlineTermButton
                    termId="arch-parent-child"
                    label={t.inspector.architectureTerms.parentChildLabel}
                    isTooltipOpen={activeTermId === "arch-parent-child"}
                    tooltipId={architectureTooltipId}
                    onHoverStart={handleHoverStart}
                    onHoverEnd={handleHoverEnd}
                    onToggle={handleToggle}
                  />
                  .
                </p>
              </div>
            </div>
          </m.aside>
        </>
      ) : null}
    </AnimatePresence>
  );
}

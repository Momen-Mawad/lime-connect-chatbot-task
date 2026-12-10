"use client";

import { BookOpen, ExternalLink, HelpCircle } from "lucide-react";
import { getDictionary, type UiLocale } from "@/lib/i18n";
import type { Citation } from "@/lib/types";

interface CitationPillsProps {
  citations: Citation[];
  locale: UiLocale;
}

function getDisplayHost(url: string, source: Citation["source"]): string {
  try {
    const parsed = new URL(url);
    return parsed.hostname;
  } catch {
    // Fallback to canonical Lime Connect subdomain when URL parsing fails.
    return source === "faq" ? "faq.lime-connect.com" : "docs.lime-connect.com";
  }
}

export function CitationPills({ citations, locale }: CitationPillsProps) {
  if (citations.length === 0) {
    return null;
  }

  const t = getDictionary(locale);

  return (
    <div className="mt-3 border-t border-slate-200/80 pt-3">
      <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-600">
        {t.messages.sourcesHeading(citations.length)}
      </p>
      <ul className="flex flex-wrap gap-2" aria-label={t.messages.sourcesListAriaLabel}>
        {citations.map((citation, index) => {
          const host = getDisplayHost(citation.url, citation.source);
          const isFaq = citation.source === "faq" || host.includes("faq.");
          const Icon = isFaq ? HelpCircle : BookOpen;

          return (
            <li key={`${citation.url}-${index}`}>
              <a
                href={citation.url}
                target="_blank"
                rel="noopener noreferrer"
                title={
                  citation.section_path
                    ? `${citation.title} — ${citation.section_path}`
                    : citation.title
                }
                className="group inline-flex max-w-full items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-800 transition-colors hover:border-[#047857]/40 hover:bg-emerald-50 hover:text-[#065F46] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
              >
                <Icon
                  className="h-3.5 w-3.5 shrink-0 text-[#047857]"
                  aria-hidden="true"
                />
                <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#065F46] ring-1 ring-emerald-700/15">
                  {host}
                </span>
                <span className="truncate max-w-[200px] sm:max-w-[260px]">
                  {citation.title}
                </span>
                <ExternalLink
                  className="h-3 w-3 shrink-0 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-[#047857]"
                  aria-hidden="true"
                />
              </a>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

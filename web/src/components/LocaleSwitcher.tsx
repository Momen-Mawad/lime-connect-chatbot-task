"use client";

import { Globe } from "lucide-react";
import { getDictionary, type UiLocale } from "@/lib/i18n";

interface LocaleSwitcherProps {
  locale: UiLocale;
  onChange: (nextLocale: UiLocale) => void;
  compact?: boolean;
}

export function LocaleSwitcher({
  locale,
  onChange,
  compact = false,
}: LocaleSwitcherProps) {
  const t = getDictionary(locale);

  const options: ReadonlyArray<{
    code: UiLocale;
    label: string;
    ariaLabel: string;
  }> = [
    {
      code: "en",
      label: t.localeSwitcher.enLabel,
      ariaLabel: t.localeSwitcher.enAriaLabel,
    },
    {
      code: "de",
      label: t.localeSwitcher.deLabel,
      ariaLabel: t.localeSwitcher.deAriaLabel,
    },
  ];

  return (
    <div
      role="group"
      aria-label={t.localeSwitcher.groupLabel}
      className="inline-flex items-center gap-0.5 rounded-full border border-slate-200 bg-white p-0.5 text-xs shadow-2xs"
    >
      {!compact ? (
        <span
          className="inline-flex items-center pl-2 pr-1 text-slate-700"
          aria-hidden="true"
        >
          <Globe className="h-3.5 w-3.5 text-[#047857]" />
        </span>
      ) : null}

      {options.map((option) => {
        const isActive = locale === option.code;

        return (
          <button
            key={option.code}
            type="button"
            onClick={() => onChange(option.code)}
            aria-pressed={isActive}
            aria-label={option.ariaLabel}
            className={`rounded-full px-2.5 py-1 font-semibold tracking-wide transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857] ${
              isActive
                ? "bg-[#047857] text-white"
                : "text-slate-700 hover:bg-slate-100 hover:text-slate-900"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

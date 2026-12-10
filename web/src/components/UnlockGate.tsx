"use client";

import { useState } from "react";
import type { SyntheticEvent } from "react";
import * as m from "motion/react-m";
import { ArrowRight, Eye, EyeOff, Lock, ShieldCheck } from "lucide-react";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { ApiError, verifyPassphrase } from "@/lib/api";
import { getDictionary, type UiLocale } from "@/lib/i18n";

interface UnlockGateProps {
  onUnlocked: () => void;
  locale: UiLocale;
  onLocaleChange: (nextLocale: UiLocale) => void;
}

type UnlockError =
  | { kind: "invalid" }
  | { kind: "verify_failed" }
  | { kind: "network" }
  | { kind: "custom"; message: string }
  | null;

export function UnlockGate({
  onUnlocked,
  locale,
  onLocaleChange,
}: UnlockGateProps) {
  const [passphrase, setPassphrase] = useState("");
  const [showPassphrase, setShowPassphrase] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorState, setErrorState] = useState<UnlockError>(null);

  const t = getDictionary(locale);

  let resolvedErrorMessage: string | null = null;
  if (errorState !== null) {
    switch (errorState.kind) {
      case "invalid":
        resolvedErrorMessage = t.unlock.invalidPassphrase;
        break;
      case "verify_failed":
        resolvedErrorMessage = t.unlock.verifyFailed;
        break;
      case "network":
        resolvedErrorMessage = t.unlock.networkError;
        break;
      case "custom":
        resolvedErrorMessage = errorState.message;
        break;
    }
  }

  const handleSubmit = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = passphrase.trim();
    if (!trimmed || isSubmitting) {
      return;
    }

    setIsSubmitting(true);
    setErrorState(null);

    try {
      const status = await verifyPassphrase(trimmed);
      if (status.authenticated) {
        onUnlocked();
      } else {
        setErrorState({ kind: "verify_failed" });
      }
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 401) {
          setErrorState({ kind: "invalid" });
        } else {
          setErrorState({ kind: "custom", message: error.message });
        }
      } else {
        setErrorState({ kind: "network" });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <m.div
      role="dialog"
      aria-modal="true"
      aria-labelledby="unlock-gate-title"
      aria-describedby="unlock-gate-desc"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.22 }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/55 p-4 backdrop-blur-sm"
    >
      <m.div
        initial={{ opacity: 0, y: 16, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 12, scale: 0.98 }}
        transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}
        className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
      >
        <div className="border-b border-slate-100 bg-gradient-to-br from-emerald-50/90 via-white to-white px-6 py-5">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#047857] text-white shadow-sm">
                <Lock className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-[#065F46]">
                  {t.unlock.eyebrow}
                </p>
                <h2
                  id="unlock-gate-title"
                  className="text-lg font-bold tracking-tight text-slate-900"
                >
                  {t.unlock.title}
                </h2>
              </div>
            </div>
            <LocaleSwitcher
              locale={locale}
              onChange={onLocaleChange}
              compact
            />
          </div>
          <p
            id="unlock-gate-desc"
            className="mt-3 text-sm leading-relaxed text-slate-700"
          >
            {t.unlock.subtitlePrefix}
            <code className="font-mono text-xs">
              {t.unlock.subtitleCookieLabel}
            </code>
            {t.unlock.subtitleSuffix}
          </p>
        </div>

        <form
          onSubmit={(event) => {
            void handleSubmit(event);
          }}
          className="space-y-4 p-6"
        >
          <div>
            <label
              htmlFor="demo-passphrase-input"
              className="block text-sm font-medium text-slate-900"
            >
              {t.unlock.passphraseLabel}
            </label>
            <div className="relative mt-1.5">
              <input
                id="demo-passphrase-input"
                name="passphrase"
                type={showPassphrase ? "text" : "password"}
                autoComplete="current-password"
                autoFocus
                required
                value={passphrase}
                onChange={(event) => {
                  setPassphrase(event.target.value);
                  if (errorState) {
                    setErrorState(null);
                  }
                }}
                placeholder={t.unlock.passphrasePlaceholder}
                aria-invalid={resolvedErrorMessage ? "true" : "false"}
                aria-describedby={
                  resolvedErrorMessage ? "unlock-error-message" : undefined
                }
                className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pl-3.5 pr-11 text-sm text-slate-900 placeholder:text-slate-500 transition-colors focus:border-[#047857] focus:outline-none focus:ring-2 focus:ring-[#047857]/20"
              />
              <button
                type="button"
                onClick={() => setShowPassphrase((prev) => !prev)}
                aria-label={
                  showPassphrase
                    ? t.unlock.hidePassphrase
                    : t.unlock.showPassphrase
                }
                className="absolute inset-y-0 right-1 my-auto flex h-8 w-8 items-center justify-center rounded-lg text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
              >
                {showPassphrase ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          {resolvedErrorMessage ? (
            <p
              id="unlock-error-message"
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-800"
            >
              {resolvedErrorMessage}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={isSubmitting || passphrase.trim().length === 0}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#047857] px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-[#065F46] disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857]"
          >
            <span>
              {isSubmitting ? t.unlock.verifying : t.unlock.unlockButton}
            </span>
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </button>

          <p className="flex items-center justify-center gap-1.5 text-xs text-slate-600">
            <ShieldCheck
              className="h-3.5 w-3.5 text-[#047857]"
              aria-hidden="true"
            />
            <span>{t.unlock.rememberNote}</span>
          </p>
        </form>
      </m.div>
    </m.div>
  );
}

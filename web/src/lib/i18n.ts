"use client";

import { useEffect, useSyncExternalStore } from "react";
import type { PipelinePath } from "@/lib/types";

export type UiLocale = "en" | "de";

export const UI_LOCALE_STORAGE_KEY = "lime_ui_locale";
const LOCALE_CHANGE_EVENT = "lime-ui-locale-change";

export interface PipelineCopy {
  label: string;
  description: string;
}

export interface UiDictionary {
  skipToMain: string;
  localeSwitcher: {
    groupLabel: string;
    enLabel: string;
    deLabel: string;
    enAriaLabel: string;
    deAriaLabel: string;
  };
  header: {
    brandName: string;
    badgeTitle: string;
    subtitle: string;
    healthAriaLabel: string;
    chunksIndexed: (formattedCount: string) => string;
    checkingIndex: string;
    backendOffline: string;
    newChat: string;
    inspector: string;
  };
  unlock: {
    eyebrow: string;
    title: string;
    subtitlePrefix: string;
    subtitleCookieLabel: string;
    subtitleSuffix: string;
    passphraseLabel: string;
    passphrasePlaceholder: string;
    showPassphrase: string;
    hidePassphrase: string;
    invalidPassphrase: string;
    verifyFailed: string;
    networkError: string;
    verifying: string;
    unlockButton: string;
    rememberNote: string;
  };
  emptyState: {
    eyebrow: string;
    headline: string;
    subheadline: string;
    sourcesListAriaLabel: string;
    faqSourceDesc: string;
    docsSourceDesc: string;
    examplesHeading: string;
  };
  composer: {
    inputLabel: string;
    inputPlaceholder: string;
    stopAriaLabel: string;
    stopButton: string;
    sendAriaLabel: string;
    sendButton: string;
    hintEnterPrefix: string;
    hintSendMiddle: string;
    hintNewlineSuffix: string;
    groundedIn: string;
    indexUpdatedLabel: string;
    generationStopped: string;
    unexpectedError: string;
  };
  messages: {
    logAriaLabel: string;
    assistantName: string;
    streamingStatus: string;
    generatingAriaLabel: string;
    inspectTurnTitle: string;
    errorHeading: string;
    retryButton: string;
    sourcesHeading: (count: number) => string;
    sourcesListAriaLabel: string;
    pipelineShort: Record<PipelinePath, string>;
  };
  inspector: {
    title: string;
    defaultSubtitle: string;
    turnLabel: (turnNumber: number) => string;
    closeAriaLabel: string;
    emptyTitle: string;
    emptyDescription: string;
    routingHeading: string;
    pipelinePathLabel: string;
    modelLabel: string;
    cacheStatusLabel: string;
    cacheHitLabel: (similarityPct: string | null) => string;
    cacheMissLabel: string;
    requestIdLabel: string;
    latencyHeading: string;
    retrievalLabel: string;
    rerankLabel: string;
    ttftLabel: string;
    llmLabel: string;
    totalLatencyLabel: string;
    tokensCostHeading: string;
    tokensLabel: string;
    promptTokensLabel: string;
    completionTokensLabel: string;
    estimatedCostLabel: string;
    citationsHeading: (count: number) => string;
    noCitations: string;
    architectureTitle: string;
    architecturePrefix: string;
    architectureSuffix: string;
    pipelineDetails: Record<PipelinePath, PipelineCopy>;
  };
}

export const UI_DICTIONARIES: Record<UiLocale, UiDictionary> = {
  en: {
    skipToMain: "Skip to main content",
    localeSwitcher: {
      groupLabel: "UI language",
      enLabel: "EN",
      deLabel: "DE",
      enAriaLabel: "EN — Switch interface language to English",
      deAriaLabel: "DE — Switch interface language to German",
    },
    header: {
      brandName: "Lime Connect",
      badgeTitle: "Product Assistant",
      subtitle: "Grounded in official FAQ & Docs (EN & DE)",
      healthAriaLabel: "Backend index health",
      chunksIndexed: (formattedCount) => `${formattedCount} chunks indexed`,
      checkingIndex: "Checking index...",
      backendOffline: "Backend offline",
      newChat: "New chat",
      inspector: "Inspector",
    },
    unlock: {
      eyebrow: "Lime Connect Assistant",
      title: "Reviewer Access Gate",
      subtitlePrefix:
        "Enter the demo passphrase to unlock the live Product Assistant. Your session stays verified in an ",
      subtitleCookieLabel: "HttpOnly",
      subtitleSuffix: " cookie for 30 days.",
      passphraseLabel: "Demo passphrase",
      passphrasePlaceholder: "Enter passphrase",
      showPassphrase: "Show passphrase",
      hidePassphrase: "Hide passphrase",
      invalidPassphrase: "Invalid passphrase.",
      verifyFailed: "Unable to verify passphrase. Please try again.",
      networkError:
        "Could not reach the authentication server. Please retry.",
      verifying: "Verifying...",
      unlockButton: "Unlock Assistant",
      rememberNote: "Protected via HMAC-signed cookie authentication",
    },
    emptyState: {
      eyebrow: "Bilingual Hybrid RAG · faq & docs.lime-connect.com",
      headline: "Lime Connect Product Assistant",
      subheadline:
        "Lime Connect Product Assistant answers technical, onboarding, channel, and security questions about Lime Connect in English and German. Using bilingual hybrid search across official documentation, every streamed response provides verified canonical citations, grounded abstention when evidence is missing, and live per-turn retrieval telemetry.",
      sourcesListAriaLabel: "Indexed official Lime Connect documentation sources",
      faqSourceDesc: "Product FAQs, limits & account workflows",
      docsSourceDesc: "Widget setup, channels, AI Hub & API docs",
      examplesHeading: "Try an example question (EN & DE)",
    },
    composer: {
      inputLabel: "Ask a question about Lime Connect in English or German",
      inputPlaceholder:
        "Ask about Lime Connect features, limits, or setup (EN / DE)...",
      stopAriaLabel: "Stop — Stop generating response",
      stopButton: "Stop",
      sendAriaLabel: "Ask — Send question",
      sendButton: "Ask",
      hintEnterPrefix: "Press",
      hintSendMiddle: "to send,",
      hintNewlineSuffix: "for a new line.",
      groundedIn: "Grounded in",
      indexUpdatedLabel: "Index updated",
      generationStopped: "Generation stopped.",
      unexpectedError:
        "An unexpected error occurred while contacting the assistant.",
    },
    messages: {
      logAriaLabel: "Conversation history",
      assistantName: "Lime Connect Assistant",
      streamingStatus: "Streaming...",
      generatingAriaLabel: "Generating grounded answer",
      inspectTurnTitle: "Inspect turn telemetry in Engineering Inspector",
      errorHeading: "Unable to complete this response",
      retryButton: "Retry question",
      sourcesHeading: (count) => `Sources (${count})`,
      sourcesListAriaLabel: "Grounded documentation sources",
      pipelineShort: {
        cache_hit: "Cache Hit",
        fast_path: "Fast Path",
        fallback_rewrite: "Fallback Rewrite",
        guardrail_refusal: "Guardrail",
        greeting: "Greeting",
        abstain: "Abstain",
      },
    },
    inspector: {
      title: "Engineering Inspector",
      defaultSubtitle: "Latest RAG telemetry",
      turnLabel: (turnNumber) => `Turn #${turnNumber} telemetry`,
      closeAriaLabel: "Close Engineering Inspector",
      emptyTitle: "No query telemetry yet",
      emptyDescription:
        "Ask a question or pick an example prompt to inspect live retrieval timings, cache status, token usage, and citation scores.",
      routingHeading: "Pipeline Routing",
      pipelinePathLabel: "Pipeline Path",
      modelLabel: "Model",
      cacheStatusLabel: "Cache Status",
      cacheHitLabel: (similarityPct) =>
        similarityPct ? `Hit (${similarityPct}%)` : "Hit",
      cacheMissLabel: "Miss",
      requestIdLabel: "Request ID",
      latencyHeading: "Latency Breakdown",
      retrievalLabel: "Retrieval",
      rerankLabel: "Rerank",
      ttftLabel: "TTFT",
      llmLabel: "LLM",
      totalLatencyLabel: "Total Latency",
      tokensCostHeading: "Tokens & Cost",
      tokensLabel: "Tokens",
      promptTokensLabel: "Prompt Tokens",
      completionTokensLabel: "Completion Tokens",
      estimatedCostLabel: "Estimated Cost",
      citationsHeading: (count) => `Retrieved Citation Scores (${count})`,
      noCitations: "No retrieved documents attached to this turn.",
      architectureTitle: "Hybrid RAG Architecture",
      architecturePrefix: "SQLite FTS5 (",
      architectureSuffix:
        ") + Qdrant Local + RRF fusion + Parent-Child context expansion.",
      pipelineDetails: {
        cache_hit: {
          label: "Cache Hit",
          description:
            "Served from SQLite exact/semantic query cache (0 LLM calls)",
        },
        fast_path: {
          label: "Fast Path",
          description:
            "High-confidence hybrid retrieval -> single structured LLM call",
        },
        fallback_rewrite: {
          label: "Fallback Rewrite",
          description:
            "Low initial confidence -> cross-lingual query expansion",
        },
        guardrail_refusal: {
          label: "Guardrail Refusal",
          description: "Deterministic pre-route refusal on prompt injection",
        },
        greeting: {
          label: "Greeting",
          description: "Deterministic pre-route greeting ($0 LLM cost)",
        },
        abstain: {
          label: "Grounded Abstain",
          description:
            "Below confidence threshold or upstream fallback abstention",
        },
      },
    },
  },
  de: {
    skipToMain: "Zum Hauptinhalt springen",
    localeSwitcher: {
      groupLabel: "Sprache der Oberfläche",
      enLabel: "EN",
      deLabel: "DE",
      enAriaLabel: "EN — Oberfläche auf Englisch umstellen",
      deAriaLabel: "DE — Oberfläche auf Deutsch umstellen",
    },
    header: {
      brandName: "Lime Connect",
      badgeTitle: "Produkt-Assistent",
      subtitle: "Basiert auf offiziellen FAQ & Docs (EN & DE)",
      healthAriaLabel: "Status des Backend-Index",
      chunksIndexed: (formattedCount) => `${formattedCount} Chunks indexiert`,
      checkingIndex: "Index wird geprüft...",
      backendOffline: "Backend offline",
      newChat: "Neuer Chat",
      inspector: "Inspektor",
    },
    unlock: {
      eyebrow: "Lime Connect Assistent",
      title: "Zugangsschutz für Prüfer",
      subtitlePrefix:
        "Geben Sie die Demo-Passphrase ein, um den Live-Produkt-Assistenten freizuschalten. Ihre Sitzung bleibt 30 Tage lang in einem ",
      subtitleCookieLabel: "HttpOnly",
      subtitleSuffix: "-Cookie verifiziert.",
      passphraseLabel: "Demo-Passphrase",
      passphrasePlaceholder: "Passphrase eingeben",
      showPassphrase: "Passphrase anzeigen",
      hidePassphrase: "Passphrase verbergen",
      invalidPassphrase: "Ungültige Passphrase.",
      verifyFailed:
        "Passphrase konnte nicht überprüft werden. Bitte erneut versuchen.",
      networkError:
        "Authentifizierungsserver nicht erreichbar. Bitte erneut versuchen.",
      verifying: "Wird geprüft...",
      unlockButton: "Assistenten freischalten",
      rememberNote:
        "Geschützt durch HMAC-signierte Cookie-Authentifizierung (30 Tage)",
    },
    emptyState: {
      eyebrow: "Zweisprachiges Hybrid-RAG · faq & docs.lime-connect.com",
      headline: "Lime Connect Produkt-Assistent",
      subheadline:
        "Der Lime Connect Produkt-Assistent beantwortet technische Fragen sowie Fragen zu Onboarding, Kanälen und Sicherheit rund um Lime Connect auf Deutsch und Englisch. Über zweisprachige Hybrid-Suche in der offiziellen Dokumentation liefert jede gestreamte Antwort verifizierte Quellenangaben, belegte Enthaltung bei fehlender Evidenz und Live-Telemetrie.",
      sourcesListAriaLabel: "Indexierte offizielle Lime Connect-Dokumentationsquellen",
      faqSourceDesc: "Produkt-FAQ, Limits & Konto-Workflows",
      docsSourceDesc: "Widget-Setup, Kanäle, AI Hub & API-Doku",
      examplesHeading: "Beispielfrage testen (EN & DE)",
    },
    composer: {
      inputLabel: "Frage zu Lime Connect auf Deutsch oder Englisch stellen",
      inputPlaceholder:
        "Fragen zu Lime Connect-Funktionen, Limits oder Einrichtung (EN / DE)...",
      stopAriaLabel: "Stopp — Antwortgenerierung stoppen",
      stopButton: "Stopp",
      sendAriaLabel: "Senden — Frage senden",
      sendButton: "Senden",
      hintEnterPrefix: "Drücken Sie",
      hintSendMiddle: "zum Senden,",
      hintNewlineSuffix: "für eine neue Zeile.",
      groundedIn: "Basiert auf",
      indexUpdatedLabel: "Indexstand",
      generationStopped: "Generierung gestoppt.",
      unexpectedError:
        "Bei der Anfrage an den Assistenten ist ein unerwarteter Fehler aufgetreten.",
    },
    messages: {
      logAriaLabel: "Gesprächsverlauf",
      assistantName: "Lime Connect Assistent",
      streamingStatus: "Wird gestreamt...",
      generatingAriaLabel: "Belegte Antwort wird erstellt",
      inspectTurnTitle: "Antwort-Telemetrie im Engineering-Inspektor prüfen",
      errorHeading: "Antwort konnte nicht abgeschlossen werden",
      retryButton: "Frage wiederholen",
      sourcesHeading: (count) => `Quellen (${count})`,
      sourcesListAriaLabel: "Belegte Dokumentationsquellen",
      pipelineShort: {
        cache_hit: "Cache-Treffer",
        fast_path: "Schnellpfad",
        fallback_rewrite: "Fallback-Umschreibung",
        guardrail_refusal: "Schutzregel",
        greeting: "Begrüßung",
        abstain: "Enthaltung",
      },
    },
    inspector: {
      title: "Engineering-Inspektor",
      defaultSubtitle: "Aktuelle RAG-Telemetrie",
      turnLabel: (turnNumber) => `Antwort #${turnNumber} · Telemetrie`,
      closeAriaLabel: "Engineering-Inspektor schließen",
      emptyTitle: "Noch keine Abfrage-Telemetrie",
      emptyDescription:
        "Stellen Sie eine Frage oder wählen Sie ein Beispiel, um Retrieval-Latenzen, Cache-Status, Token-Verbrauch und Quellen-Scores live zu prüfen.",
      routingHeading: "Pipeline-Routing",
      pipelinePathLabel: "Pipeline-Pfad",
      modelLabel: "Modell",
      cacheStatusLabel: "Cache-Status",
      cacheHitLabel: (similarityPct) =>
        similarityPct ? `Treffer (${similarityPct} %)` : "Treffer",
      cacheMissLabel: "Kein Treffer",
      requestIdLabel: "Anfrage-ID",
      latencyHeading: "Latenz-Aufschlüsselung",
      retrievalLabel: "Retrieval",
      rerankLabel: "Reranking",
      ttftLabel: "TTFT",
      llmLabel: "LLM",
      totalLatencyLabel: "Gesamtlatenz",
      tokensCostHeading: "Tokens & Kosten",
      tokensLabel: "Tokens",
      promptTokensLabel: "Prompt-Tokens",
      completionTokensLabel: "Antwort-Tokens",
      estimatedCostLabel: "Geschätzte Kosten",
      citationsHeading: (count) => `Abgerufene Quellen (${count})`,
      noCitations: "Für diese Antwort wurden keine Dokumente angehängt.",
      architectureTitle: "Hybrid-RAG-Architektur",
      architecturePrefix: "SQLite FTS5 (",
      architectureSuffix:
        ") + Qdrant Local + RRF-Fusion + Parent-Child-Kontexterweiterung.",
      pipelineDetails: {
        cache_hit: {
          label: "Cache-Treffer",
          description:
            "Aus dem exakten/semantischen SQLite-Cache beantwortet (0 LLM-Aufrufe)",
        },
        fast_path: {
          label: "Schnellpfad",
          description:
            "Hybrides Retrieval mit hoher Konfidenz -> einzelner strukturierter LLM-Aufruf",
        },
        fallback_rewrite: {
          label: "Fallback-Umschreibung",
          description:
            "Geringe Anfangskonfidenz -> sprachübergreifende Suchanfrage-Erweiterung",
        },
        guardrail_refusal: {
          label: "Schutzregel-Ablehnung",
          description:
            "Deterministische Vorab-Ablehnung bei Prompt-Injection",
        },
        greeting: {
          label: "Begrüßung",
          description: "Deterministische Begrüßung ohne LLM-Kosten (0 $)",
        },
        abstain: {
          label: "Belegte Enthaltung",
          description:
            "Unterhalb des Konfidenz-Schwellenwerts oder Fallback-Enthaltung",
        },
      },
    },
  },
};

function isUiLocale(value: string | null): value is UiLocale {
  return value === "en" || value === "de";
}

function readStoredLocale(): UiLocale | null {
  try {
    const stored = window.localStorage.getItem(UI_LOCALE_STORAGE_KEY);
    return isUiLocale(stored) ? stored : null;
  } catch {
    // Accessing localStorage can fail in restricted browser contexts; fall back safely.
    return null;
  }
}

function detectBrowserLocale(): UiLocale {
  if (typeof navigator !== "undefined" && typeof navigator.language === "string") {
    return navigator.language.toLowerCase().startsWith("de") ? "de" : "en";
  }
  return "en";
}

function getClientLocaleSnapshot(): UiLocale {
  if (typeof window === "undefined") {
    return "en";
  }
  return readStoredLocale() ?? detectBrowserLocale();
}

function getServerLocaleSnapshot(): UiLocale {
  return "en";
}

function subscribeToLocale(callback: () => void): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key === null || event.key === UI_LOCALE_STORAGE_KEY) {
      callback();
    }
  };
  const handleCustomChange = () => {
    callback();
  };

  window.addEventListener("storage", handleStorage);
  window.addEventListener(LOCALE_CHANGE_EVENT, handleCustomChange);
  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener(LOCALE_CHANGE_EVENT, handleCustomChange);
  };
}

export function setStoredUiLocale(nextLocale: UiLocale): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(UI_LOCALE_STORAGE_KEY, nextLocale);
  } catch {
    // Persisting locale preference is best-effort when storage quota/privacy blocks writes.
  }
  document.documentElement.lang = nextLocale;
  window.dispatchEvent(new Event(LOCALE_CHANGE_EVENT));
}

export function getDictionary(locale: UiLocale): UiDictionary {
  return UI_DICTIONARIES[locale];
}

export function useUiLocale(): {
  locale: UiLocale;
  setLocale: (nextLocale: UiLocale) => void;
  t: UiDictionary;
} {
  const locale = useSyncExternalStore(
    subscribeToLocale,
    getClientLocaleSnapshot,
    getServerLocaleSnapshot
  );

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  return {
    locale,
    setLocale: setStoredUiLocale,
    t: UI_DICTIONARIES[locale],
  };
}

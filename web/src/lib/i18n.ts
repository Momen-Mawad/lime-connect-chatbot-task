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
    generationStopped: string;
    unexpectedError: string;
  };
  messages: {
    logAriaLabel: string;
    assistantName: string;
    streamingStatus: string;
    streamingStages: readonly [string, string, string];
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
    architectureTerms: {
      fts5Label: string;
      unicode61Label: string;
      qdrantLabel: string;
      rrfLabel: string;
      parentChildLabel: string;
    };
    termHelp: {
      pipelinePath: string;
      model: string;
      cacheStatus: string;
      requestId: string;
      retrieval: string;
      rerank: string;
      ttft: string;
      llm: string;
      totalLatency: string;
      promptTokens: string;
      completionTokens: string;
      estimatedCost: string;
      citationScores: string;
      fts5: string;
      unicode61: string;
      qdrant: string;
      rrf: string;
      parentChild: string;
    };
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
      brandName: "Lime Connect Assistant",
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
      headline: "Lime Connect Product Assistant",
      subheadline:
        "Ask questions about Lime Connect features, setup, channels, and security — answered from official documentation with verified citations.",
      sourcesListAriaLabel: "Indexed official Lime Connect documentation sources",
      faqSourceDesc: "Product FAQs, limits & account workflows",
      docsSourceDesc: "Widget setup, channels, AI Hub & API docs",
      examplesHeading: "Try an example question",
    },
    composer: {
      inputLabel: "Ask a question about Lime Connect in English or German",
      inputPlaceholder: "Ask about Lime Connect",
      stopAriaLabel: "Stop — Stop generating response",
      stopButton: "Stop",
      sendAriaLabel: "Ask — Send question",
      sendButton: "Ask",
      hintEnterPrefix: "Press",
      hintSendMiddle: "to send,",
      hintNewlineSuffix: "for a new line.",
      generationStopped: "Generation stopped.",
      unexpectedError:
        "An unexpected error occurred while contacting the assistant.",
    },
    messages: {
      logAriaLabel: "Conversation history",
      assistantName: "Lime Connect Assistant",
      streamingStatus: "Streaming...",
      streamingStages: [
        "Searching official docs...",
        "Ranking relevant passages...",
        "Drafting grounded answer...",
      ],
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
      architectureTerms: {
        fts5Label: "SQLite FTS5",
        unicode61Label: "unicode61",
        qdrantLabel: "Qdrant Local",
        rrfLabel: "RRF fusion",
        parentChildLabel: "Parent-Child context expansion",
      },
      termHelp: {
        pipelinePath:
          "The execution route taken by the RAG engine for this turn — e.g., Cache Hit (0 LLM calls), Fast Path (high-confidence first search), Fallback Rewrite (query expanded), or Abstain.",
        model:
          "The language model used to synthesize the grounded response from the retrieved Lime Connect documentation.",
        cacheStatus:
          "Indicates whether this question matched a previous answer in the exact/semantic SQLite cache (Hit = instant, 0 LLM calls) or ran fresh (Miss).",
        requestId:
          "Unique trace identifier for this turn in backend logs and telemetry.",
        retrieval:
          "Time spent searching official Lime Connect docs using hybrid keyword (FTS5) and semantic vector (Qdrant) search.",
        rerank:
          "Time spent rescoring candidate passages so the most relevant documentation appears at the top.",
        ttft: "Time To First Token — how long it took before the first streamed token appeared.",
        llm: "Total time spent by the language model generating the answer.",
        totalLatency:
          "End-to-end wall-clock duration from sending the request to receiving the final streamed event.",
        promptTokens:
          "Input tokens sent to the model, including system rules, retrieved documentation chunks, conversation history, and your question.",
        completionTokens:
          "Output tokens generated by the model for its answer.",
        estimatedCost:
          "Approximate USD cost of this turn calculated from prompt and completion token counts.",
        citationScores:
          "Relevance scores from hybrid retrieval fusion (RRF) showing how strongly each official doc matched your question.",
        fts5: "SQLite Full-Text Search 5 — fast lexical/keyword index for exact product terms, settings, and error names.",
        unicode61:
          "SQLite FTS5 tokenizer that normalizes Unicode characters and diacritics (such as German umlauts) for accurate matching.",
        qdrant:
          "Local vector database storing semantic embeddings to match meaning even when wording differs.",
        rrf: "Reciprocal Rank Fusion — merges keyword and vector search rankings into one balanced result list.",
        parentChild:
          "Matches small, precise child chunks during search, then expands to their larger parent section so the LLM has complete context.",
      },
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
      brandName: "Lime Connect Assistent",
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
      headline: "Lime Connect Produkt-Assistent",
      subheadline:
        "Stellen Sie Fragen zu Lime Connect-Funktionen, Einrichtung, Kanälen und Sicherheit — beantwortet auf Basis der offiziellen Dokumentation mit verifizierten Quellen.",
      sourcesListAriaLabel: "Indexierte offizielle Lime Connect-Dokumentationsquellen",
      faqSourceDesc: "Produkt-FAQ, Limits & Konto-Workflows",
      docsSourceDesc: "Widget-Setup, Kanäle, AI Hub & API-Doku",
      examplesHeading: "Beispielfrage testen",
    },
    composer: {
      inputLabel: "Frage zu Lime Connect auf Deutsch oder Englisch stellen",
      inputPlaceholder: "Fragen zu Lime Connect",
      stopAriaLabel: "Stopp — Antwortgenerierung stoppen",
      stopButton: "Stopp",
      sendAriaLabel: "Senden — Frage senden",
      sendButton: "Senden",
      hintEnterPrefix: "Drücken Sie",
      hintSendMiddle: "zum Senden,",
      hintNewlineSuffix: "für eine neue Zeile.",
      generationStopped: "Generierung gestoppt.",
      unexpectedError:
        "Bei der Anfrage an den Assistenten ist ein unerwarteter Fehler aufgetreten.",
    },
    messages: {
      logAriaLabel: "Gesprächsverlauf",
      assistantName: "Lime Connect Assistent",
      streamingStatus: "Wird gestreamt...",
      streamingStages: [
        "Offizielle Dokumentation wird durchsucht...",
        "Relevante Passagen werden bewertet...",
        "Belegte Antwort wird formuliert...",
      ],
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
      architectureTerms: {
        fts5Label: "SQLite FTS5",
        unicode61Label: "unicode61",
        qdrantLabel: "Qdrant Local",
        rrfLabel: "RRF-Fusion",
        parentChildLabel: "Parent-Child-Kontexterweiterung",
      },
      termHelp: {
        pipelinePath:
          "Der Ausführungspfad der RAG-Engine für diese Antwort — z. B. Cache-Treffer (0 LLM-Aufrufe), Schnellpfad (hohe Konfidenz), Fallback-Umschreibung oder Enthaltung.",
        model:
          "Das Sprachmodell, das die belegte Antwort aus der abgerufenen Lime Connect-Dokumentation generiert hat.",
        cacheStatus:
          "Zeigt an, ob die Frage aus dem exakten/semantischen SQLite-Cache beantwortet wurde (Treffer = sofort, 0 LLM-Aufrufe) oder neu berechnet wurde (Kein Treffer).",
        requestId:
          "Eindeutige Trace-ID für diese Anfrage in Backend-Logs und Telemetrie.",
        retrieval:
          "Zeit für die hybride Suche in der offiziellen Dokumentation aus Schlüsselwort- (FTS5) und Vektorsuche (Qdrant).",
        rerank:
          "Zeit für die Neubewertung abgerufener Textstellen, damit die relevantesten Passagen ganz oben stehen.",
        ttft: "Time To First Token — Wartezeit bis zum ersten gestreamten Token der Antwort.",
        llm: "Gesamtzeit, die das Sprachmodell für die Generierung der Antwort benötigt hat.",
        totalLatency:
          "Gesamtdauer vom Absenden der Anfrage bis zum letzten gestreamten Ereignis.",
        promptTokens:
          "Eingabe-Tokens an das Modell, inklusive Systemregeln, abgerufener Dokumentations-Chunks, Verlauf und Ihrer Frage.",
        completionTokens:
          "Ausgabe-Tokens, die das Modell für die Antwort generiert hat.",
        estimatedCost:
          "Geschätzte Kosten dieser Antwort in USD basierend auf Prompt- und Antwort-Tokens.",
        citationScores:
          "Relevanz-Scores aus der hybriden Retrieval-Fusion (RRF), die zeigen, wie gut jede offizielle Quelle zur Frage passt.",
        fts5: "SQLite Full-Text Search 5 — schneller Schlüsselwort-Index für exakte Produktbegriffe, Einstellungen und Fehlernamen.",
        unicode61:
          "SQLite-FTS5-Tokenizer zur Normalisierung von Unicode-Zeichen und Diakritika (z. B. Umlaute) für präzise Treffer.",
        qdrant:
          "Lokale Vektordatenbank für semantische Embeddings, um Inhalte auch bei anderer Formulierung zu finden.",
        rrf: "Reciprocal Rank Fusion — kombiniert Ranglisten aus Schlüsselwort- und Vektorsuche zu einer ausgewogenen Ergebnisliste.",
        parentChild:
          "Sucht präzise kleine Child-Chunks und erweitert sie anschließend auf den vollständigen Parent-Abschnitt für besseren LLM-Kontext.",
      },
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

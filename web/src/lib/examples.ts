import type { ExamplePrompt, LanguageCode } from "@/lib/types";

export const EXAMPLE_PROMPTS_BY_LOCALE: Record<
  LanguageCode,
  readonly ExamplePrompt[]
> = {
  en: [
    {
      id: "live-timeout-en",
      label: "Live conversation timeout",
      language: "en",
      category: "Widget Settings",
      question:
        "Where in Lime Connect can I set a chat to close automatically if there is no response within 10 minutes?",
    },
    {
      id: "offline-wording-en",
      label: "Change offline mode texts",
      language: "en",
      category: "Widget Editor",
      question:
        "I want to change the texts shown to our customers in the chat when we are offline. Where can I do that?",
    },
    {
      id: "widget-test-url-en",
      label: "Widget test URL",
      language: "en",
      category: "Testing",
      question:
        "How can I test my website widget without putting it on my homepage?",
    },
    {
      id: "whatsapp-limits-en",
      label: "WhatsApp template PDF/video limits",
      language: "en",
      category: "WhatsApp",
      question:
        "What are the maximum file sizes for video and PDF attachments in a WhatsApp newsletter (WhatsApp template)? And is the image limit really 5 MB?",
    },
    {
      id: "password-rules-en",
      label: "Password rules",
      language: "en",
      category: "Security",
      question: "What are the password rules for my team?",
    },
    {
      id: "delete-whatsapp-en",
      label: "Delete WhatsApp message",
      language: "en",
      category: "Channels",
      question:
        "I sent a WhatsApp message to the wrong customer, can I delete it?",
    },
  ],
  de: [
    {
      id: "live-timeout-de",
      label: "Timeout für Live-Gespräche",
      language: "de",
      category: "Widget-Einstellungen",
      question:
        "Wo kann ich in Lime Connect einstellen, dass ein Chat automatisch geschlossen wird, wenn innerhalb von 10 Minuten keine Antwort kommt?",
    },
    {
      id: "offline-wording-de",
      label: "Offline-Modus Texte ändern",
      language: "de",
      category: "Widget-Editor",
      question:
        "Ich möchte die Texte ändern, die unsere Kunden im Chat angezeigt bekommen, wenn wir nicht da sind. Wo kann ich das machen?",
    },
    {
      id: "widget-test-url-de",
      label: "Widget-Test-URL",
      language: "de",
      category: "Testen",
      question:
        "Wie kann ich mein Website-Widget testen, ohne es auf meiner Homepage einzubinden?",
    },
    {
      id: "whatsapp-limits-de",
      label: "WhatsApp-Vorlage PDF/Video-Limits",
      language: "de",
      category: "WhatsApp",
      question:
        "Wie groß dürfen Video- und PDF-Anhänge in einem WhatsApp-Newsletter (WhatsApp-Vorlage) maximal sein? Und gilt für Bilder wirklich ein Limit von 5 MB?",
    },
    {
      id: "password-rules-de",
      label: "Passwortregeln",
      language: "de",
      category: "Sicherheit",
      question: "Welche Passwortregeln gelten für mein Team?",
    },
    {
      id: "delete-whatsapp-de",
      label: "WhatsApp-Nachricht löschen",
      language: "de",
      category: "Kanäle",
      question:
        "Ich habe eine WhatsApp-Nachricht an den falschen Kunden gesendet – kann ich sie löschen?",
    },
  ],
} as const;

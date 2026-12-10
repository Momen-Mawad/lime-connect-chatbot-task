import type { ExamplePrompt } from "@/lib/types";

export const EXAMPLE_PROMPTS: readonly ExamplePrompt[] = [
  {
    id: "live-timeout",
    label: "Live conversation timeout",
    language: "en",
    category: "Widget Settings",
    question:
      "Where in Lime Connect can I set a chat to close automatically if there is no response within 10 minutes?",
  },
  {
    id: "offline-wording",
    label: "Offline-Modus Texte ändern",
    language: "de",
    category: "Widget-Editor",
    question:
      "Ich möchte die Texte ändern, die unsere Kunden im Chat angezeigt bekommen, wenn wir nicht da sind. Wo kann ich das machen?",
  },
  {
    id: "widget-test-url",
    label: "Widget test URL",
    language: "en",
    category: "Testing",
    question:
      "How can I test my website widget without putting it on my homepage?",
  },
  {
    id: "whatsapp-limits",
    label: "WhatsApp-Vorlage PDF/Video limits",
    language: "de",
    category: "WhatsApp",
    question:
      "Wie groß dürfen Video- und PDF-Anhänge in einem WhatsApp-Newsletter (WhatsApp-Vorlage) maximal sein? Und gilt für Bilder wirklich ein Limit von 5 MB?",
  },
  {
    id: "password-rules",
    label: "Password rules",
    language: "en",
    category: "Security",
    question: "What are the password rules for my team?",
  },
  {
    id: "delete-whatsapp",
    label: "Delete WhatsApp message",
    language: "en",
    category: "Channels",
    question:
      "I sent a WhatsApp message to the wrong customer, can I delete it?",
  },
] as const;

import type { Metadata } from "next";
import { JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import type { ReactNode } from "react";
import "./globals.css";

const plusJakartaSans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-jakarta",
  display: "swap",
});

const jetBrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains",
  display: "swap",
});

const SITE_URL = (
  process.env.NEXT_PUBLIC_SITE_URL?.trim() ||
  "https://lime-connect.momen-mawad.com"
).replace(/\/$/, "");

const SITE_TITLE = "Lime Connect Product Assistant — Bilingual RAG Chatbot";
const SITE_DESCRIPTION =
  "Ask technical, onboarding, channel, and security questions about Lime Connect in English or German. Strictly grounded in faq.lime-connect.com and docs.lime-connect.com with live citations and telemetry.";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: SITE_TITLE,
    template: "%s | Lime Connect Product Assistant",
  },
  description: SITE_DESCRIPTION,
  applicationName: "Lime Connect Product Assistant",
  alternates: {
    canonical: "/",
    languages: {
      en: "/",
      de: "/",
      "x-default": "/",
    },
  },
  keywords: [
    "Lime Connect",
    "Product Assistant",
    "RAG Chatbot",
    "Lime Connect Docs",
    "Lime Connect FAQ",
    "Customer Messaging",
    "WhatsApp Business",
    "WebChat Widget",
  ],
  robots: {
    index: true,
    follow: true,
  },
  openGraph: {
    type: "website",
    url: "/",
    locale: "en_US",
    alternateLocale: ["de_DE"],
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    siteName: "Lime Connect Product Assistant",
    images: [
      {
        url: "/opengraph-image",
        width: 1200,
        height: 630,
        alt: SITE_TITLE,
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    images: ["/opengraph-image"],
  },
};

const STRUCTURED_DATA = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Organization",
      "@id": "https://www.lime-connect.com/#org",
      name: "Lime Connect",
      url: "https://www.lime-connect.com",
      sameAs: [
        "https://faq.lime-connect.com",
        "https://docs.lime-connect.com",
        "https://www.linkedin.com/company/lime-connect",
      ],
    },
    {
      "@type": "WebSite",
      "@id": `${SITE_URL}/#website`,
      url: `${SITE_URL}/`,
      name: "Lime Connect Product Assistant",
      inLanguage: ["en", "de"],
      publisher: {
        "@id": "https://www.lime-connect.com/#org",
      },
    },
    {
      "@type": "SoftwareApplication",
      "@id": `${SITE_URL}/#app`,
      name: "Lime Connect Product Assistant",
      url: `${SITE_URL}/`,
      applicationCategory: "BusinessApplication",
      operatingSystem: "Web",
      inLanguage: ["en", "de"],
      description: SITE_DESCRIPTION,
      datePublished: "2026-12-10",
      dateModified: "2026-12-10",
      publisher: {
        "@id": "https://www.lime-connect.com/#org",
      },
      isBasedOn: [
        "https://faq.lime-connect.com/",
        "https://docs.lime-connect.com/",
      ],
      featureList: [
        "Bilingual English and German Hybrid RAG (SQLite FTS5 + Qdrant Local)",
        "Real-time Server-Sent Events (SSE) streaming answers",
        "Clickable canonical citations to faq.lime-connect.com and docs.lime-connect.com",
        "Per-turn Engineering Inspector with latency, cache, and cost telemetry",
      ],
    },
  ],
} as const;

export default function RootLayout({
  children,
}: Readonly<{
  children: ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${plusJakartaSans.variable} ${jetBrainsMono.variable}`}
    >
      <body className="min-h-screen bg-[#F8FAFC] font-sans text-[#0F172A] antialiased">
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(STRUCTURED_DATA),
          }}
        />
        {children}
      </body>
    </html>
  );
}

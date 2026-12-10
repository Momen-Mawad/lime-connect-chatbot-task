import { ImageResponse } from "next/og";

export const alt = "Lime Connect Product Assistant — Bilingual RAG Chatbot";
export const size = {
  width: 1200,
  height: 630,
};
export const contentType = "image/png";

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "56px 64px",
          backgroundColor: "#F8FAFC",
          backgroundImage:
            "radial-gradient(circle at 90% 10%, rgba(0, 168, 89, 0.16), transparent 55%), radial-gradient(circle at 10% 90%, rgba(4, 120, 87, 0.10), transparent 50%)",
          fontFamily: "sans-serif",
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "18px" }}>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                width: "60px",
                height: "60px",
                borderRadius: "16px",
                backgroundColor: "#00A859",
              }}
            >
              <svg
                width="34"
                height="34"
                viewBox="0 0 24 24"
                fill="none"
                stroke="#FFFFFF"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                <path d="M8 10h8" />
                <path d="M8 14h5" />
              </svg>
            </div>
            <div style={{ display: "flex", flexDirection: "column" }}>
              <span
                style={{
                  fontSize: "28px",
                  fontWeight: 700,
                  color: "#0F172A",
                  letterSpacing: "-0.02em",
                }}
              >
                Lime Connect
              </span>
              <span
                style={{
                  fontSize: "18px",
                  fontWeight: 600,
                  color: "#047857",
                }}
              >
                Product Assistant
              </span>
            </div>
          </div>

          <div
            style={{
              display: "flex",
              alignItems: "center",
              borderRadius: "9999px",
              border: "1px solid rgba(4, 120, 87, 0.25)",
              backgroundColor: "#ECFDF5",
              padding: "10px 20px",
              fontSize: "18px",
              fontWeight: 600,
              color: "#065F46",
            }}
          >
            EN &amp; DE · Hybrid RAG
          </div>
        </div>

        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: "20px",
            maxWidth: "980px",
          }}
        >
          <div
            style={{
              display: "flex",
              fontSize: "54px",
              fontWeight: 700,
              lineHeight: 1.15,
              color: "#0F172A",
              letterSpacing: "-0.03em",
            }}
          >
            Official Lime Connect Answers, Streamed with Verified Citations.
          </div>
          <div
            style={{
              display: "flex",
              fontSize: "24px",
              lineHeight: 1.45,
              color: "#334155",
            }}
          >
            Bilingual SQLite FTS5 + Qdrant Local retrieval grounded strictly in
            faq.lime-connect.com and docs.lime-connect.com with live turn
            telemetry.
          </div>
        </div>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            borderTop: "1px solid #E2E8F0",
            paddingTop: "24px",
          }}
        >
          <div style={{ display: "flex", gap: "16px" }}>
            <div
              style={{
                display: "flex",
                borderRadius: "10px",
                border: "1px solid #CBD5E1",
                backgroundColor: "#FFFFFF",
                padding: "8px 16px",
                fontSize: "18px",
                fontWeight: 600,
                color: "#065F46",
              }}
            >
              faq.lime-connect.com
            </div>
            <div
              style={{
                display: "flex",
                borderRadius: "10px",
                border: "1px solid #CBD5E1",
                backgroundColor: "#FFFFFF",
                padding: "8px 16px",
                fontSize: "18px",
                fontWeight: 600,
                color: "#065F46",
              }}
            >
              docs.lime-connect.com
            </div>
          </div>

          <div
            style={{
              display: "flex",
              fontSize: "18px",
              fontWeight: 600,
              color: "#475569",
            }}
          >
            lime-connect.momen-mawad.com
          </div>
        </div>
      </div>
    ),
    {
      ...size,
    }
  );
}

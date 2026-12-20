"use client";

import React, { useState } from "react";
import dynamic from "next/dynamic";
import { Send, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaSkeleton } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

const AIAnalystVisualizer = dynamic(
  () => import("@/components/motion/AIAnalystVisualizer").then((m) => m.AIAnalystVisualizer),
  { ssr: false, loading: () => <CyrvantaSkeleton height={160} /> },
);

const QUICK_PROMPTS = [
  "Explain current EURUSD market conditions and regime",
  "Summarize upcoming high-impact economic calendar events",
  "Why were recent trades accepted or rejected by the Risk Engine?",
  "Produce a full market, strategy and trading history research report",
];

export default function AnalystPage() {
  const { token, activeWorkspace } = useAuth();
  const [symbol, setSymbol] = useState("EURUSD");
  const [question, setQuestion] = useState(QUICK_PROMPTS[0]);
  const [busy, setBusy] = useState(false);
  const [response, setResponse] = useState<any>(null);

  async function ask(qText: string) {
    if (!token || !activeWorkspace || !qText.trim()) return;
    setBusy(true);
    try {
      const res = await cyrvantaApi.analystQuery(token, activeWorkspace.id, qText, symbol);
      setResponse(res);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell
      title="CYRVANTA AI Market Analyst"
      subtitle="Strictly read-only, tenant-scoped research intelligence separating verified facts from advisory commentary"
    >
      <div style={{ display: "grid", gap: 16 }}>
        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
            <span className="cy-badge cy-badge-green">
              <ShieldCheck size={12} /> READ-ONLY · ZERO EXECUTION OR RISK-EDIT ACCESS
            </span>
            <select className="cy-select" style={{ width: 140 }} value={symbol} onChange={(e) => setSymbol(e.target.value)}>
              {["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURJPY", "GBPJPY", "XAUUSD", "US100", "US500", "USOIL", "BTCUSD", "ETHUSD"].map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>

          <AIAnalystVisualizer active={busy} />

          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 12 }}>
            {QUICK_PROMPTS.map((p) => (
              <button
                key={p}
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ fontSize: 12, padding: "6px 10px" }}
                onClick={() => {
                  setQuestion(p);
                  ask(p);
                }}
              >
                {p}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              ask(question);
            }}
            style={{ display: "flex", gap: 8, marginTop: 12 }}
          >
            <input
              className="cy-input"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about market regimes, economic events, rejected opportunities, or your journal..."
            />
            <button type="submit" className="cy-btn cy-btn-primary" disabled={busy}>
              <Send size={14} /> {busy ? "Analyzing..." : "Ask"}
            </button>
          </form>
        </div>

        {response && (
          <div className="cy-grid-2">
            <div className="cy-card">
              <span className="cy-badge cy-badge-cyan">VERIFIED WORKSPACE FACTS (SOURCE-TRACED)</span>
              <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
                {response.verified_facts.map((f: any, idx: number) => (
                  <div key={idx} className="cy-card-elevated" style={{ fontSize: 12.5 }}>
                    <div style={{ fontSize: 11, color: "#00D5EB" }}>{f.source} · {f.metric}</div>
                    <div style={{ fontWeight: 600, marginTop: 2 }}>
                      {typeof f.value === "object" ? JSON.stringify(f.value) : String(f.value)}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="cy-card">
              <span className="cy-badge cy-badge-amber">GENERATED ADVISORY INTERPRETATION</span>
              <p style={{ marginTop: 14, fontSize: 14, lineHeight: 1.65, color: "#F8FAFC" }}>
                {response.generated_interpretation}
              </p>
              <p style={{ marginTop: 14, fontSize: 11.5, color: "var(--cy-text-muted)", lineHeight: 1.5 }}>
                {response.caution_notice}
              </p>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}

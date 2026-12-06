"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function NewsPage() {
  const { token, activeWorkspace } = useAuth();
  const [currency, setCurrency] = useState("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    cyrvantaApi
      .news(token, activeWorkspace.id, currency || undefined)
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [token, activeWorkspace, currency]);

  const badgeFor = (v: string) =>
    v === "verified_official"
      ? "cy-badge-green"
      : v === "editorial_report"
        ? "cy-badge-cyan"
        : "cy-badge-amber";

  return (
    <AppShell
      title="News Intelligence"
      subtitle="Strict separation of verified official releases vs editorial reports and unverified headlines"
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14, flexWrap: "wrap", gap: 10 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <select className="cy-select" style={{ width: 180 }} value={currency} onChange={(e) => setCurrency(e.target.value)}>
            <option value="">All Currencies</option>
            {["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"].map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          {data && (
            <span className={`cy-badge ${data.is_live_provider ? "cy-badge-green" : "cy-badge-amber"}`}>
              Source: {data.provider ?? "demo_reference"}
            </span>
          )}
        </div>
        <span className="cy-badge cy-badge-amber">
          Unverified headlines NEVER trigger deterministic trading rules
        </span>
      </div>

      {data?.failover_note && (
        <div
          className="cy-card-elevated"
          style={{ marginBottom: 12, borderColor: "rgba(245,158,11,0.45)", color: "#FCD34D", fontSize: 12 }}
        >
          {data.failover_note}
        </div>
      )}

      {loading && !data ? (
        <div className="cy-card"><CyrvantaLoader label="Loading Finnhub FX news wire & separating verified official releases..." /></div>
      ) : (
      <div style={{ display: "grid", gap: 12 }}>
        {(data?.items ?? []).map((item: any) => (
          <div key={item.news_id} className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, marginBottom: 8 }}>
              <span className={`cy-badge ${badgeFor(item.verification_status)}`}>
                {item.verification_status.replaceAll("_", " ")}
              </span>
              <span style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                {item.source} · {item.published_utc?.slice(0, 16).replace("T", " ")} UTC
              </span>
            </div>
            <h3 style={{ margin: "0 0 6px", fontSize: 16 }}>{item.headline}</h3>
            <p style={{ margin: "0 0 10px", fontSize: 13.5, color: "var(--cy-text-secondary)", lineHeight: 1.55 }}>
              {item.summary}
            </p>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, fontSize: 12 }}>
              <span style={{ color: "#00D5EB" }}>
                Exposed Instruments: {(item.exposed_instruments ?? []).join(", ")}
              </span>
              {typeof item.url === "string" && /^https?:\/\//.test(item.url) && (
                <a
                  href={item.url}
                  target="_blank"
                  rel="noreferrer noopener"
                  style={{ color: "#38E8FF", fontWeight: 600 }}
                >
                  Open Source Article →
                </a>
              )}
            </div>
          </div>
        ))}
      </div>
      )}
    </AppShell>
  );
}

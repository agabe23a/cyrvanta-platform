"use client";

import React, { useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function PortfolioPage() {
  const { token, activeWorkspace } = useAuth();
  const [status, setStatus] = useState<any>(null);
  const [risk, setRisk] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    Promise.all([
      cyrvantaApi.tradingStatus(token, activeWorkspace.id),
      cyrvantaApi.riskStatus(token, activeWorkspace.id),
    ])
      .then(([st, rk]) => {
        setStatus(st);
        setRisk(rk);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [token, activeWorkspace]);

  const acct = status?.account;
  const allocEntries = Object.entries(status?.allocation_pct ?? {});
  const ccyEntries = Object.entries(risk?.currency_concentration_pct ?? {});

  return (
    <AppShell title="Portfolio Overview" subtitle="Equity valuation, asset allocation, margin & currency concentration">
      {loading && !status ? (
        <div className="cy-card"><CyrvantaLoader label="Syncing demo portfolio valuation, margin & single-currency exposure..." /></div>
      ) : (
        <>
      <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 16 }}>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>TOTAL EQUITY</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4 }}>${(acct?.equity_usd ?? 0).toFixed(2)}</div>
        </div>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>CASH BALANCE</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4 }}>${(acct?.balance_usd ?? 0).toFixed(2)}</div>
        </div>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>MARGIN USED</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4 }}>${(acct?.margin_used_usd ?? 0).toFixed(2)}</div>
        </div>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>FREE MARGIN</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4, color: "#4ade80" }}>
            ${(acct?.free_margin_usd ?? 0).toFixed(2)}
          </div>
        </div>
      </div>

      <div className="cy-grid-2">
        <div className="cy-card">
          <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Asset Class Allocation</h3>
          <div style={{ display: "grid", gap: 10 }}>
            {allocEntries.map(([label, pct]: [string, any]) => (
              <div key={label}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                  <span style={{ textTransform: "capitalize" }}>{label.replace("_", " ")}</span>
                  <strong className="cy-tabular">{pct}%</strong>
                </div>
                <div style={{ height: 8, background: "#08182e", borderRadius: 999, overflow: "hidden" }}>
                  <div style={{ width: `${Math.min(100, Number(pct))}%`, height: "100%", background: "#00D5EB" }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="cy-card">
          <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Single-Currency Exposure Concentration</h3>
          {ccyEntries.length === 0 ? (
            <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>
              Zero currency exposure (account is 100% flat in cash).
            </p>
          ) : (
            <div style={{ display: "grid", gap: 10 }}>
              {ccyEntries.map(([ccy, pct]: [string, any]) => (
                <div key={ccy}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                    <strong>{ccy}</strong>
                    <span className="cy-tabular">{pct}% of equity</span>
                  </div>
                  <div style={{ height: 8, background: "#08182e", borderRadius: 999, overflow: "hidden" }}>
                    <div
                      style={{
                        width: `${Math.min(100, Number(pct) * 2)}%`,
                        height: "100%",
                        background: Number(pct) > 20 ? "#F59E0B" : "#1E6BF1",
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
        </>
      )}
    </AppShell>
  );
}

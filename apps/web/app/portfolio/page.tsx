"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ShieldCheck, Copy, Sliders, CheckCircle2, AlertTriangle } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function PortfolioPage() {
  const { token, activeWorkspace } = useAuth();
  const [status, setStatus] = useState<any>(null);
  const [risk, setRisk] = useState<any>(null);
  const [copilot, setCopilot] = useState<any>(null);
  const [shield, setShield] = useState<any>(null);
  const [copyPlan, setCopyPlan] = useState<any>(null);
  const [copySymbol, setCopySymbol] = useState("XAUUSD");
  const [copySide, setCopySide] = useState<"buy" | "sell">("buy");
  const [copySl, setCopySl] = useState("2630");
  const [copyTp, setCopyTp] = useState("2675");
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const [st, rk, hc, ss] = await Promise.all([
        cyrvantaApi.tradingStatus(token, activeWorkspace.id),
        cyrvantaApi.riskStatus(token, activeWorkspace.id),
        cyrvantaApi.hybridCopilot(token, activeWorkspace.id).catch(() => null),
        cyrvantaApi.sessionShield(token, activeWorkspace.id).catch(() => null),
      ]);
      setStatus(st);
      setRisk(rk);
      setCopilot(hc);
      setShield(ss);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const acct = status?.account;
  const allocEntries = Object.entries(status?.allocation_pct ?? {});
  const ccyEntries = Object.entries(risk?.currency_concentration_pct ?? {});

  async function toggleCopilotField(field: string, value: boolean) {
    if (!token || !activeWorkspace) return;
    await cyrvantaApi.updateHybridCopilot(token, activeWorkspace.id, { [field]: value });
    setMsg(`Hybrid Copilot updated (${field.replace(/_/g, " ")} = ${value ? "ON" : "OFF"}).`);
    await load();
  }

  async function previewPropCopy() {
    if (!token || !activeWorkspace) return;
    const plan = await cyrvantaApi.planPropCopy(token, activeWorkspace.id, {
      symbol: copySymbol,
      side: copySide,
      stop_loss: Number(copySl),
      take_profit: Number(copyTp),
    });
    setCopyPlan(plan);
  }

  return (
    <AppShell
      title="Portfolio & Hybrid Copilot"
      subtitle="Equity valuation, currency concentration, 24/7 Autonomous Trade Hygiene & Prop-Shield Multi-Account Copier"
    >
      {msg && (
        <div className="cy-card-elevated" style={{ marginBottom: 14, borderColor: "#00D5EB", fontSize: 12.5 }}>
          {msg}
        </div>
      )}

      {loading && !status ? (
        <div className="cy-card">
          <CyrvantaLoader label="Syncing demo portfolio valuation, Hybrid Copilot hygiene & Prop-Shield followers..." />
        </div>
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

          {/* Human-in-the-Loop Hybrid Copilot & Prop-Shield Multi-Account Copier */}
          {copilot && (
            <div className="cy-grid-2" style={{ marginBottom: 16 }}>
              <div className="cy-card" style={{ borderColor: "rgba(0,213,235,0.38)" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                      <Sliders size={15} color="#00D5EB" /> Hybrid Copilot — 24/7 Trade Hygiene
                    </h3>
                    <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                      You enter manually; CYRVANTA automates Break-Even, Multi-TP, Pre-News 50% De-Risk &amp; Weekend Guard.
                    </div>
                  </div>
                  <span className={`cy-badge ${copilot.config?.enabled ? "cy-badge-green" : "cy-badge-neutral"}`}>
                    {copilot.config?.enabled ? "ARMED" : "PAUSED"}
                  </span>
                </div>

                <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
                  {[
                    { key: "enabled", label: "Hybrid Copilot Master Switch" },
                    { key: "trailing_stop_enabled", label: `Auto Break-Even (+${copilot.config?.atr_break_even_trigger_r}R) & Trailing SL` },
                    { key: "multi_tp_enabled", label: `3-Stage Multi-TP Scale-Out (${copilot.config?.tp1_close_pct}% @ ${copilot.config?.tp1_r}R · ${copilot.config?.tp2_close_pct}% @ ${copilot.config?.tp2_r}R)` },
                    { key: "pre_news_derisk_enabled", label: `Pre-News Auto-De-Risk (Trim ${copilot.config?.pre_news_trim_pct}% + BE ${copilot.config?.pre_news_minutes}m before CPI/FOMC)` },
                    { key: "weekend_gap_guard_enabled", label: "Weekend Gap Guard (Flatten non-crypto Friday 20:00 UTC)" },
                  ].map((item) => (
                    <label
                      key={item.key}
                      className="cy-card-elevated"
                      style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12, cursor: "pointer", padding: "8px 10px" }}
                    >
                      <span>{item.label}</span>
                      <input
                        type="checkbox"
                        checked={Boolean(copilot.config?.[item.key])}
                        onChange={(e) => toggleCopilotField(item.key, e.target.checked)}
                      />
                    </label>
                  ))}
                </div>

                <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                  Monitoring <strong>{copilot.open_positions_monitored ?? 0}</strong> open position(s) ·{" "}
                  <strong>{(copilot.hygiene_actions ?? []).length}</strong> live hygiene recommendation(s)
                </div>
                {(copilot.hygiene_actions ?? []).map((act: any, idx: number) => (
                  <div key={idx} className="cy-card-elevated" style={{ marginTop: 6, fontSize: 11.5, borderColor: "rgba(245,158,11,0.45)" }}>
                    <strong>{act.symbol} · {act.action}:</strong> {act.detail}
                  </div>
                ))}
              </div>

              <div className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                      <Copy size={15} color="#00D5EB" /> Prop-Shield Multi-Account Copier
                    </h3>
                    <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                      Scales lots independently per account&apos;s Drawdown Throttle &amp; skips accounts near prop daily limits.
                    </div>
                  </div>
                  <span className="cy-badge cy-badge-cyan">{(copilot.followers ?? []).length} ACCOUNTS</span>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 80px 90px 90px auto", gap: 6, marginBottom: 10 }}>
                  <input className="cy-input" value={copySymbol} onChange={(e) => setCopySymbol(e.target.value.toUpperCase())} placeholder="XAUUSD" />
                  <select className="cy-select" value={copySide} onChange={(e) => setCopySide(e.target.value as "buy" | "sell")}>
                    <option value="buy">BUY</option>
                    <option value="sell">SELL</option>
                  </select>
                  <input className="cy-input" value={copySl} onChange={(e) => setCopySl(e.target.value)} placeholder="SL" />
                  <input className="cy-input" value={copyTp} onChange={(e) => setCopyTp(e.target.value)} placeholder="TP" />
                  <button type="button" className="cy-btn cy-btn-primary" style={{ padding: "6px 10px", fontSize: 12 }} onClick={previewPropCopy}>
                    Plan
                  </button>
                </div>

                <div style={{ display: "grid", gap: 7 }}>
                  {(copyPlan?.allocations ?? copilot.followers ?? []).map((a: any) => (
                    <div key={a.account_id} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, fontSize: 12 }}>
                      <div>
                        <strong>{a.label}</strong>
                        <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                          {a.reason || `Balance $${Number(a.balance_usd ?? 0).toLocaleString()} · Max Daily DD ${a.max_daily_loss_pct}% · Risk ${a.risk_per_trade_pct}%`}
                        </div>
                      </div>
                      <span
                        className={`cy-badge ${
                          a.status === "SKIPPED_PROP_SHIELD"
                            ? "cy-badge-red"
                            : a.lots
                              ? "cy-badge-green"
                              : "cy-badge-cyan"
                        }`}
                      >
                        {a.status === "SKIPPED_PROP_SHIELD" ? (
                          <><AlertTriangle size={11} /> SKIPPED</>
                        ) : a.lots ? (
                          <><CheckCircle2 size={11} /> {a.lots} lots</>
                        ) : (
                          <><ShieldCheck size={11} /> READY</>
                        )}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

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

          {shield && (
            <div className="cy-card" style={{ marginTop: 16 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: 15.5 }}>Session &amp; Liquidity Auto-De-Risker (London Fix / NY Cut Shield)</h3>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                    {(shield.reasons ?? []).join(" · ")}
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <span className={`cy-badge ${shield.status === "BLOCKED" ? "cy-badge-red" : shield.status === "REDUCED_SIZE" ? "cy-badge-amber" : "cy-badge-green"}`}>
                    {shield.status} · {shield.risk_multiplier}x SIZE
                  </span>
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "5px 10px", fontSize: 12 }}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      const res = await cyrvantaApi.adoptExternalPositions(token, activeWorkspace.id);
                      setMsg(`Adopted ${res.adopted_count} broker position(s); ledger synced.`);
                      await load();
                    }}
                  >
                    Adopt External Positions
                  </button>
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "5px 10px", fontSize: 12 }}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      const res = await cyrvantaApi.syncClosedBrokerTrades(token, activeWorkspace.id);
                      setMsg(`Synced ${res.imported_count} newly closed external broker deal(s).`);
                      await load();
                    }}
                  >
                    Sync Closed Deals
                  </button>
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(195px, 1fr))", gap: 8, marginBottom: 10 }}>
                {[
                  ["enabled", "Auto-De-Risk Size Scaling"],
                  ["scale_london_fix", "Scale London 16:00 Fix"],
                  ["scale_ny_cut", "Scale NY 15:00 Cut"],
                  ["avoid_rollover_window", "Block Rollover (21:50-22:15)"],
                ].map(([field, label]) => (
                  <label key={field} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", cursor: "pointer", fontSize: 12 }}>
                    <span>{label}</span>
                    <input
                      type="checkbox"
                      checked={Boolean(shield.config?.[field])}
                      onChange={async (e) => {
                        if (!token || !activeWorkspace) return;
                        await cyrvantaApi.updateSessionShield(token, activeWorkspace.id, { [field]: e.target.checked });
                        await load();
                      }}
                    />
                  </label>
                ))}
              </div>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                {(shield.upcoming_events ?? []).map((ev: any) => (
                  <span key={ev.event} className="cy-badge cy-badge-cyan">
                    {ev.event}: {ev.minutes_away}m
                  </span>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </AppShell>
  );
}

"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { TradingViewChart } from "@/components/charts/TradingViewChart";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function TradePage() {
  const { token, activeWorkspace } = useAuth();
  const [instruments, setInstruments] = useState<any[]>([]);
  const [symbol, setSymbol] = useState("EURUSD");
  const [orderType, setOrderType] = useState<"market" | "limit" | "stop">("market");
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [slPips, setSlPips] = useState(25);
  const [tpPips, setTpPips] = useState(55);
  const [trailingStop, setTrailingStop] = useState(true);
  const [bars, setBars] = useState<any[]>([]);
  const [tick, setTick] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadMarket = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    const [instRes, barRes] = await Promise.all([
      cyrvantaApi.instruments(token, activeWorkspace.id),
      cyrvantaApi.bars(token, activeWorkspace.id, symbol, "M15", 80),
    ]);
    setInstruments((instRes.instruments ?? []).filter((i: any) => i.broker_available));
    setBars(barRes.bars ?? []);
    setTick(barRes.tick ?? null);
  }, [token, activeWorkspace, symbol]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const sp = new URLSearchParams(window.location.search).get("symbol");
      if (sp) setSymbol(sp.toUpperCase());
    }
  }, []);

  useEffect(() => {
    loadMarket().catch(() => {});
  }, [loadMarket]);

  const computeSlTpPrices = useCallback(() => {
    if (!tick) return null;
    const pipSize = symbol.endsWith("JPY") ? 0.01 : 0.0001;
    const digits = symbol.endsWith("JPY") ? 3 : 5;
    const ref = side === "buy" ? tick.ask : tick.bid;
    const sl = side === "buy" ? ref - slPips * pipSize : ref + slPips * pipSize;
    const tp = side === "buy" ? ref + tpPips * pipSize : ref - tpPips * pipSize;
    return {
      stop_loss: Number(sl.toFixed(digits)),
      take_profit: Number(tp.toFixed(digits)),
    };
  }, [tick, symbol, side, slPips, tpPips]);

  useEffect(() => {
    const prices = computeSlTpPrices();
    if (!token || !activeWorkspace || !prices) return;
    cyrvantaApi
      .previewOrder(token, activeWorkspace.id, {
        symbol,
        side,
        order_type: orderType,
        stop_loss: prices.stop_loss,
        take_profit: prices.take_profit,
        trailing_stop: trailingStop,
      })
      .then(setPreview)
      .catch(() => {});
  }, [token, activeWorkspace, symbol, side, orderType, trailingStop, computeSlTpPrices]);

  async function handleExecute() {
    const prices = computeSlTpPrices();
    if (!token || !activeWorkspace || !prices) return;
    setBusy(true);
    setError(null);
    try {
      const res = await cyrvantaApi.submitOrder(token, activeWorkspace.id, {
        symbol,
        side,
        order_type: orderType,
        stop_loss: prices.stop_loss,
        take_profit: prices.take_profit,
        trailing_stop: trailingStop,
      });
      setResult(res);
    } catch (e: any) {
      setError(e?.message || "Order submission failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell
      title="Trade Execution Panel (DEMO)"
      subtitle="Risk-checked order ticket with TradingView analysis & adaptive $10+ position sizing"
    >
      <div className="cy-grid-dashboard">
        <div className="cy-card">
          <TradingViewChart symbol={symbol} timeframe="M15" bars={bars} height={440} />
        </div>

        <div className="cy-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h3 style={{ margin: 0, fontSize: 16 }}>Risk-Gated Demo Ticket</h3>
            <span className="cy-badge cy-badge-cyan">DEMO ONLY</span>
          </div>

          <div>
            <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Instrument ({instruments.length} Broker-Available Pairs)
            </label>
            <select className="cy-select" value={symbol} onChange={(e) => setSymbol(e.target.value)}>
              {(instruments.length ? instruments : [{ canonical_symbol: "EURUSD", forex_category: "major" }]).map((i: any) => (
                <option key={i.canonical_symbol} value={i.canonical_symbol}>
                  {i.canonical_symbol} ({i.forex_category})
                </option>
              ))}
            </select>
          </div>

          {tick && (
            <div className="cy-card-elevated cy-tabular" style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>Bid: <strong>{tick.bid}</strong></span>
              <span>Ask: <strong>{tick.ask}</strong></span>
              <span style={{ color: "#00D5EB" }}>
                Spread: {((tick.ask - tick.bid) / (symbol.endsWith("JPY") ? 0.01 : 0.0001)).toFixed(1)}p
              </span>
            </div>
          )}

          <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 6 }}>
            {(["market", "limit", "stop"] as const).map((t) => (
              <button
                key={t}
                type="button"
                className={`cy-btn ${orderType === t ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ padding: "7px 8px", fontSize: 12, textTransform: "capitalize" }}
                onClick={() => setOrderType(t)}
              >
                {t}
              </button>
            ))}
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <button
              type="button"
              className={`cy-btn ${side === "buy" ? "cy-btn-buy" : "cy-btn-secondary"}`}
              onClick={() => setSide("buy")}
            >
              ↑ BUY
            </button>
            <button
              type="button"
              className={`cy-btn ${side === "sell" ? "cy-btn-sell" : "cy-btn-secondary"}`}
              onClick={() => setSide("sell")}
            >
              ↓ SELL
            </button>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div>
              <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Stop Loss (Pips)</label>
              <input className="cy-input" type="number" min={5} max={200} value={slPips} onChange={(e) => setSlPips(Number(e.target.value))} />
            </div>
            <div>
              <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Take Profit (Pips)</label>
              <input className="cy-input" type="number" min={10} max={500} value={tpPips} onChange={(e) => setTpPips(Number(e.target.value))} />
            </div>
          </div>

          <label style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 13 }}>
            <span>Enable Trailing Stop</span>
            <input type="checkbox" checked={trailingStop} onChange={(e) => setTrailingStop(e.target.checked)} />
          </label>

          {/* Mandatory Risk Engine Pre-Trade Preview */}
          {preview && (
            <div className="cy-card-elevated cy-tabular" style={{ fontSize: 12.5, display: "grid", gap: 5 }}>
              <div style={{ fontWeight: 700, color: "#00D5EB" }}>Risk Engine Pre-Trade Sizing Preview</div>
              <div>
                Auto Size: <strong>{preview.recommended_lots}</strong> lots ({preview.recommended_units} units ·{" "}
                <em>{preview.effective_lot_mode}</em> mode)
              </div>
              <div>
                Est. Risk: <strong>${preview.estimated_risk_usd}</strong> ({preview.estimated_risk_pct}% of $
                {preview.equity_usd}) · R:R <strong>{preview.risk_reward_ratio}:1</strong>
              </div>
              {preview.guidance && <div style={{ color: "#FCD34D", fontSize: 11.5 }}>{preview.guidance}</div>}
              {preview.active_blackout_events?.length > 0 && (
                <div style={{ color: "#FCA5A5", fontSize: 11.5 }}>
                  Blackout active: {preview.active_blackout_events.join(", ")}
                </div>
              )}
            </div>
          )}

          {error && (
            <div style={{ color: "#FCA5A5", fontSize: 12.5, padding: 8, borderRadius: 8, background: "rgba(239,68,68,0.16)" }}>
              {error}
            </div>
          )}

          <button
            type="button"
            className={`cy-btn ${side === "buy" ? "cy-btn-buy" : "cy-btn-sell"}`}
            disabled={busy}
            onClick={handleExecute}
          >
            {busy ? "Validating via Risk Engine..." : `Submit Risk-Checked DEMO ${side.toUpperCase()} Order`}
          </button>

          {result && (
            <div
              className="cy-card-elevated"
              style={{
                borderColor: result.risk_approval?.approved ? "#22C55E" : "#EF4444",
                fontSize: 12,
              }}
            >
              <div style={{ fontWeight: 700, marginBottom: 4 }}>
                {result.risk_approval?.approved ? "✓ Risk Approved & Executed (DEMO)" : "✕ Rejected by Risk Engine"}
              </div>
              <div>Status: {result.execution?.status} · Lots: {result.execution?.filled_lots} · Audit ID: {result.audit_id?.slice(0, 8)}</div>
              {result.risk_approval?.rejection_reasons?.length > 0 && (
                <div style={{ color: "#FCA5A5", marginTop: 4 }}>
                  {result.risk_approval.rejection_reasons.join(" | ")}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}

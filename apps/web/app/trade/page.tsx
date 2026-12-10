"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Bell, Calculator, Trash2, RefreshCw, ShieldAlert, ArrowLeftRight, Zap } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { useToast } from "@/components/common/ToastProvider";

const TradingViewChart = dynamic(
  () => import("@/components/charts/TradingViewChart").then((m) => m.TradingViewChart),
  { ssr: false, loading: () => <CyrvantaLoader compact label="Loading TradingView feed..." /> },
);
const ExecutionOverlayChart = dynamic(
  () => import("@/components/charts/ExecutionOverlayChart").then((m) => m.ExecutionOverlayChart),
  { ssr: false, loading: () => <CyrvantaLoader compact label="Loading Execution Overlay..." /> },
);
const TapToTradeModal = dynamic(
  () => import("@/components/trade/TapToTradeModal").then((m) => m.TapToTradeModal),
  { ssr: false },
);
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";
import { useUrlParam } from "@/hooks/useUrlParam";
import { useWorkspaceStream } from "@/hooks/useWorkspaceStream";

export default function TradePage() {
  const { token, activeWorkspace } = useAuth();
  const toast = useToast();
  const [symbol, setSymbol] = useUrlParam<string>("symbol", "EURUSD");
  const [timeframe, setTimeframe] = useState<string>("M15");
  const [chartMode, setChartMode] = useState<"overlay" | "tradingview">("overlay");
  const [pairSearch, setPairSearch] = useState("");
  const [catFilter, setCatFilter] = useState<string>("all");
  const [tapModalOpen, setTapModalOpen] = useState(false);
  const [tapInitialInput, setTapInitialInput] = useState("");
  const stream = useWorkspaceStream(token, activeWorkspace?.id ?? null, [symbol]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const tapParam = new URLSearchParams(window.location.search).get("tap");
    if (tapParam) {
      setTapInitialInput(tapParam);
      setTapModalOpen(true);
    }
  }, []);
  const [instruments, setInstruments] = useState<any[]>([]);
  const [orderType, setOrderType] = useState<"market" | "limit" | "stop">("market");
  const [entryTriggerPrice, setEntryTriggerPrice] = useState<string>("");
  const [pendingOrders, setPendingOrders] = useState<any[]>([]);
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [slPips, setSlPips] = useState(25);
  const [tpPips, setTpPips] = useState(55);
  const [trailingStop, setTrailingStop] = useState(true);
  const [bars, setBars] = useState<any[]>([]);
  const [tick, setTick] = useState<any>(null);
  const [quoteSource, setQuoteSource] = useState<string>("simulated_demo");
  const [loadingMarket, setLoadingMarket] = useState(true);
  const [preview, setPreview] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Devil's Advocate Pre-Trade Challenge & VPIN Microstructure Slicer
  const [daReport, setDaReport] = useState<any>(null);
  const [daBusy, setDaBusy] = useState(false);
  const [micro, setMicro] = useState<any>(null);

  // Price Alerts, Position Calculator & Live FX Converter (Frankfurter / ExchangeRate-API)
  const [alerts, setAlerts] = useState<any[]>([]);
  const [alertCond, setAlertCond] = useState<"price_above" | "price_below" | "spread_above">("price_above");
  const [alertThreshold, setAlertThreshold] = useState("");
  const [alertNote, setAlertNote] = useState("");
  const [calcEquity, setCalcEquity] = useState(100);
  const [calcRiskPct, setCalcRiskPct] = useState(1.0);
  const [calcRes, setCalcRes] = useState<any>(null);

  const [fxAmount, setFxAmount] = useState(100);
  const [fxFrom, setFxFrom] = useState("USD");
  const [fxTo, setFxTo] = useState("EUR");
  const [fxRes, setFxRes] = useState<any>(null);
  const [fxBusy, setFxBusy] = useState(false);

  const loadMarket = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoadingMarket(true);
    try {
      const [instRes, barRes, alertRes, liveQ, pendRes] = await Promise.all([
        cyrvantaApi.instruments(token, activeWorkspace.id),
        cyrvantaApi.bars(token, activeWorkspace.id, symbol, timeframe, 120),
        cyrvantaApi.listAlerts(token, activeWorkspace.id),
        cyrvantaApi.liveQuoteFailover(token, activeWorkspace.id, symbol).catch(() => null),
        cyrvantaApi.pendingOrders(token, activeWorkspace.id).catch(() => ({ pending_orders: [] })),
      ]);
      setInstruments((instRes.instruments ?? []).filter((i: any) => i.broker_available));
      setBars(barRes.bars ?? []);
      setTick(liveQ?.tick ?? barRes.tick ?? null);
      setQuoteSource(liveQ?.provider ?? "simulated_demo");
      setAlerts(alertRes.alerts ?? []);
      setPendingOrders(pendRes?.pending_orders ?? []);
    } finally {
      setLoadingMarket(false);
    }
  }, [token, activeWorkspace, symbol, timeframe]);

  useEffect(() => {
    loadMarket().catch(() => {});
  }, [loadMarket]);

  const liveTick = stream.ticks[symbol.toUpperCase()] ?? tick;
  const liveTickRef = useRef<any>(null);
  liveTickRef.current = liveTick;

  const computeSlTpPrices = useCallback(() => {
    const t = liveTickRef.current;
    if (!t) return null;
    const pipSize =
      Number(t.pip_size) > 0
        ? Number(t.pip_size)
        : symbol.endsWith("JPY")
          ? 0.01
          : 0.0001;
    const digits = pipSize >= 1 ? 2 : pipSize >= 0.1 ? 2 : pipSize >= 0.01 ? 3 : 5;
    const ref = side === "buy" ? t.ask : t.bid;
    const sl = side === "buy" ? ref - slPips * pipSize : ref + slPips * pipSize;
    const tp = side === "buy" ? ref + tpPips * pipSize : ref - tpPips * pipSize;
    return {
      stop_loss: Number(sl.toFixed(digits)),
      take_profit: Number(tp.toFixed(digits)),
      pip_size: pipSize,
    };
  }, [symbol, side, slPips, tpPips]);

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
      .then((res) => {
        setPreview(res);
        cyrvantaApi
          .executionMicrostructure(token, activeWorkspace.id, symbol, Number(res?.recommended_lots || 0.05), side)
          .then(setMicro)
          .catch(() => {});
      })
      .catch(() => {});
  }, [token, activeWorkspace?.id, symbol, side, orderType, trailingStop, slPips, tpPips, tick, computeSlTpPrices]);

  async function runDevilsAdvocate() {
    const prices = computeSlTpPrices();
    if (!token || !activeWorkspace || !prices) return;
    setDaBusy(true);
    try {
      const res = await cyrvantaApi.devilsAdvocate(token, activeWorkspace.id, {
        symbol,
        side,
        stop_loss: prices.stop_loss,
        take_profit: prices.take_profit,
      });
      setDaReport(res);
    } finally {
      setDaBusy(false);
    }
  }

  async function executeOrderForSide(targetSide: "buy" | "sell") {
    if (!liveTick || !token || !activeWorkspace) return;
    const pipSize =
      Number(liveTick.pip_size) > 0
        ? Number(liveTick.pip_size)
        : symbol.endsWith("JPY")
          ? 0.01
          : 0.0001;
    const digits = pipSize >= 1 ? 2 : pipSize >= 0.1 ? 2 : pipSize >= 0.01 ? 3 : 5;
    const customEntry = Number(entryTriggerPrice);
    const ref =
      orderType !== "market" && customEntry > 0
        ? customEntry
        : targetSide === "buy"
          ? liveTick.ask
          : liveTick.bid;
    const sl = Number((targetSide === "buy" ? ref - slPips * pipSize : ref + slPips * pipSize).toFixed(digits));
    const tp = Number((targetSide === "buy" ? ref + tpPips * pipSize : ref - tpPips * pipSize).toFixed(digits));
    setSide(targetSide);
    setBusy(true);
    setError(null);
    try {
      const res = await cyrvantaApi.submitOrder(token, activeWorkspace.id, {
        symbol,
        side: targetSide,
        order_type: orderType,
        requested_price: orderType !== "market" && customEntry > 0 ? customEntry : undefined,
        stop_loss: sl,
        take_profit: tp,
        trailing_stop: trailingStop,
      });
      setResult(res);
      if (res.risk_approval?.approved) {
        const isPending = res.execution?.status === "pending";
        toast.success(
          isPending
            ? `${targetSide.toUpperCase()} ${orderType.toUpperCase()} resting @ ${res.execution?.requested_price ?? ref} (${res.execution?.requested_lots ?? 0} lots)`
            : `${targetSide.toUpperCase()} ${symbol} filled (${res.execution?.filled_lots ?? 0} lots @ ${res.execution?.fill_price ?? ref})`,
          isPending ? "Pending Order Placed" : "Order Executed",
        );
        await loadMarket();
      } else {
        const reasons = (res.risk_approval?.rejection_reasons ?? []).join(" | ") || "Blocked by server-side Risk Engine.";
        setError(reasons);
        toast.notApplied(reasons, "Risk Rule Rejected Order");
      }
    } catch (e: any) {
      setError(e?.message || "Order submission failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleExecute() {
    await executeOrderForSide(side);
  }

  const filteredInstruments = React.useMemo(() => {
    const q = pairSearch.trim().toLowerCase();
    return instruments.filter((i: any) => {
      const cat = i.asset_class === "forex" ? i.forex_category : i.asset_class;
      if (catFilter !== "all" && cat !== catFilter) return false;
      if (q && !String(i.canonical_symbol).toLowerCase().includes(q)) return false;
      return true;
    });
  }, [instruments, pairSearch, catFilter]);

  return (
    <AppShell
      title="Trade Execution, Devil's Advocate & FX Converter"
      subtitle="Risk-gated order ticket, pre-trade counter-arguments, $10+ calculator & keyless Frankfurter/ExchangeRate FX converter"
    >
      <div className="cy-grid-dashboard">
        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10, flexWrap: "wrap", gap: 8 }}>
            <div style={{ display: "flex", gap: 6 }}>
              <button
                type="button"
                className={`cy-btn ${chartMode === "overlay" ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ padding: "5px 10px", fontSize: 12 }}
                onClick={() => setChartMode("overlay")}
              >
                Live Execution Overlay (SL/TP/Positions)
              </button>
              <button
                type="button"
                className={`cy-btn ${chartMode === "tradingview" ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ padding: "5px 10px", fontSize: 12 }}
                onClick={() => setChartMode("tradingview")}
              >
                TradingView Chart
              </button>
            </div>
            <span className={`cy-badge ${stream.connected ? "cy-badge-green" : "cy-badge-neutral"}`} style={{ fontSize: 10.5 }}>
              {stream.connected ? "WS LIVE TICKS" : "REST SNAPSHOT"}
            </span>
          </div>
          {loadingMarket && bars.length === 0 ? (
            <CyrvantaLoader label={`Fetching live ${symbol} ${timeframe} candles & multi-provider failover quote...`} />
          ) : chartMode === "overlay" ? (
            <ExecutionOverlayChart
              symbol={symbol}
              bars={bars}
              livePrice={liveTick ? (side === "buy" ? liveTick.ask : liveTick.bid) : null}
              proposedSide={side}
              proposedSl={computeSlTpPrices()?.stop_loss ?? null}
              proposedTp={computeSlTpPrices()?.take_profit ?? null}
              openPositions={stream.openPositions}
              height={420}
            />
          ) : (
            <TradingViewChart
              symbol={symbol}
              timeframe={timeframe}
              bars={bars}
              height={480}
              onSymbolSelect={setSymbol}
              onTimeframeChange={setTimeframe}
            />
          )}

          {/* Chart-Linked Quick Execution & Scalp Preset Bar */}
          <div
            style={{
              marginTop: 10,
              paddingTop: 10,
              borderTop: "1px solid var(--cy-border-subtle)",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 8,
            }}
          >
            <div style={{ display: "flex", gap: 5, flexWrap: "wrap", alignItems: "center" }}>
              <span style={{ fontSize: 11, color: "var(--cy-text-secondary)", marginRight: 2 }}>Presets:</span>
              {[
                { label: "Scalp 8/16p", sl: 8, tp: 16 },
                { label: "Fast 12/24p", sl: 12, tp: 24 },
                { label: "Intraday 25/55p", sl: 25, tp: 55 },
                { label: "Swing 50/120p", sl: 50, tp: 120 },
              ].map((p) => (
                <button
                  key={p.label}
                  type="button"
                  className={`cy-btn ${slPips === p.sl && tpPips === p.tp ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ padding: "4px 8px", fontSize: 11 }}
                  onClick={() => {
                    setSlPips(p.sl);
                    setTpPips(p.tp);
                  }}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <button
                type="button"
                disabled={busy || !liveTick}
                className="cy-btn cy-btn-buy"
                style={{ padding: "6px 12px", fontSize: 12 }}
                onClick={() => executeOrderForSide("buy")}
              >
                Instant BUY {symbol}
              </button>
              <button
                type="button"
                disabled={busy || !liveTick}
                className="cy-btn cy-btn-sell"
                style={{ padding: "6px 12px", fontSize: 12 }}
                onClick={() => executeOrderForSide("sell")}
              >
                Instant SELL {symbol}
              </button>
            </div>
          </div>
        </div>

        <div className="cy-card" style={{ display: "flex", flexDirection: "column", gap: 11 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6 }}>
            <h3 style={{ margin: 0, fontSize: 15.5 }}>Risk-Gated Demo Ticket</h3>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ padding: "4px 9px", fontSize: 11.5 }}
                onClick={() => setTapModalOpen(true)}
              >
                <Zap size={12} color="#00D5EB" /> Tap-to-Trade
              </button>
              <span className="cy-badge cy-badge-cyan">Feed: {quoteSource}</span>
            </div>
          </div>
          <TapToTradeModal
            open={tapModalOpen}
            onClose={() => setTapModalOpen(false)}
            initialInput={tapInitialInput}
          />

          <div>
            <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Instrument ({filteredInstruments.length}/{instruments.length} Broker-Available)
            </label>
            <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
              <input
                className="cy-input"
                style={{ padding: "6px 9px", fontSize: 12 }}
                placeholder="Search e.g. XAUUSD, US100, BTC..."
                value={pairSearch}
                onChange={(e) => setPairSearch(e.target.value)}
              />
              <select
                className="cy-select"
                style={{ width: 120, padding: "6px 7px", fontSize: 11.5 }}
                value={catFilter}
                onChange={(e) => setCatFilter(e.target.value)}
              >
                <option value="all">All Assets</option>
                <option value="major">FX Majors</option>
                <option value="minor">FX Crosses</option>
                <option value="exotic">FX Exotics</option>
                <option value="commodities">Metals / Oil</option>
                <option value="indices">Indices</option>
                <option value="digital_assets">Crypto</option>
              </select>
            </div>
            <select className="cy-select" value={symbol} onChange={(e) => setSymbol(e.target.value)}>
              {(filteredInstruments.length ? filteredInstruments : [{ canonical_symbol: symbol, forex_category: "major" }]).map((i: any) => (
                <option key={i.canonical_symbol} value={i.canonical_symbol}>
                  {i.canonical_symbol} ({i.asset_class && i.asset_class !== "forex" ? i.asset_class : i.forex_category})
                </option>
              ))}
            </select>
          </div>

          {liveTick && (
            <div className="cy-card-elevated cy-tabular" style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>Bid: <strong>{liveTick.bid}</strong></span>
              <span>Ask: <strong>{liveTick.ask}</strong></span>
              <span style={{ color: "#00D5EB" }}>
                Spread:{" "}
                {(
                  (liveTick.ask - liveTick.bid) /
                  (Number(liveTick.pip_size) > 0 ? Number(liveTick.pip_size) : symbol.endsWith("JPY") ? 0.01 : 0.0001)
                ).toFixed(1)}
                p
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

          {orderType !== "market" && (
            <div>
              <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                {orderType.toUpperCase()} Entry Trigger Price
              </label>
              <input
                className="cy-input cy-tabular"
                type="number"
                step="any"
                placeholder={liveTick ? String(side === "buy" ? liveTick.ask : liveTick.bid) : "1.0850"}
                value={entryTriggerPrice}
                onChange={(e) => setEntryTriggerPrice(e.target.value)}
              />
            </div>
          )}

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <button type="button" className={`cy-btn ${side === "buy" ? "cy-btn-buy" : "cy-btn-secondary"}`} onClick={() => setSide("buy")}>
              ↑ BUY
            </button>
            <button type="button" className={`cy-btn ${side === "sell" ? "cy-btn-sell" : "cy-btn-secondary"}`} onClick={() => setSide("sell")}>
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

          {preview && (
            <div className="cy-card-elevated cy-tabular" style={{ fontSize: 12.5, display: "grid", gap: 4 }}>
              <div style={{ fontWeight: 700, color: "#00D5EB" }}>Risk Engine Pre-Trade Sizing Preview</div>
              <div>
                Auto Size: <strong>{preview.recommended_lots}</strong> lots ({preview.recommended_units} units ·{" "}
                <em>{preview.effective_lot_mode}</em>)
              </div>
              <div>
                Est. Risk: <strong>${preview.estimated_risk_usd}</strong> ({preview.estimated_risk_pct}% of $
                {preview.equity_usd}) · R:R <strong>{preview.risk_reward_ratio}:1</strong>
              </div>
            </div>
          )}

          {micro && (
            <div className="cy-card-elevated cy-tabular" style={{ fontSize: 12, display: "grid", gap: 5, borderColor: micro.toxicity_regime === "TOXIC_FLOW_ALERT" ? "rgba(239,68,68,0.5)" : "rgba(0,213,235,0.32)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <span style={{ fontWeight: 700, color: "#00D5EB" }}>VPIN Toxicity &amp; Execution Slicer</span>
                <span
                  className={`cy-badge ${
                    micro.toxicity_regime === "TOXIC_FLOW_ALERT"
                      ? "cy-badge-red"
                      : micro.toxicity_regime === "ELEVATED_TOXICITY"
                        ? "cy-badge-amber"
                        : "cy-badge-green"
                  }`}
                >
                  VPIN {micro.vpin_score}/100 · {String(micro.recommended_style || "").replaceAll("_", " ")}
                </span>
              </div>
              <div style={{ color: "var(--cy-text-secondary)", lineHeight: 1.45 }}>
                {micro.guidance}
              </div>
              <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 11.5, color: "#CBD5E1" }}>
                <span>Spread z: <strong>{micro.spread_shock_zscore >= 0 ? "+" : ""}{micro.spread_shock_zscore}</strong></span>
                <span>Vol Ratio: <strong>{micro.volatility_expansion_ratio}x</strong></span>
                <span>Slices: <strong>{(micro.slices ?? []).length}</strong></span>
              </div>
            </div>
          )}

          {/* Devil's Advocate Pre-Trade Challenge */}
          <button type="button" className="cy-btn cy-btn-secondary" disabled={daBusy} onClick={runDevilsAdvocate}>
            <ShieldAlert size={14} color="#F59E0B" />{" "}
            {daBusy ? "Challenging Trade Assumptions..." : "Run Devil's Advocate Pre-Trade Challenge"}
          </button>

          {daReport && (
            <div className="cy-card-elevated" style={{ borderColor: "rgba(245,158,11,0.45)", fontSize: 12, display: "grid", gap: 6 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong style={{ color: "#FBBF24" }}>Devil&apos;s Advocate Counter-Arguments</strong>
                <span className={`cy-badge ${daReport.report.risk_friction_level === "high" ? "cy-badge-red" : daReport.report.risk_friction_level === "moderate" ? "cy-badge-amber" : "cy-badge-green"}`}>
                  Friction: {daReport.report.risk_friction_level}
                </span>
              </div>
              {(daReport.report.counter_arguments ?? []).map((arg: any, i: number) => (
                <div key={i} style={{ padding: "5px 0", borderTop: "1px solid rgba(30,58,95,0.45)" }}>
                  <strong style={{ color: arg.severity === "high" ? "#FCA5A5" : "#E2E8F0" }}>
                    [{arg.severity.toUpperCase()}] {arg.headline}
                  </strong>
                  <div style={{ color: "var(--cy-text-secondary)", marginTop: 2 }}>{arg.evidence}</div>
                </div>
              ))}
              {(daReport.custom_guardrail_blocks?.length ?? 0) > 0 && (
                <div style={{ color: "#FCA5A5", fontWeight: 700 }}>
                  Guardrail Block: {daReport.custom_guardrail_blocks.join(" | ")}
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
            {busy ? "Evaluating 20 Risk Rules & Guardrails..." : `Submit Risk-Checked DEMO ${side.toUpperCase()} Order`}
          </button>

          {result && (
            <div className="cy-card-elevated" style={{ borderColor: result.risk_approval?.approved ? "#22C55E" : "#EF4444", fontSize: 12 }}>
              <div style={{ fontWeight: 700, marginBottom: 4 }}>
                {result.risk_approval?.approved ? "✓ Risk Approved, Executed & Hash-Chained (DEMO)" : "✕ Rejected by Risk Engine"}
              </div>
              <div>
                Status: {result.execution?.status} · Lots: {result.execution?.filled_lots} · Audit: {result.audit_id?.slice(0, 8)}
              </div>
              {result.passport_entry_hash && (
                <div style={{ fontSize: 11, color: "#00D5EB", marginTop: 3 }}>
                  SHA-256 Passport Link: <code>{result.passport_entry_hash.slice(0, 18)}…</code>
                </div>
              )}
            </div>
          )}

          {pendingOrders.length > 0 && (
            <div className="cy-card-elevated" style={{ fontSize: 12, display: "grid", gap: 6 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong style={{ color: "#00D5EB" }}>Resting Limit/Stop Orders ({pendingOrders.length})</strong>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    const c = await cyrvantaApi.cancelPendingOrders(token, activeWorkspace.id);
                    toast.success(`Cancelled ${c.cancelled_count} pending order(s).`);
                    await loadMarket();
                  }}
                >
                  Cancel All
                </button>
              </div>
              {pendingOrders.map((po: any) => (
                <div key={po.client_order_id} className="cy-tabular" style={{ display: "flex", justifyContent: "space-between" }}>
                  <span>{po.symbol} {String(po.side).toUpperCase()} {String(po.order_type).toUpperCase()}</span>
                  <strong>@ {po.requested_price} ({po.approved_lots}L)</strong>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Bottom Row: Adaptive $10+ Calculator + Keyless FX Converter + Price Alerts (NO Nested Scroll Traps!) */}
      <div className="cy-grid-3" style={{ marginTop: 16 }}>
        <div className="cy-card">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
            <h3 style={{ margin: 0, fontSize: 14.5, display: "flex", alignItems: "center", gap: 6 }}>
              <Calculator size={15} color="#00D5EB" /> $10+ Pip & Size Calc
            </h3>
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              style={{ padding: "5px 10px", fontSize: 12 }}
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                setCalcRes(
                  await cyrvantaApi.workspaceCalculatePosition(token, activeWorkspace.id, {
                    symbol,
                    equity_usd: Math.max(10, calcEquity),
                    risk_pct: calcRiskPct,
                    stop_loss_pips: slPips,
                    take_profit_pips: tpPips,
                    account_lot_mode: "mini",
                    adaptive_micro_sizing: true,
                  }),
                );
              }}
            >
              Calculate
            </button>
          </div>
          <div className="cy-grid-2" style={{ gap: 8, marginBottom: 10 }}>
            <div>
              <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Equity ($10+)</label>
              <input className="cy-input cy-tabular" type="number" min={10} value={calcEquity} onChange={(e) => setCalcEquity(Number(e.target.value))} />
            </div>
            <div>
              <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Risk %</label>
              <input className="cy-input cy-tabular" type="number" step="0.25" min={0.25} max={5} value={calcRiskPct} onChange={(e) => setCalcRiskPct(Number(e.target.value))} />
            </div>
          </div>
          {calcRes ? (
            <div className="cy-card-elevated cy-tabular" style={{ fontSize: 12, display: "grid", gap: 4 }}>
              <div>Size: <strong style={{ color: "#00D5EB" }}>{calcRes.recommended_lots} lots</strong> ({calcRes.recommended_units} units · {calcRes.effective_lot_mode})</div>
              <div>Pip Value: <strong>${calcRes.pip_value_usd}</strong> · Risk: <strong style={{ color: "#4ADE80" }}>${calcRes.estimated_risk_usd}</strong></div>
              <div>Reward: <strong>${calcRes.estimated_reward_usd}</strong> · Margin: <strong>${calcRes.required_margin_usd}</strong></div>
            </div>
          ) : (
            <p style={{ margin: 0, fontSize: 12, color: "var(--cy-text-secondary)" }}>
              Uses live {symbol} quotes + ticket SL/TP ({slPips}p / {tpPips}p).
            </p>
          )}
        </div>

        {/* Keyless FX Currency Converter (Frankfurter -> ExchangeRate-API Failover) */}
        <div className="cy-card">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
            <h3 style={{ margin: 0, fontSize: 14.5, display: "flex", alignItems: "center", gap: 6 }}>
              <ArrowLeftRight size={15} color="#00D5EB" /> Live FX Converter
            </h3>
            <span className="cy-badge cy-badge-green">Frankfurter / ER-API</span>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 0.8fr 0.8fr", gap: 6, marginBottom: 10 }}>
            <input className="cy-input cy-tabular" type="number" min={1} value={fxAmount} onChange={(e) => setFxAmount(Number(e.target.value))} />
            <select className="cy-select" value={fxFrom} onChange={(e) => setFxFrom(e.target.value)}>
              {["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "KES", "ZAR"].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <select className="cy-select" value={fxTo} onChange={(e) => setFxTo(e.target.value)}>
              {["EUR", "USD", "GBP", "JPY", "CHF", "CAD", "AUD", "KES", "ZAR"].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <button
            type="button"
            className="cy-btn cy-btn-secondary"
            style={{ width: "100%", marginBottom: 10, padding: "7px 10px", fontSize: 12 }}
            disabled={fxBusy}
            onClick={async () => {
              setFxBusy(true);
              try {
                setFxRes(await cyrvantaApi.fxConvert(Math.max(1, fxAmount), fxFrom, fxTo));
              } finally {
                setFxBusy(false);
              }
            }}
          >
            {fxBusy ? "Querying Frankfurter / ExchangeRate-API..." : `Convert ${fxAmount} ${fxFrom} → ${fxTo}`}
          </button>
          {fxRes && (
            <div className="cy-card-elevated cy-tabular" style={{ fontSize: 12.5 }}>
              <div style={{ fontSize: 16, fontWeight: 800, color: "#4ADE80" }}>
                {fxRes.converted_amount.toLocaleString()} {fxRes.to_currency}
              </div>
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)", marginTop: 3 }}>
                Rate: {fxRes.rate} · Source: <strong>{fxRes.provider}</strong> ({fxRes.is_live ? "Live" : "Offline Ref"})
              </div>
            </div>
          )}
        </div>

        {/* Price & Spread Condition Alerts (Natural flow — zero nested scroll trap) */}
        <div className="cy-card">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10 }}>
            <h3 style={{ margin: 0, fontSize: 14.5, display: "flex", alignItems: "center", gap: 6 }}>
              <Bell size={15} color="#F59E0B" /> Price Alerts ({alerts.length})
            </h3>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "5px 9px", fontSize: 11.5 }}
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                await cyrvantaApi.evaluateAlerts(token, activeWorkspace.id);
                toast.info("Evaluated armed price & spread alerts against live feed.");
                await loadMarket();
              }}
            >
              <RefreshCw size={12} /> Check
            </button>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 0.9fr auto", gap: 6, marginBottom: 8 }}>
            <select className="cy-select" style={{ padding: "6px 7px", fontSize: 12 }} value={alertCond} onChange={(e) => setAlertCond(e.target.value as any)}>
              <option value="price_above">Price ≥</option>
              <option value="price_below">Price ≤</option>
              <option value="spread_above">Spread ≥</option>
            </select>
            <input
              className="cy-input cy-tabular"
              style={{ padding: "6px 7px", fontSize: 12 }}
              aria-label="Alert threshold price"
              placeholder={
                tick && typeof tick.bid === "number" && typeof tick.ask === "number"
                  ? ((tick.bid + tick.ask) / 2).toFixed(symbol.endsWith("JPY") ? 3 : 5)
                  : "1.0900"
              }
              value={alertThreshold}
              onChange={(e) => setAlertThreshold(e.target.value)}
            />
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              style={{ padding: "6px 9px", fontSize: 12 }}
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                const fallbackMid =
                  tick && typeof tick.bid === "number" && typeof tick.ask === "number"
                    ? Number(((tick.bid + tick.ask) / 2).toFixed(symbol.endsWith("JPY") ? 3 : 5))
                    : 1.09;
                await cyrvantaApi.createAlert(token, activeWorkspace.id, {
                  symbol,
                  condition: alertCond,
                  threshold: Number(alertThreshold) || fallbackMid,
                  note: alertNote,
                });
                toast.success(`Price alert armed on ${symbol}.`, "Alert Created");
                setAlertThreshold("");
                setAlertNote("");
                await loadMarket();
              }}
            >
              Add
            </button>
          </div>
          <div style={{ display: "grid", gap: 6 }}>
            {alerts.slice(0, 6).map((a) => (
              <div key={a.alert_id} className="cy-card-elevated cy-tabular" style={{ padding: "6px 8px", display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 11.5 }}>
                <span><strong>{a.symbol}</strong> {a.condition.replace("_", " ")} <strong>{a.threshold}</strong></span>
                <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                  <span className={`cy-badge ${a.triggered ? "cy-badge-green" : "cy-badge-amber"}`}>
                    {a.triggered ? "HIT" : "ARMED"}
                  </span>
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "3px 5px" }}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      await cyrvantaApi.deleteAlert(token, activeWorkspace.id, a.alert_id);
                      await loadMarket();
                    }}
                  >
                    <Trash2 size={11} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </AppShell>
  );
}

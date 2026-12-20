"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, Zap, TrendingUp, TrendingDown, AlertTriangle, Sparkles } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaCardSkeleton, CyrvantaTableSkeleton } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

const SPIKE_SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "US100", "BTCUSD", "GBPJPY", "USDCAD"];
const SPIKE_TFS = ["M1", "M5", "M15", "M30", "H1"];

export default function NewsPage() {
  const { token, activeWorkspace } = useAuth();
  const [currency, setCurrency] = useState("");
  const [spikeSymbol, setSpikeSymbol] = useState("EURUSD");
  const [spikeTf, setSpikeTf] = useState("M15");
  const [data, setData] = useState<any>(null);
  const [spikeData, setSpikeData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [spikeLoading, setSpikeLoading] = useState(false);

  // Any-News Custom Catalyst Analyzer state
  const [customHeadline, setCustomHeadline] = useState("");
  const [customCcy, setCustomCcy] = useState("USD");
  const [customActual, setCustomActual] = useState("");
  const [customConsensus, setCustomConsensus] = useState("");
  const [customImpact, setCustomImpact] = useState<"high" | "medium" | "low">("high");
  const [customBusy, setCustomBusy] = useState(false);

  const loadSpike = useCallback(
    async (sym: string, tf: string) => {
      if (!token || !activeWorkspace) return;
      setSpikeLoading(true);
      try {
        const res = await cyrvantaApi.newsSpikeAnalysis(token, activeWorkspace.id, sym, true, tf);
        setSpikeData(res);
      } catch {
        // non-blocking
      } finally {
        setSpikeLoading(false);
      }
    },
    [token, activeWorkspace],
  );

  async function runCustomNewsAnalyze(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !activeWorkspace || !customHeadline.trim()) return;
    setCustomBusy(true);
    try {
      const res = await cyrvantaApi.newsSpikeAnalyzeCustom(token, activeWorkspace.id, {
        symbol: spikeSymbol,
        headline: customHeadline.trim(),
        currency: customCcy,
        actual: customActual.trim() || undefined,
        consensus: customConsensus.trim() || undefined,
        impact: customImpact,
        timeframe: spikeTf,
        include_radar: true,
      });
      setSpikeData({
        ...res,
        multi_pair_radar: res.affected_instruments_ranking ?? [],
      });
    } finally {
      setCustomBusy(false);
    }
  }

  useEffect(() => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    cyrvantaApi
      .news(token, activeWorkspace.id, currency || undefined)
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [token, activeWorkspace, currency]);

  useEffect(() => {
    loadSpike(spikeSymbol, spikeTf).catch(() => {});
  }, [loadSpike, spikeSymbol, spikeTf]);

  const badgeFor = (v: string) =>
    v === "verified_official"
      ? "cy-badge-green"
      : v === "editorial_report"
        ? "cy-badge-cyan"
        : "cy-badge-amber";

  const verdictBadge = (v: string) => {
    if (v === "BUY") return "cy-badge-green";
    if (v === "SELL") return "cy-badge-red";
    if (v === "WAIT_FADE_RISK") return "cy-badge-amber";
    return "cy-badge-cyan";
  };

  const analysis = spikeData?.analysis;
  const fs = analysis?.first_spike;
  const plan = analysis?.trade_plan;

  return (
    <AppShell
      title="News Intelligence & First-Spike Desk"
      subtitle="Post-news first-spike Buy/Sell engine for any news catalyst paired with calendar surprises & live FX wire"
    >
      {/* News First-Spike Reaction & Buy/Sell Prediction Panel */}
      <div className="cy-card cy-animate-in" style={{ marginBottom: 18, borderColor: "rgba(0,213,235,0.42)" }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 10,
            marginBottom: 12,
          }}
        >
          <div>
            <h3 style={{ margin: 0, fontSize: 16, display: "flex", alignItems: "center", gap: 7 }}>
              <Zap size={16} color="#00D5EB" /> News First-Spike Reaction &amp; Scalping Readiness Predictor
            </h3>
            <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
              Scores the first post-news impulse candle (body conviction, rejection wicks, ATR expansion, spread shock,
              fade vs continuation probability) for ANY scheduled release or breaking headline.
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <select
              className="cy-select"
              style={{ width: 125, padding: "6px 10px", fontSize: 12.5 }}
              value={spikeSymbol}
              onChange={(e) => setSpikeSymbol(e.target.value)}
            >
              {SPIKE_SYMBOLS.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              className="cy-select"
              style={{ width: 85, padding: "6px 10px", fontSize: 12.5 }}
              value={spikeTf}
              onChange={(e) => setSpikeTf(e.target.value)}
            >
              {SPIKE_TFS.map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "6px 10px", fontSize: 12 }}
              disabled={spikeLoading}
              onClick={() => loadSpike(spikeSymbol, spikeTf)}
            >
              <RefreshCw size={13} /> {spikeLoading ? "Analyzing..." : "Re-Scan Spike"}
            </button>
          </div>
        </div>

        {/* Custom / Any-News Spike Analyzer Input */}
        <form
          onSubmit={runCustomNewsAnalyze}
          className="cy-card-elevated"
          style={{ marginBottom: 14, display: "grid", gap: 10 }}
        >
          <div style={{ fontSize: 12, fontWeight: 700, color: "#00D5EB", display: "flex", alignItems: "center", gap: 6 }}>
            <Sparkles size={13} /> Analyze Any Breaking News or Macro Surprise (POST /news/spike-analyze)
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "minmax(220px, 2.5fr) 90px 105px 105px 95px auto", gap: 8 }}>
            <input
              className="cy-input"
              style={{ padding: "7px 10px", fontSize: 12.5 }}
              placeholder="Paste headline or event (e.g. US Core CPI beats forecast, Fed hawkish surprise)"
              value={customHeadline}
              onChange={(e) => setCustomHeadline(e.target.value)}
            />
            <select
              className="cy-select"
              style={{ padding: "7px 8px", fontSize: 12.5 }}
              value={customCcy}
              onChange={(e) => setCustomCcy(e.target.value)}
            >
              {["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"].map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <input
              className="cy-input"
              style={{ padding: "7px 8px", fontSize: 12.5 }}
              placeholder="Actual (3.1%)"
              value={customActual}
              onChange={(e) => setCustomActual(e.target.value)}
            />
            <input
              className="cy-input"
              style={{ padding: "7px 8px", fontSize: 12.5 }}
              placeholder="Consensus"
              value={customConsensus}
              onChange={(e) => setCustomConsensus(e.target.value)}
            />
            <select
              className="cy-select"
              style={{ padding: "7px 8px", fontSize: 12.5 }}
              value={customImpact}
              onChange={(e) => setCustomImpact(e.target.value as "high" | "medium" | "low")}
            >
              <option value="high">High Impact</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
            <button
              type="submit"
              className="cy-btn cy-btn-primary"
              style={{ padding: "7px 14px", fontSize: 12 }}
              disabled={customBusy || !customHeadline.trim()}
            >
              {customBusy ? "Scoring..." : "Analyze News"}
            </button>
          </div>
        </form>

        {/* Multi-Pair First-Spike Radar Strip */}
        {(spikeData?.multi_pair_radar ?? []).length > 0 && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
            {spikeData.multi_pair_radar.map((item: any) => (
              <button
                key={item.symbol}
                type="button"
                onClick={() => setSpikeSymbol(item.symbol)}
                className="cy-card-elevated cy-tabular"
                style={{
                  padding: "6px 10px",
                  cursor: "pointer",
                  borderColor:
                    item.symbol === spikeSymbol ? "rgba(0,213,235,0.8)" : "rgba(125,185,255,0.18)",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  fontSize: 11.5,
                }}
              >
                <strong>{item.symbol}</strong>
                <span className={`cy-badge ${verdictBadge(item.verdict)}`} style={{ fontSize: 10 }}>
                  {item.verdict}
                </span>
                <span style={{ color: "var(--cy-text-secondary)" }}>
                  {item.spike_atr_multiple}x ATR
                </span>
              </button>
            ))}
          </div>
        )}

        {spikeLoading && !analysis ? (
          <CyrvantaCardSkeleton count={4} />
        ) : analysis ? (
          <div style={{ display: "grid", gap: 12 }}>
            <div
              className="cy-card-elevated"
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 10,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                <span
                  className={`cy-badge ${verdictBadge(analysis.verdict)}`}
                  style={{ fontSize: 13, padding: "5px 12px", fontWeight: 700 }}
                >
                  {analysis.verdict === "BUY" && <TrendingUp size={13} />}
                  {analysis.verdict === "SELL" && <TrendingDown size={13} />}
                  {analysis.verdict === "WAIT_FADE_RISK" && <AlertTriangle size={13} />}
                  {" "}{analysis.verdict}
                </span>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 14 }}>{analysis.headline_summary}</div>
                  <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                    Readiness: <strong>{String(analysis.scalping_readiness || "MONITORING").replaceAll("_", " ")}</strong> ·
                    Cont/Fade: <strong>{analysis.continuation_probability_pct ?? analysis.confidence_pct}% / {analysis.fade_probability_pct ?? 0}%</strong> ·
                    Spread Shock: <strong>{analysis.spread_shock?.shock_multiple ?? 1.0}x</strong> ·
                    Stabilize: <strong>{analysis.stabilization_bars_remaining ?? 0} bar(s)</strong>
                  </div>
                </div>
              </div>
              {plan && (
                <Link
                  href={`/trade?symbol=${encodeURIComponent(analysis.symbol)}&tap=${encodeURIComponent(
                    `${plan.side.toUpperCase()} ${analysis.symbol} SL ${plan.stop_loss} TP ${plan.take_profit}`,
                  )}`}
                  className={`cy-btn ${plan.side === "buy" ? "cy-btn-buy" : "cy-btn-sell"}`}
                  style={{ padding: "7px 12px", fontSize: 12 }}
                >
                  Load {plan.side.toUpperCase()} Setup in Trade Ticket →
                </Link>
              )}
            </div>

            {fs && (
              <div
                className="cy-tabular"
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(135px, 1fr))",
                  gap: 8,
                }}
              >
                <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>FIRST SPIKE RANGE</div>
                  <div style={{ fontSize: 15, fontWeight: 700 }}>
                    {fs.spike_pips}p ({fs.spike_atr_multiple}x ATR)
                  </div>
                </div>
                <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>BODY CONVICTION</div>
                  <div style={{ fontSize: 15, fontWeight: 700 }}>{fs.body_ratio_pct}%</div>
                </div>
                <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>UPPER / LOWER WICK</div>
                  <div style={{ fontSize: 15, fontWeight: 700 }}>
                    {fs.upper_wick_pct}% / {fs.lower_wick_pct}%
                  </div>
                </div>
                <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>POST-SPIKE RETRACE</div>
                  <div style={{ fontSize: 15, fontWeight: 700 }}>{fs.retrace_pct}%</div>
                </div>
                {plan && (
                  <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
                    <div style={{ fontSize: 10.5, color: "#00D5EB" }}>ADVISORY SL / TP ({plan.rr_ratio}R)</div>
                    <div style={{ fontSize: 12.5, fontWeight: 700 }}>
                      SL {plan.stop_loss} ({plan.stop_pips}p) · TP {plan.take_profit}
                    </div>
                  </div>
                )}
              </div>
            )}

            <div className="cy-grid-2" style={{ gap: 10 }}>
              <div className="cy-card-elevated" style={{ fontSize: 12.5 }}>
                <div style={{ fontWeight: 700, marginBottom: 4, color: "#00D5EB" }}>
                  Desk Reasoning
                </div>
                {(analysis.reasoning ?? []).map((line: string, i: number) => (
                  <div key={i} style={{ marginTop: 3, color: "var(--cy-text-secondary)" }}>
                    • {line}
                  </div>
                ))}
              </div>
              <div className="cy-card-elevated" style={{ fontSize: 12.5 }}>
                <div style={{ fontWeight: 700, marginBottom: 4, color: "#00D5EB" }}>
                  Macro &amp; Wire Catalysts ({(analysis.macro_drivers ?? []).length})
                </div>
                {(analysis.macro_drivers ?? []).length === 0 ? (
                  <div style={{ color: "var(--cy-text-secondary)" }}>
                    No direct currency-matched surprise yet; relying on candle impulse structure.
                  </div>
                ) : (
                  (analysis.macro_drivers ?? []).slice(0, 4).map((d: any, i: number) => (
                    <div key={i} style={{ marginTop: 3, color: "var(--cy-text-secondary)" }}>
                      <strong style={{ color: "#E2E8F0" }}>[{d.currency}]</strong> {d.title}
                      {d.actual ? ` (Actual ${d.actual} vs ${d.consensus ?? "—"})` : ""}
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        ) : (
          <CyrvantaCardSkeleton count={4} />
        )}
      </div>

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
        <CyrvantaTableSkeleton rows={5} />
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

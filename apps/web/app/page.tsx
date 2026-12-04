"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Radar,
  ShieldCheck,
  Cpu,
  Globe2,
  Sparkles,
  Lock,
  Activity,
  CheckCircle2,
  XCircle,
  ChevronDown,
  ArrowRight,
  Calculator,
  Layers,
  FileCheck2,
} from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { cyrvantaApi } from "@/services/apiClient";

const CORE_SIX_STRATEGIES = [
  {
    name: "Trend Following (M15 / H4)",
    tag: "Trend",
    desc: "Flagship multi-timeframe EMA20/50 + ADX directional pullback engine across EUR/USD and all 112 global instruments.",
  },
  {
    name: "Bollinger + RSI Mean Reversion",
    tag: "Range",
    desc: "Statistical Z-score band stretch + RSI exhaustion reversal restricted strictly to non-trending regimes.",
  },
  {
    name: "Donchian Volatility Breakout",
    tag: "Breakout",
    desc: "20-bar Donchian channel break confirmed by ATR body expansion and H4 directional alignment.",
  },
  {
    name: "MACD + EMA50 Momentum",
    tag: "Momentum",
    desc: "MACD(12,26,9) histogram momentum flip aligned with EMA50 structure and higher-timeframe bias.",
  },
  {
    name: "EMA 5/13/34 Ribbon Scalping",
    tag: "Scalping",
    desc: "Tight-spread intraday EMA ribbon pullback rejection calibrated for high-liquidity trading sessions.",
  },
  {
    name: "Smart-Money Structure (BOS + Fib)",
    tag: "Structure",
    desc: "Swing Break-of-Structure followed by 35%–70% discount/premium retracement rejection.",
  },
];

const DOES_VS_NEVER = {
  does: [
    "Enforces 20 server-side deterministic risk rules before every order.",
    "Scales safely from $10 micro demo accounts up to institutional desks.",
    "Scans 112+ global instruments across FX, Metals, Indices & Crypto with real spread caps.",
    "Records immutable 7-point trade decision audit trails & CSV/JSON exports.",
    "Protects credentials with bcrypt, RFC-6238 TOTP MFA, and Fernet encryption.",
    "Separates read-only AI research strictly from broker execution privileges.",
  ],
  never: [
    "Never guarantees trading profits, fixed returns, or win-rate promises.",
    "Never fabricates synthetic prices, fake signals, or unverified 'online' badges.",
    "Never allows strategies, AI, or frontend clients to bypass the Risk Engine.",
    "Never activates live real-money execution without explicit production approval.",
    "Never returns decrypted MT5 passwords or API keys in API responses or logs.",
    "Never hides spread, commission, or slippage drag in backtests or Competition Arena.",
  ],
};

const FAQS = [
  {
    q: "Does CYRVANTA guarantee trading profits?",
    a: "No. Leveraged foreign exchange and algorithmic trading carry substantial risk of loss. CYRVANTA is an engineering, quantitative research, and disciplined risk-control platform — never a guaranteed-profit product.",
  },
  {
    q: "Can CYRVANTA really size trades safely on a $10 demo account?",
    a: "Yes. Test the live calculator on this page: our deterministic Position Sizer adapts across Standard, Mini, Cent, and Nano (1-unit) precision while strictly honoring your per-trade percentage risk cap.",
  },
  {
    q: "How do I connect my MetaTrader 5 Demo account for automation?",
    a: "Inside Settings Hub → Broker & MT5 Logins, select MetaTrader 5 (Windows Bridge), enter your Demo account login, server, Magic Number, and encrypted write-only password, then verify connectivity with the honest reachability probe.",
  },
  {
    q: "Can AI Market Analyst or any strategy bypass Risk Engine limits?",
    a: "Never. Every order — Manual, Assisted Proposal, or Autonomous Bot — must obtain a server-side RiskApproval verifying Emergency Stop, daily loss, drawdown, exposure, currency concentration, correlation, and economic blackouts.",
  },
];

const TIERS = [
  {
    name: "Explorer",
    tag: "Demo Foundations",
    items: [
      "Isolated DEMO workspace & $10+ adaptive sizing",
      "7 Forex Major pairs & TradingView charting",
      "Compact CYRVANTA Radar & 20-Rule Risk Centre",
      "Read-only AI Market Analyst",
    ],
  },
  {
    name: "Professional",
    tag: "Active Systematic",
    featured: true,
    items: [
      "Complete 112-instrument global universe (62 FX, Metals, Indices & Crypto)",
      "All 6 Core Strategies + 6-Way Competition Arena",
      "Economic Intelligence Centre & blackout automation",
      "Trailing Stop, Break-Even & Partial TP Bot Orchestrator",
    ],
  },
  {
    name: "Advanced",
    tag: "Quantitative Desk",
    items: [
      "Up to 10 isolated workspaces & MT5 Demo Bridge",
      "Causal Market Simulation Laboratory & shock tests",
      "Price & Spread Alert Engine + Assisted Proposal Queue",
      "Full 7-point audit trail & CSV / JSON exports",
    ],
  },
  {
    name: "Enterprise",
    tag: "Institutional",
    items: [
      "Custom workspaces, 7-role RBAC & governance policies",
      "Dedicated broker adapters & System Observatory SLAs",
      "Commercial market & calendar feed integration",
      "Security audit & compliance review collaboration",
    ],
  },
];

export default function PublicHomePage() {
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [liveHealth, setLiveHealth] = useState<{ status: string; version: string; env: string } | null>(null);

  // Interactive real backend $10+ position calculator state
  const [calcEquity, setCalcEquity] = useState<number>(100);
  const [calcRiskPct, setCalcRiskPct] = useState<number>(1.0);
  const [calcSlPips, setCalcSlPips] = useState<number>(20);
  const [calcSymbol, setCalcSymbol] = useState<string>("EURUSD");
  const [calcResult, setCalcResult] = useState<any>(null);

  useEffect(() => {
    cyrvantaApi
      .health()
      .then((h) => setLiveHealth({ status: h.status, version: h.version, env: h.trading_environment }))
      .catch(() => setLiveHealth(null));
  }, []);

  useEffect(() => {
    let active = true;
    cyrvantaApi
      .publicCalculatePosition({
        symbol: calcSymbol,
        equity_usd: Math.max(10, calcEquity),
        risk_pct: calcRiskPct,
        stop_loss_pips: calcSlPips,
        take_profit_pips: calcSlPips * 2,
        account_lot_mode: "mini",
        adaptive_micro_sizing: true,
      })
      .then((res) => {
        if (active) setCalcResult(res);
      })
      .catch(() => {
        if (active) setCalcResult(null);
      });
    return () => {
      active = false;
    };
  }, [calcEquity, calcRiskPct, calcSlPips, calcSymbol]);

  return (
    <div style={{ minHeight: "100vh", background: "var(--cy-bg-primary)", color: "var(--cy-text-primary)" }}>
      {/* Live Institutional Telemetry Ribbon */}
      <div
        style={{
          background: "#040D1A",
          borderBottom: "1px solid rgba(30, 58, 95, 0.7)",
          padding: "7px 20px",
          fontSize: 11.5,
          color: "#94A3B8",
        }}
      >
        <div
          style={{
            maxWidth: 1240,
            margin: "0 auto",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <span
                style={{
                  width: 7,
                  height: 7,
                  borderRadius: 999,
                  background: liveHealth?.status === "ok" ? "#22C55E" : "#F59E0B",
                }}
              />
              API:{" "}
              <strong style={{ color: "#E2E8F0" }}>
                {liveHealth ? "SYSTEMS OPERATIONAL" : "LOCAL STANDALONE MODE"}
              </strong>
            </span>
            <span>
              Execution Lock: <strong style={{ color: "#38E8FF" }}>DEMO-ONLY ENFORCED</strong>
            </span>
            <span>
              Architecture: <strong style={{ color: "#E2E8F0" }}>20-Rule Non-Bypassable Risk Gate</strong>
            </span>
          </div>
          <span>Provisional Brand · Zero Profit Guarantees · Transparent Audit Trail</span>
        </div>
      </div>

      {/* Institutional Sticky Header */}
      <header
        style={{
          position: "sticky",
          top: 0,
          zIndex: 40,
          background: "rgba(7, 20, 38, 0.92)",
          backdropFilter: "blur(14px)",
          borderBottom: "1px solid var(--cy-border-subtle)",
        }}
      >
        <div
          style={{
            maxWidth: 1240,
            margin: "0 auto",
            padding: "13px 20px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
          }}
        >
          <CyrvantaLogo size={32} showWordmark />
          <nav style={{ display: "flex", alignItems: "center", gap: 20, fontSize: 13.5, color: "#CBD5E1" }}>
            <a href="#architecture">Architecture</a>
            <a href="#strategies">6 Strategies</a>
            <a href="#calculator">Risk Calculator</a>
            <a href="#standards">Governance</a>
            <a href="#subscriptions">Plans</a>
            <Link href="/legal">Policies</Link>
          </nav>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Link href="/auth/login" className="cy-btn cy-btn-secondary" style={{ padding: "8px 14px", fontSize: 13 }}>
              Sign In
            </Link>
            <Link href="/auth/register" className="cy-btn cy-btn-primary" style={{ padding: "8px 16px", fontSize: 13 }}>
              Launch Demo Desk
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section
        style={{
          background:
            "radial-gradient(circle at 50% 8%, rgba(0, 213, 235, 0.16) 0%, rgba(30, 107, 241, 0.08) 38%, #071426 74%)",
          padding: "68px 20px 58px",
          borderBottom: "1px solid var(--cy-border-subtle)",
        }}
      >
        <div style={{ maxWidth: 1140, margin: "0 auto", textAlign: "center" }}>
          <span className="cy-badge cy-badge-cyan" style={{ marginBottom: 16 }}>
            CYRVANTA · INTELLIGENCE. PRECISION. CONTROL.
          </span>
          <h1
            style={{
              fontFamily: "var(--cy-font-display)",
              fontSize: "clamp(32px, 4.8vw, 54px)",
              lineHeight: 1.08,
              margin: "0 auto 18px",
              maxWidth: 900,
              letterSpacing: "-0.02em",
            }}
          >
            Institutional-Grade Quantitative Trading Infrastructure Built Around{" "}
            <span style={{ color: "#00D5EB" }}>Deterministic Risk Control</span>
          </h1>
          <p
            style={{
              fontSize: 16.5,
              color: "var(--cy-text-secondary)",
              maxWidth: 740,
              margin: "0 auto 28px",
              lineHeight: 1.65,
            }}
          >
            Eight institutional strategy engines with weighted A+/A/B confluence grading, 112+ global
            instruments (Forex, Metals, Indices &amp; Crypto), live Broker X-Ray across IC Markets,
            Pepperstone, FP Markets, Tickmill, XM &amp; HFM, Cross-Asset Correlation Shield, and an
            unbypassable 20-rule server-side Risk Engine — engineered cleanly from $10 micro
            accounts to multi-desk operations.
          </p>
          <div style={{ display: "flex", justifyContent: "center", flexWrap: "wrap", gap: 12 }}>
            <Link href="/dashboard" className="cy-btn cy-btn-primary" style={{ padding: "12px 24px", fontSize: 15 }}>
              Launch Interactive Demo Workspace <ArrowRight size={16} />
            </Link>
            <Link href="/auth/register" className="cy-btn cy-btn-secondary" style={{ padding: "12px 22px", fontSize: 15 }}>
              Create Isolated Account
            </Link>
            <Link href="/legal" className="cy-btn cy-btn-secondary" style={{ padding: "12px 20px", fontSize: 15 }}>
              Inspect Risk & Legal Policies
            </Link>
          </div>
        </div>

        {/* Non-Bypassable Execution Blueprint */}
        <div id="architecture" style={{ maxWidth: 1120, margin: "46px auto 0" }}>
          <div className="cy-card" style={{ borderColor: "rgba(0,213,235,0.34)", boxShadow: "var(--cy-glow-cyan)" }}>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 8,
                marginBottom: 16,
              }}
            >
              <span style={{ fontWeight: 700, fontSize: 14, display: "inline-flex", alignItems: "center", gap: 7 }}>
                <Layers size={15} color="#00D5EB" /> Non-Bypassable Server-Side Execution Pipeline
              </span>
              <span className="cy-badge cy-badge-green">ARCHITECTURAL SPECIFICATION · DEMO VERIFIED</span>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
              {[
                { step: "01", title: "Market Validation", detail: "112 global instruments · Spread, staleness & anomaly gates" },
                { step: "02", title: "8 Causal Strategies", detail: "Zero lookahead bias · H4 regime & session filters" },
                { step: "03", title: "20-Rule Risk Gate", detail: "Fixed-fractional $10+ sizing, DD, blackout & Kill Switch" },
                { step: "04", title: "Demo Execution", detail: "Simulated Demo or isolated Windows MT5 Bridge" },
                { step: "05", title: "7-Point Audit Trail", detail: "Immutable ledger, reconciliation & CSV/JSON export" },
              ].map((s) => (
                <div key={s.step} className="cy-card-elevated" style={{ padding: 13 }}>
                  <div style={{ fontSize: 11, fontWeight: 800, color: "#00D5EB", letterSpacing: "0.08em" }}>
                    STAGE {s.step}
                  </div>
                  <div style={{ fontWeight: 700, fontSize: 13.5, margin: "4px 0" }}>{s.title}</div>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", lineHeight: 1.45 }}>{s.detail}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Live Interactive $10 - $50K Risk & Sizing Calculator */}
      <section id="calculator" style={{ maxWidth: 1160, margin: "0 auto", padding: "60px 20px" }}>
        <div className="cy-grid-2" style={{ alignItems: "center" }}>
          <div>
            <span className="cy-badge cy-badge-cyan">
              <Calculator size={12} /> LIVE ENGINE DEMONSTRATION
            </span>
            <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 30, margin: "10px 0 10px" }}>
              Adaptive Capital Scaling: From $10 Micro Accounts to Institutional Desks
            </h2>
            <p style={{ color: "var(--cy-text-secondary)", lineHeight: 1.65, fontSize: 14.5 }}>
              Most retail bots break on small balances or silently over-leverage. Test CYRVANTA&apos;s
              real server-side <code>PositionSizer</code> live below — adjust account equity from{" "}
              <strong>$10</strong> to <strong>$50,000</strong> and see exact lot mode, unit count,
              pip value, and hard dollar risk ceiling.
            </p>
            <div style={{ display: "flex", gap: 7, flexWrap: "wrap", marginTop: 14 }}>
              {[10, 50, 250, 1000, 10000, 50000].map((eq) => (
                <button
                  key={eq}
                  type="button"
                  className={`cy-btn ${calcEquity === eq ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ padding: "6px 11px", fontSize: 12 }}
                  onClick={() => setCalcEquity(eq)}
                >
                  ${eq.toLocaleString()}
                </button>
              ))}
            </div>
          </div>

          <div className="cy-card" style={{ borderColor: "rgba(0,213,235,0.35)" }}>
            <div className="cy-grid-3" style={{ gap: 10, marginBottom: 14 }}>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Pair</label>
                <select className="cy-select" value={calcSymbol} onChange={(e) => setCalcSymbol(e.target.value)}>
                  {["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURJPY", "GBPJPY"].map((p) => (
                    <option key={p} value={p}>{p}</option>
                  ))}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Risk % (Max 5%)</label>
                <input
                  className="cy-input cy-tabular"
                  type="number"
                  step="0.25"
                  min={0.25}
                  max={5}
                  value={calcRiskPct}
                  onChange={(e) => setCalcRiskPct(Math.min(5, Math.max(0.25, Number(e.target.value) || 1)))}
                />
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Stop Loss (Pips)</label>
                <input
                  className="cy-input cy-tabular"
                  type="number"
                  min={5}
                  max={200}
                  value={calcSlPips}
                  onChange={(e) => setCalcSlPips(Math.max(5, Number(e.target.value) || 20))}
                />
              </div>
            </div>

            {calcResult ? (
              <div className="cy-card-elevated cy-tabular" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, fontSize: 13 }}>
                <div>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>RECOMMENDED SIZE</div>
                  <div style={{ fontSize: 18, fontWeight: 800, color: "#00D5EB" }}>
                    {calcResult.recommended_lots} lots
                  </div>
                  <div style={{ fontSize: 11, color: "#94A3B8" }}>
                    {calcResult.recommended_units} units · {calcResult.effective_lot_mode} mode
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>HARD DOLLAR RISK</div>
                  <div style={{ fontSize: 18, fontWeight: 800, color: "#4ADE80" }}>
                    ${calcResult.estimated_risk_usd}
                  </div>
                  <div style={{ fontSize: 11, color: "#94A3B8" }}>
                    {calcResult.estimated_risk_pct}% of ${calcEquity.toLocaleString()} · 2:1 Target ${calcResult.estimated_reward_usd}
                  </div>
                </div>
                {calcResult.guidance && (
                  <div style={{ gridColumn: "1 / -1", fontSize: 11.5, color: "#FCD34D", paddingTop: 4 }}>
                    {calcResult.guidance}
                  </div>
                )}
              </div>
            ) : (
              <div className="cy-card-elevated" style={{ fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
                Start the local FastAPI backend on port 8000 to compute live adaptive position sizing.
              </div>
            )}
          </div>
        </div>
      </section>

      {/* 6 Core Trading Strategies Showcase */}
      <section
        id="strategies"
        style={{
          background: "rgba(13, 30, 54, 0.48)",
          borderTop: "1px solid var(--cy-border-subtle)",
          borderBottom: "1px solid var(--cy-border-subtle)",
          padding: "60px 20px",
        }}
      >
        <div style={{ maxWidth: 1180, margin: "0 auto" }}>
          <div style={{ marginBottom: 26 }}>
            <span className="cy-badge cy-badge-cyan">6 INSTITUTIONAL STRATEGY ENGINES</span>
            <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 30, margin: "10px 0 8px" }}>
              All Six Core Systematic Methodologies — Head-to-Head in the Competition Arena
            </h2>
            <p style={{ color: "var(--cy-text-secondary)", maxWidth: 740, margin: 0, lineHeight: 1.6 }}>
              Every strategy is versioned, strictly causal (zero future bar leakage), evaluated on
              out-of-sample splits with spread/commission/slippage drag, and gated by CYRVANTA&apos;s
              Risk Engine.
            </p>
          </div>
          <div className="cy-grid-3">
            {CORE_SIX_STRATEGIES.map((s) => (
              <div key={s.name} className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                  <Cpu size={18} color="#00D5EB" />
                  <span className="cy-badge cy-badge-neutral">{s.tag}</span>
                </div>
                <h3 style={{ margin: "0 0 6px", fontSize: 16 }}>{s.name}</h3>
                <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.55 }}>{s.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Institutional Credibility Matrix: What CYRVANTA Does vs Never Does */}
      <section id="standards" style={{ maxWidth: 1180, margin: "0 auto", padding: "60px 20px" }}>
        <div style={{ textAlign: "center", marginBottom: 28 }}>
          <span className="cy-badge cy-badge-green">
            <FileCheck2 size={12} /> 20 PERMANENT ENGINEERING STANDARDS
          </span>
          <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 30, margin: "10px 0 8px" }}>
            Transparent Governance Without Marketing Hype
          </h2>
        </div>

        <div className="cy-grid-2">
          <div className="cy-card" style={{ borderColor: "rgba(34, 197, 94, 0.35)" }}>
            <h3 style={{ margin: "0 0 14px", fontSize: 17, color: "#4ADE80" }}>
              What CYRVANTA Is Engineered To Do
            </h3>
            <div style={{ display: "grid", gap: 10, fontSize: 13.5 }}>
              {DOES_VS_NEVER.does.map((item) => (
                <div key={item} style={{ display: "flex", gap: 9, alignItems: "flex-start" }}>
                  <CheckCircle2 size={16} color="#22C55E" style={{ marginTop: 2, flexShrink: 0 }} />
                  <span style={{ color: "#E2E8F0" }}>{item}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="cy-card" style={{ borderColor: "rgba(239, 68, 68, 0.35)" }}>
            <h3 style={{ margin: "0 0 14px", fontSize: 17, color: "#F87171" }}>
              What CYRVANTA Strictly Refuses To Do
            </h3>
            <div style={{ display: "grid", gap: 10, fontSize: 13.5 }}>
              {DOES_VS_NEVER.never.map((item) => (
                <div key={item} style={{ display: "flex", gap: 9, alignItems: "flex-start" }}>
                  <XCircle size={16} color="#EF4444" style={{ marginTop: 2, flexShrink: 0 }} />
                  <span style={{ color: "#CBD5E1" }}>{item}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Core Platform Capabilities Strip */}
        <div className="cy-grid-4" style={{ marginTop: 18 }}>
          {[
            { icon: Radar, title: "CYRVANTA Confluence Radar", desc: "A+/A/B weighted consensus & one-click confirmed execution across 112 global markets." },
            { icon: Globe2, title: "Macro & News Shield", desc: "DST sessions, currency strength & blackout gates." },
            { icon: Sparkles, title: "Read-Only AI Analyst", desc: "Explains regimes & risk blocks without trade keys." },
            { icon: Activity, title: "System Observatory", desc: "Verified 5-state infrastructure & feed freshness." },
          ].map((c) => {
            const Icon = c.icon;
            return (
              <div key={c.title} className="cy-card-elevated">
                <Icon size={18} color="#00D5EB" />
                <div style={{ fontWeight: 700, fontSize: 14, margin: "8px 0 4px" }}>{c.title}</div>
                <div style={{ fontSize: 12.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>{c.desc}</div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Subscription Tiers */}
      <section
        id="subscriptions"
        style={{
          background: "rgba(13, 30, 54, 0.45)",
          borderTop: "1px solid var(--cy-border-subtle)",
          borderBottom: "1px solid var(--cy-border-subtle)",
          padding: "60px 20px",
        }}
      >
        <div style={{ maxWidth: 1180, margin: "0 auto" }}>
          <div style={{ textAlign: "center", marginBottom: 30 }}>
            <span className="cy-badge cy-badge-cyan">SAAS ARCHITECTURE</span>
            <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 30, margin: "10px 0 8px" }}>
              Configurable Tier Entitlements
            </h2>
            <p style={{ color: "var(--cy-text-secondary)", margin: 0, fontSize: 14 }}>
              Currently operating in Demo Trial mode — no live payment charges or commercial billing enabled yet.
            </p>
          </div>
          <div className="cy-grid-4">
            {TIERS.map((tier) => (
              <div
                key={tier.name}
                className="cy-card"
                style={{
                  borderColor: tier.featured ? "rgba(0, 213, 235, 0.65)" : undefined,
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                }}
              >
                <div>
                  <span className={`cy-badge ${tier.featured ? "cy-badge-cyan" : "cy-badge-neutral"}`}>
                    {tier.tag}
                  </span>
                  <h3 style={{ margin: "12px 0 4px", fontSize: 19 }}>{tier.name}</h3>
                  <div style={{ fontSize: 11.5, color: "var(--cy-text-muted)", marginBottom: 14 }}>
                    Commercial Pricing TBD · Demo Trial Active
                  </div>
                  <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8, fontSize: 12.5 }}>
                    {tier.items.map((item) => (
                      <li key={item} style={{ display: "flex", gap: 8, color: "#CBD5E1" }}>
                        <Lock size={12} color="#00D5EB" style={{ marginTop: 3, flexShrink: 0 }} />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <Link
                  href="/auth/register"
                  className={`cy-btn ${tier.featured ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ width: "100%", marginTop: 18, fontSize: 13 }}
                >
                  Start Demo Trial
                </Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* FAQ */}
      <section id="faq" style={{ maxWidth: 940, margin: "0 auto", padding: "58px 20px" }}>
        <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 28, textAlign: "center", marginBottom: 22 }}>
          Technical & Risk Governance FAQ
        </h2>
        <div style={{ display: "grid", gap: 10 }}>
          {FAQS.map((item, idx) => (
            <div key={item.q} className="cy-card" style={{ padding: 0, overflow: "hidden" }}>
              <button
                type="button"
                onClick={() => setOpenFaq(openFaq === idx ? null : idx)}
                style={{
                  width: "100%",
                  background: "transparent",
                  border: "none",
                  color: "#F8FAFC",
                  padding: "15px 18px",
                  textAlign: "left",
                  fontSize: 14.5,
                  fontWeight: 600,
                  cursor: "pointer",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <span>{item.q}</span>
                <ChevronDown
                  size={16}
                  style={{
                    transform: openFaq === idx ? "rotate(180deg)" : "rotate(0deg)",
                    transition: "transform 180ms ease",
                  }}
                />
              </button>
              {openFaq === idx && (
                <div style={{ padding: "0 18px 15px", fontSize: 13.5, color: "var(--cy-text-secondary)", lineHeight: 1.6 }}>
                  {item.a}
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      {/* Institutional Legal Footer */}
      <footer
        style={{
          borderTop: "1px solid var(--cy-border-subtle)",
          padding: "32px 20px",
          background: "#050F1E",
          fontSize: 12.5,
          color: "var(--cy-text-muted)",
        }}
      >
        <div
          style={{
            maxWidth: 1180,
            margin: "0 auto",
            display: "flex",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 16,
            alignItems: "center",
          }}
        >
          <CyrvantaLogo size={26} showWordmark showTagline />
          <div style={{ display: "flex", gap: 15, flexWrap: "wrap" }}>
            <Link href="/legal?doc=terms_of_service">Terms of Service</Link>
            <Link href="/legal?doc=privacy_policy">Privacy Policy</Link>
            <Link href="/legal?doc=cookie_policy">Cookie Policy</Link>
            <Link href="/legal?doc=risk_disclosure">Risk Disclosure</Link>
            <Link href="/legal?doc=acceptable_use_policy">Acceptable Use</Link>
            <Link href="/legal?doc=automated_trading_disclosure">Automated Trading</Link>
            <Link href="/legal?doc=broker_connection_agreement">Broker Agreement</Link>
          </div>
        </div>
        <p style={{ maxWidth: 1180, margin: "16px auto 0", fontSize: 11.5, lineHeight: 1.6 }}>
          <ShieldCheck size={12} style={{ verticalAlign: "middle", marginRight: 5 }} />
          <strong>Risk Disclosure:</strong> Foreign exchange and leveraged CFD trading involves
          significant risk of capital loss and is not suitable for every investor. CYRVANTA is a
          quantitative software platform operating exclusively in DEMO mode unless separately
          approved for production. All legal policies are comprehensive engineering drafts pending
          external legal counsel sign-off. Brand identity CYRVANTA is provisional.
        </p>
      </footer>
    </div>
  );
}

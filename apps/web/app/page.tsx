"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Radar,
  ShieldCheck,
  Cpu,
  Globe2,
  BrainCircuit,
  Lock,
  Activity,
  CheckCircle2,
  XCircle,
  ChevronDown,
  ArrowRight,
  Calculator,
  Layers,
  FileCheck2,
  Menu,
  X,
  Mail,
  Copy,
  MessageSquare,
} from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { useToast } from "@/components/common/ToastProvider";
import { cyrvantaApi } from "@/services/apiClient";

const CORE_EIGHT_STRATEGIES = [
  {
    name: "Trend Following (M15 / H4)",
    tag: "Trend",
    desc: "Multi-timeframe EMA20/50 + ADX pullback engine across 112 global instruments.",
  },
  {
    name: "Bollinger + RSI Mean Reversion",
    tag: "Range",
    desc: "Statistical Z-score band stretch + RSI reversal restricted to ranging regimes.",
  },
  {
    name: "Donchian Volatility Breakout",
    tag: "Breakout",
    desc: "20-bar channel break confirmed by ATR body expansion and H4 trend alignment.",
  },
  {
    name: "MACD + EMA50 Momentum",
    tag: "Momentum",
    desc: "MACD histogram momentum flip aligned with EMA50 structure and higher-timeframe bias.",
  },
  {
    name: "EMA 5/13/34 Ribbon Scalping",
    tag: "Scalping",
    desc: "Tight-spread intraday EMA pullback rejection tuned for fast London & NY sessions.",
  },
  {
    name: "Smart-Money Structure (BOS + Fib)",
    tag: "Structure",
    desc: "Break-of-Structure pullback entries inside discount and premium Fib zones.",
  },
  {
    name: "Smart-Money Order Blocks & Liquidity",
    tag: "SMC Flow",
    desc: "Institutional order-block mitigation, liquidity sweeps & PDH/PDL reaction setups.",
  },
  {
    name: "Macro & Fundamental Catalyst",
    tag: "Macro",
    desc: "Scheduled event volatility alignment paired with automatic high-impact news blackouts.",
  },
];

const DOES_VS_NEVER = {
  does: [
    "Enforces pre-trade risk, margin, drawdown & correlation rules server-side before order dispatch.",
    "Scales precision across Standard, Mini, Micro, Cent, and Nano ($10+) account tiers.",
    "Scans 112 global instruments (FX, Metals, Indices & Crypto) with spread-to-ATR validation.",
    "Maintains SHA-256 hash-chained trade audit records across Demo & Live workspaces.",
    "Protects IAM & broker credentials using bcrypt, TOTP MFA & Fernet encryption at rest.",
    "Isolates Demo paper simulation completely from opt-in Live broker routing.",
  ],
  never: [
    "Never guarantees trading profits, alpha, or win-rate outcomes.",
    "Never masks synthetic Demo Reference calendar/price data as live upstream feeds.",
    "Never lets UI state, webhooks, or strategies bypass the server Risk Engine.",
    "Never submits live broker orders unless .env opt-in and explicit workspace confirmation are active.",
    "Never exposes broker credentials or third-party API secrets to browser bundles.",
    "Never omits spread, slippage, or commission drag in walk-forward simulations.",
  ],
};

const FAQS = [
  {
    q: "Does CYRVANTA guarantee profits or automated returns?",
    a: "No. Foreign exchange and CFD trading carry substantial risk of loss. CYRVANTA is execution, analytics, and deterministic risk-enforcement software with visible spread, slippage, and drawdown controls.",
  },
  {
    q: "How does CYRVANTA prevent small accounts ($10–$500) from violating risk limits?",
    a: "Test the live Position Sizer below: it converts notional margin and pip value in the account currency across Standard, Mini, Micro, Cent, and Nano modes, rejecting orders whose minimum lot exceeds your percentage risk cap.",
  },
  {
    q: "Which brokers are supported for Demo and Live execution?",
    a: "CYRVANTA includes connection adapters for OANDA v20 REST, Cloud MT5 Gateways, and a local Windows MT5 Bridge compatible with IC Markets, Pepperstone, FP Markets, Tickmill, XM, and HFM under strict Demo/Live workspace separation.",
  },
  {
    q: "Can AI Market Analyst or TradingView webhooks bypass the Risk Engine?",
    a: "Never. Every order — Manual, Assisted Proposal, Autonomous Bot, One-Click Radar, or TradingView Webhook — passes through server-side Risk Engine checks for Emergency Stop, drawdown throttle, correlation shield, and blackout windows.",
  },
];

const TIERS = [
  {
    name: "Explorer",
    tag: "Sandbox & Sizing",
    items: [
      "Isolated Demo workspace & $10+ adaptive sizing",
      "Major FX coverage & TradingView charting",
      "Compact Radar scanner & server Risk Engine",
      "Read-only Market Analyst research desk",
    ],
  },
  {
    name: "Professional",
    tag: "Active Systematic",
    featured: true,
    items: [
      "Complete 112-instrument global universe (62 FX, Metals, Indices & Crypto)",
      "8 Strategy Engines + Multi-Strategy Arena",
      "Economic Intelligence Centre & blackout automation",
      "Hybrid Copilot (Break-Even, Trailing, Partial TP)",
    ],
  },
  {
    name: "Advanced",
    tag: "Multi-Venue Desk",
    items: [
      "Up to 10 isolated Demo & Live workspaces",
      "Monte Carlo Prop-Firm Survival & Tick-Level Replay",
      "Broker X-Ray Cost Audit & Correlation Shield",
      "Full audit trail + RFC-4180 CSV & JSON exports",
    ],
  },
  {
    name: "Enterprise",
    tag: "Institutional",
    items: [
      "Custom workspaces, 7-role RBAC & governance controls",
      "Dedicated OANDA, Cloud MT5 & Bridge routing",
      "Commercial market & calendar feed integration",
      "Security audit & compliance review collaboration",
    ],
  },
];

export default function PublicHomePage() {
  const toast = useToast();
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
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
              Execution Safety: <strong style={{ color: "#38E8FF" }}>DEMO DEFAULT · OPT-IN LIVE</strong>
            </span>
            <span>
              Architecture: <strong style={{ color: "#E2E8F0" }}>Server-Enforced Pre-Trade Risk Gate</strong>
            </span>
          </div>
          <span className="cy-hide-xs">Zero Profit Guarantees · Audit Logged</span>
        </div>
      </div>

      {/* Institutional Sticky Responsive Header */}
      <header
        style={{
          position: "sticky",
          top: 0,
          zIndex: 40,
          background: "rgba(7, 20, 38, 0.94)",
          backdropFilter: "blur(14px)",
          borderBottom: "1px solid var(--cy-border-subtle)",
        }}
      >
        <style>{`
          .cy-pub-nav-links { display: flex; align-items: center; gap: 18px; font-size: 13.5px; color: #CBD5E1; }
          .cy-pub-mobile-btn { display: none; }
          .cy-hide-xs { display: inline; }
          .cy-footer-grid { display: grid; grid-template-columns: 1.4fr 1fr 1fr 1.2fr; gap: 24px; }
          @media (max-width: 900px) {
            .cy-pub-nav-links { display: none; }
            .cy-pub-mobile-btn { display: inline-flex; }
            .cy-footer-grid { grid-template-columns: 1fr 1fr; }
          }
          @media (max-width: 580px) {
            .cy-hide-xs { display: none; }
            .cy-footer-grid { grid-template-columns: 1fr; }
          }
        `}</style>
        <div
          style={{
            maxWidth: 1240,
            margin: "0 auto",
            padding: "12px 16px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
          }}
        >
          <CyrvantaLogo size={30} showWordmark />
          <nav className="cy-pub-nav-links" aria-label="Landing Navigation">
            <a href="#architecture">Architecture</a>
            <a href="#strategies">8 Strategies</a>
            <a href="#calculator">Risk Calculator</a>
            <a href="#standards">Governance</a>
            <a href="#subscriptions">Plans</a>
            <Link href="/legal">Policies</Link>
            <a href="#footer-contact">Contact</a>
          </nav>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Link href="/auth/login" className="cy-btn cy-btn-secondary cy-hide-xs" style={{ padding: "7px 13px", fontSize: 13 }}>
              Sign In
            </Link>
            <Link href="/auth/register" className="cy-btn cy-btn-primary" style={{ padding: "7px 14px", fontSize: 13 }}>
              Open Terminal
            </Link>
            <button
              type="button"
              aria-label="Toggle navigation menu"
              className="cy-btn cy-btn-secondary cy-pub-mobile-btn"
              style={{ padding: 7 }}
              onClick={() => setMobileNavOpen((v) => !v)}
            >
              {mobileNavOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>
        {mobileNavOpen && (
          <div
            style={{
              padding: "10px 16px 14px",
              borderTop: "1px solid var(--cy-border-subtle)",
              display: "grid",
              gap: 8,
              background: "rgba(6, 17, 34, 0.98)",
              fontSize: 13.5,
            }}
          >
            <a href="#architecture" onClick={() => setMobileNavOpen(false)}>Execution Pipeline</a>
            <a href="#strategies" onClick={() => setMobileNavOpen(false)}>8 Systematic Strategies</a>
            <a href="#calculator" onClick={() => setMobileNavOpen(false)}>Risk Sizer</a>
            <a href="#standards" onClick={() => setMobileNavOpen(false)}>Governance</a>
            <a href="#subscriptions" onClick={() => setMobileNavOpen(false)}>Workspace Plans</a>
            <Link href="/legal" onClick={() => setMobileNavOpen(false)}>Legal &amp; Risk Policies</Link>
            <a href="#footer-contact" onClick={() => setMobileNavOpen(false)}>Contact Desk</a>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 4 }}>
              <Link href="/auth/login" className="cy-btn cy-btn-secondary" style={{ fontSize: 13 }}>Sign In</Link>
              <Link href="/auth/register" className="cy-btn cy-btn-primary" style={{ fontSize: 13 }}>Open Terminal</Link>
            </div>
          </div>
        )}
      </header>

      {/* Hero Section */}
      <section
        style={{
          background:
            "radial-gradient(circle at 50% 8%, rgba(0, 213, 235, 0.16) 0%, rgba(30, 107, 241, 0.08) 38%, #071426 74%)",
          padding: "56px 20px 50px",
          borderBottom: "1px solid var(--cy-border-subtle)",
        }}
      >
        <div style={{ maxWidth: 1140, margin: "0 auto", textAlign: "center" }}>
          <span className="cy-badge cy-badge-cyan" style={{ marginBottom: 14 }}>
            CYRVANTA · EXECUTION &amp; RISK INFRASTRUCTURE
          </span>
          <h1
            style={{
              fontFamily: "var(--cy-font-display)",
              fontSize: "clamp(30px, 4.6vw, 52px)",
              lineHeight: 1.08,
              margin: "0 auto 16px",
              maxWidth: 880,
              letterSpacing: "-0.02em",
            }}
          >
            Quantitative Trading Infrastructure Built Around{" "}
            <span style={{ color: "#00D5EB" }}>Deterministic Risk Control</span>
          </h1>
          <p
            style={{
              fontSize: 15.5,
              color: "var(--cy-text-secondary)",
              maxWidth: 680,
              margin: "0 auto 24px",
              lineHeight: 1.6,
            }}
          >
            Eight causal strategy engines with weighted A+/A/B confluence, 112+ global
            instruments, live Broker X-Ray across MT5 &amp; OANDA v20 brokers, and a fail-closed
            server Risk Engine engineered from $10 micro accounts to multi-desk operations.
          </p>
          <div style={{ display: "flex", justifyContent: "center", flexWrap: "wrap", gap: 12 }}>
            <Link href="/dashboard" className="cy-btn cy-btn-primary" style={{ padding: "12px 24px", fontSize: 15 }}>
              Launch Trading Terminal <ArrowRight size={16} />
            </Link>
            <Link href="/auth/register" className="cy-btn cy-btn-secondary" style={{ padding: "12px 22px", fontSize: 15 }}>
              Create Workspace Account
            </Link>
            <Link href="/legal" className="cy-btn cy-btn-secondary" style={{ padding: "12px 20px", fontSize: 15 }}>
              Risk &amp; Compliance Policies
            </Link>
          </div>
          <div
            style={{
              marginTop: 22,
              display: "flex",
              justifyContent: "center",
              flexWrap: "wrap",
              gap: 8,
              fontSize: 11.5,
              color: "#94A3B8",
            }}
          >
            {[
              "IC Markets Raw",
              "Pepperstone Razor",
              "FP Markets ECN",
              "Tickmill Pro",
              "XM Global",
              "HFM Zero",
              "OANDA v20 REST",
              "Cloud & Windows MT5",
            ].map((v) => (
              <span key={v} className="cy-badge cy-badge-neutral">
                {v}
              </span>
            ))}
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
                <Layers size={15} color="#00D5EB" /> Server-Enforced Execution Pipeline
              </span>
              <span className="cy-badge cy-badge-green">ARCHITECTURAL SPECIFICATION · AUDIT LOGGED</span>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
              {[
                { step: "01", title: "Market Validation", detail: "112 global instruments · Spread, staleness & anomaly gates" },
                { step: "02", title: "8 Causal Strategies", detail: "Zero lookahead bias · H4 regime & session filters" },
                { step: "03", title: "20-Rule Risk Gate", detail: "Fixed-fractional $10+ sizing, DD, blackout & Kill Switch" },
                { step: "04", title: "Broker Execution", detail: "Simulated Demo, OANDA v20, Cloud MT5 or Windows MT5 Bridge" },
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
            <p style={{ color: "var(--cy-text-secondary)", lineHeight: 1.6, fontSize: 14 }}>
              Test CYRVANTA&apos;s server-side <code>PositionSizer</code> live from{" "}
              <strong>$10</strong> to <strong>$50,000</strong> with automatic Cent/Nano scaling and
              hard dollar risk caps.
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

      {/* 8 Systematic Strategy Engines Showcase */}
      <section
        id="strategies"
        style={{
          background: "rgba(13, 30, 54, 0.48)",
          borderTop: "1px solid var(--cy-border-subtle)",
          borderBottom: "1px solid var(--cy-border-subtle)",
          padding: "56px 20px",
        }}
      >
        <div style={{ maxWidth: 1180, margin: "0 auto" }}>
          <div style={{ marginBottom: 24 }}>
            <span className="cy-badge cy-badge-cyan">8 INSTITUTIONAL STRATEGY ENGINES</span>
            <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 28, margin: "10px 0 6px" }}>
              Eight Causal Systematic Engines — Head-to-Head in the Arena
            </h2>
            <p style={{ color: "var(--cy-text-secondary)", maxWidth: 680, margin: 0, lineHeight: 1.55, fontSize: 14 }}>
              Every strategy runs zero-lookahead evaluation with real spread, slippage &amp; commission
              drag, weighted into A+/A/B confluence under the 20-Rule Risk Gate.
            </p>
          </div>
          <div className="cy-grid-4" style={{ gap: 12 }}>
            {CORE_EIGHT_STRATEGIES.map((s) => (
              <div key={s.name} className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                  <Cpu size={16} color="#00D5EB" />
                  <span className="cy-badge cy-badge-neutral">{s.tag}</span>
                </div>
                <h3 style={{ margin: "0 0 6px", fontSize: 14.5 }}>{s.name}</h3>
                <p style={{ margin: 0, fontSize: 12.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>{s.desc}</p>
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
            { icon: BrainCircuit, title: "Read-Only AI Analyst", desc: "Explains regimes & risk blocks without trade keys." },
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
            <span className="cy-badge cy-badge-cyan">WORKSPACE TIERS</span>
            <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 30, margin: "10px 0 8px" }}>
              Configurable Tier Entitlements
            </h2>
            <p style={{ color: "var(--cy-text-secondary)", margin: 0, fontSize: 14 }}>
              Isolated Demo &amp; Opt-In Live execution infrastructure — commercial SaaS billing disabled in self-hosted mode.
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
                    Self-Hosted / Sandbox Entitlements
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
                  Create Workspace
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

      {/* Institutional Footer: Quick Navigation, Legal, Contact & Community */}
      <footer
        id="footer-contact"
        style={{
          borderTop: "1px solid var(--cy-border-subtle)",
          padding: "42px 20px 28px",
          background: "#050F1E",
          fontSize: 12.5,
          color: "var(--cy-text-secondary)",
        }}
      >
        <div style={{ maxWidth: 1180, margin: "0 auto" }}>
          <div className="cy-footer-grid">
            {/* Column 1: Brand & Status */}
            <div style={{ display: "grid", gap: 10, alignContent: "start" }}>
              <CyrvantaLogo size={28} showWordmark showTagline />
              <p style={{ margin: 0, fontSize: 12, color: "var(--cy-text-muted)", lineHeight: 1.55 }}>
                Deterministic risk-gated multi-asset algorithmic trading workspace with MT5, Cloud
                Gateway &amp; API broker execution.
              </p>
              <div>
                <span className="cy-badge cy-badge-green">
                  {liveHealth ? `SYSTEMS OPERATIONAL · ${liveHealth.env.toUpperCase()} MODE` : "TERMINAL READY"}
                </span>
              </div>
            </div>

            {/* Column 2: Quick Navigation */}
            <div style={{ display: "grid", gap: 8, alignContent: "start" }}>
              <strong style={{ color: "#F8FAFC", fontSize: 13 }}>Quick Navigation</strong>
              <a href="#architecture">Execution Pipeline</a>
              <a href="#strategies">8 Strategy Engines</a>
              <a href="#calculator">$10+ Risk Calculator</a>
              <a href="#standards">Risk Governance</a>
              <a href="#subscriptions">Workspace Plans</a>
              <Link href="/dashboard" style={{ color: "#00D5EB", fontWeight: 600 }}>
                Open Terminal →
              </Link>
            </div>

            {/* Column 3: Legal & Governance */}
            <div style={{ display: "grid", gap: 8, alignContent: "start" }}>
              <strong style={{ color: "#F8FAFC", fontSize: 13 }}>Legal &amp; Governance</strong>
              <Link href="/legal?doc=terms_of_service">Terms of Service</Link>
              <Link href="/legal?doc=privacy_policy">Privacy Policy</Link>
              <Link href="/legal?doc=risk_disclosure">Risk Disclosure</Link>
              <Link href="/legal?doc=automated_trading_disclosure">Automated Trading</Link>
              <Link href="/legal?doc=broker_connection_agreement">Broker Agreement</Link>
              <Link href="/legal?doc=acceptable_use_policy">Acceptable Use</Link>
            </div>

            {/* Column 4: Institutional Contact & Social Links */}
            <div style={{ display: "grid", gap: 10, alignContent: "start" }}>
              <strong style={{ color: "#F8FAFC", fontSize: 13 }}>Contact &amp; Community</strong>
              <div style={{ display: "flex", alignItems: "center", gap: 7, flexWrap: "wrap" }}>
                <Mail size={14} color="#00D5EB" />
                <a href="mailto:support@cyrvanta.io" style={{ color: "#E2E8F0", fontWeight: 600 }}>
                  support@cyrvanta.io
                </a>
                <button
                  type="button"
                  aria-label="Copy support email"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "3px 7px", fontSize: 11 }}
                  onClick={() => {
                    if (typeof navigator !== "undefined" && navigator.clipboard) {
                      navigator.clipboard.writeText("support@cyrvanta.io").catch(() => {});
                    }
                    toast.success("Copied support@cyrvanta.io to clipboard.", "Contact Email Copied");
                  }}
                >
                  <Copy size={11} /> Copy
                </button>
              </div>
              <div style={{ fontSize: 11.5, color: "var(--cy-text-muted)" }}>
                Desk Telemetry: 24/5 Forex &amp; 24/7 Crypto Monitoring
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", paddingTop: 2 }}>
                {[
                  { label: "X", href: "https://x.com", title: "CYRVANTA on X" },
                  { label: "LinkedIn", href: "https://www.linkedin.com", title: "CYRVANTA on LinkedIn" },
                  { label: "GitHub", href: "https://github.com", title: "CYRVANTA on GitHub" },
                  { label: "Community", href: "https://t.me", title: "CYRVANTA Trading Desk Community" },
                ].map((s) => (
                  <a
                    key={s.label}
                    href={s.href}
                    target="_blank"
                    rel="noreferrer noopener"
                    title={s.title}
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "5px 10px", fontSize: 11.5 }}
                  >
                    {s.label === "Community" && <MessageSquare size={12} color="#00D5EB" />}
                    {s.label}
                  </a>
                ))}
              </div>
            </div>
          </div>

          <div
            style={{
              marginTop: 26,
              paddingTop: 18,
              borderTop: "1px solid rgba(30, 58, 95, 0.55)",
              fontSize: 11.5,
              lineHeight: 1.55,
              color: "var(--cy-text-muted)",
            }}
          >
            <ShieldCheck size={12} style={{ verticalAlign: "middle", marginRight: 5 }} />
            <strong>Risk Notice:</strong> Foreign exchange, indices, commodities, and digital asset
            CFD trading carries substantial risk of loss and is not suitable for every trader. CYRVANTA
            is quantitative execution software operating in DEMO mode unless explicitly authorized for
            live trading.
          </div>
        </div>
      </footer>
    </div>
  );
}

"use client";

import React, { useState } from "react";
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
  ChevronDown,
  ArrowRight,
  BarChart3,
} from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";

const FAQS = [
  {
    q: "Does CYRVANTA guarantee trading profits?",
    a: "No. Algorithmic trading carries substantial risk of loss. CYRVANTA is an engineering and quantitative research platform built around transparent cost-adjusted validation, deterministic risk limits, and full trade auditability — never profit guarantees.",
  },
  {
    q: "Can CYRVANTA adapt to small demo accounts like $10?",
    a: "Yes. Our Position Sizer supports adaptive micro/cent/nano unit-based sizing down to $10 demo accounts while strictly enforcing per-trade percentage risk ceilings and flagging brokers whose minimum lot floor exceeds safe risk bounds.",
  },
  {
    q: "Can AI Market Analyst or strategies bypass the Risk Engine?",
    a: "Never. Strategies and AI Market Analyst hold zero broker execution privileges. Every order must obtain a server-side RiskApproval checked against 17 deterministic rules including Emergency Stop, daily loss, drawdown, exposure, correlation, and economic blackouts.",
  },
  {
    q: "How are Forex pairs and MetaTrader 5 handled?",
    a: "CYRVANTA models all 43 canonical Forex pairs (7 Majors, 21 Minors, 15 Exotics) with dynamic broker symbol mapping and availability detection. MetaTrader 5 is isolated behind a dedicated Windows Demo execution bridge so Linux cloud services never depend on Windows terminals.",
  },
];

const TIERS = [
  {
    name: "Explorer",
    tag: "Demo & Foundations",
    items: [
      "Demo trading environment & $10+ adaptive sizing",
      "7 Forex Major pairs & TradingView charting",
      "CYRVANTA Radar preview & deterministic Risk Centre",
      "Read-only AI Market Analyst",
    ],
  },
  {
    name: "Professional",
    tag: "Active Systematic",
    featured: true,
    items: [
      "Complete 43-pair Forex universe (Majors, Minors, Exotics)",
      "Multi-timeframe CYRVANTA Radar (M15–D1)",
      "Economic Intelligence Centre & blackout automation",
      "Strategy Competition Arena & Simulation Lab",
    ],
  },
  {
    name: "Advanced",
    tag: "Quantitative Desk",
    items: [
      "Up to 10 isolated workspaces & 15 active strategies",
      "Windows MT5 Demo Bridge & advanced reconciliation",
      "Stress-tested Market Simulation Laboratory",
      "Full 7-point audit trail & attribution journal",
    ],
  },
  {
    name: "Enterprise",
    tag: "Institutional",
    items: [
      "Custom workspaces, RBAC roles & dedicated support",
      "Custom broker adapters & risk policy governance",
      "System Observatory SLA telemetry & backups",
      "Commercial data licensing coordination",
    ],
  },
];

export default function PublicHomePage() {
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  return (
    <div style={{ minHeight: "100vh", background: "var(--cy-bg-primary)", color: "var(--cy-text-primary)" }}>
      {/* Top Navigation */}
      <header
        style={{
          position: "sticky",
          top: 0,
          zIndex: 40,
          background: "rgba(7, 20, 38, 0.9)",
          backdropFilter: "blur(14px)",
          borderBottom: "1px solid var(--cy-border-subtle)",
        }}
      >
        <div
          style={{
            maxWidth: 1240,
            margin: "0 auto",
            padding: "14px 20px",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
          }}
        >
          <CyrvantaLogo size={32} showWordmark />
          <nav style={{ display: "flex", alignItems: "center", gap: 18, fontSize: 13.5, color: "#CBD5E1" }}>
            <a href="#coverage">Markets</a>
            <a href="#radar">Radar</a>
            <a href="#risk">Risk Control</a>
            <a href="#subscriptions">Plans</a>
            <a href="#faq">FAQ</a>
          </nav>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Link href="/auth/login" className="cy-btn cy-btn-secondary" style={{ padding: "8px 14px" }}>
              Sign In
            </Link>
            <Link href="/auth/register" className="cy-btn cy-btn-primary" style={{ padding: "8px 16px" }}>
              Get Started
            </Link>
          </div>
        </div>
      </header>

      {/* 1. Hero Section & 2. Company Identity */}
      <section
        style={{
          background:
            "radial-gradient(circle at 50% 10%, rgba(0, 213, 235, 0.16) 0%, rgba(30, 107, 241, 0.08) 38%, #071426 75%)",
          padding: "76px 20px 64px",
          borderBottom: "1px solid var(--cy-border-subtle)",
        }}
      >
        <div style={{ maxWidth: 1120, margin: "0 auto", textAlign: "center" }}>
          <span className="cy-badge cy-badge-cyan" style={{ marginBottom: 16 }}>
            CYRVANTA V2.0 · INTELLIGENCE. PRECISION. CONTROL. · DEMO PLATFORM
          </span>
          <h1
            style={{
              fontFamily: "var(--cy-font-display)",
              fontSize: "clamp(34px, 5vw, 56px)",
              lineHeight: 1.08,
              margin: "0 auto 18px",
              maxWidth: 880,
              letterSpacing: "-0.02em",
            }}
          >
            Adaptive Multi-Market Trading Intelligence Engineered Around{" "}
            <span style={{ color: "#00D5EB" }}>Deterministic Capital Protection</span>
          </h1>
          <p
            style={{
              fontSize: 17,
              color: "var(--cy-text-secondary)",
              maxWidth: 720,
              margin: "0 auto 30px",
              lineHeight: 1.65,
            }}
          >
            Combine 43-pair Forex coverage, CYRVANTA Radar multi-timeframe scanning, macroeconomic
            blackout awareness, read-only AI market research, and a non-bypassable 17-rule Risk
            Engine — adaptive from $10 micro demo accounts to institutional desks.
          </p>
          <div style={{ display: "flex", justifyContent: "center", flexWrap: "wrap", gap: 12 }}>
            <Link href="/auth/register" className="cy-btn cy-btn-primary" style={{ padding: "12px 24px", fontSize: 15 }}>
              Get Started <ArrowRight size={16} />
            </Link>
            <Link href="/dashboard" className="cy-btn cy-btn-secondary" style={{ padding: "12px 24px", fontSize: 15 }}>
              Explore Platform
            </Link>
            <Link href="/auth/login" className="cy-btn cy-btn-secondary" style={{ padding: "12px 22px", fontSize: 15 }}>
              Sign In
            </Link>
          </div>
          <p style={{ marginTop: 18, fontSize: 12, color: "var(--cy-text-muted)" }}>
            Provisional brand status · Demo trading environment only · No guaranteed-profit claims
          </p>
        </div>

        {/* 4. Platform Preview (Explicitly Labeled Demonstration Data) */}
        <div style={{ maxWidth: 1080, margin: "44px auto 0" }}>
          <div className="cy-card" style={{ borderColor: "rgba(0,213,235,0.35)", boxShadow: "var(--cy-glow-cyan)" }}>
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
              <span style={{ fontWeight: 700, fontSize: 14 }}>CYRVANTA Trading Command Preview</span>
              <span className="cy-badge cy-badge-amber">ILLUSTRATIVE DEMO PREVIEW — NOT REAL PERFORMANCE</span>
            </div>
            <div className="cy-grid-4 cy-tabular">
              <div className="cy-card-elevated">
                <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>ADAPTIVE DEMO EQUITY</div>
                <div style={{ fontSize: 22, fontWeight: 800, marginTop: 4 }}>$10 – $100K+</div>
                <div style={{ fontSize: 11.5, color: "#00D5EB" }}>Nano / Cent / Standard Scaling</div>
              </div>
              <div className="cy-card-elevated">
                <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>FOREX UNIVERSE</div>
                <div style={{ fontSize: 22, fontWeight: 800, marginTop: 4 }}>43 Pairs</div>
                <div style={{ fontSize: 11.5, color: "#4ade80" }}>7 Majors · 21 Minors · 15 Exotics</div>
              </div>
              <div className="cy-card-elevated">
                <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>RISK ENGINE GATE</div>
                <div style={{ fontSize: 22, fontWeight: 800, marginTop: 4, color: "#4ade80" }}>17 Rules</div>
                <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Server-Side · Kill-Switch</div>
              </div>
              <div className="cy-card-elevated">
                <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>STRATEGY ARENA</div>
                <div style={{ fontSize: 22, fontWeight: 800, marginTop: 4 }}>3 Engines</div>
                <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Trend · Mean Rev · Breakout</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 3. Product Introduction & 5. Market Coverage */}
      <section id="coverage" style={{ maxWidth: 1180, margin: "0 auto", padding: "64px 20px" }}>
        <div style={{ marginBottom: 28 }}>
          <span className="cy-badge cy-badge-cyan">COMPLETE MARKET COVERAGE</span>
          <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 30, margin: "10px 0 8px" }}>
            Full 43-Pair Forex Architecture + Multi-Asset Readiness
          </h2>
          <p style={{ color: "var(--cy-text-secondary)", maxWidth: 740, margin: 0, lineHeight: 1.6 }}>
            CYRVANTA separates canonical pair classification from live broker availability via
            automatic prefix/suffix discovery (`EURUSDm`, `EURUSD.raw`, `GBPUSD_i`), with clean
            extensibility for Gold, Global Indices, and future regulated Digital Assets.
          </p>
        </div>

        <div className="cy-grid-3">
          <div className="cy-card">
            <Globe2 size={22} color="#00D5EB" />
            <h3 style={{ margin: "12px 0 6px" }}>7 Major Pairs</h3>
            <p style={{ fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.6 }}>
              EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD — core institutional liquidity
              with tight spread validation and M15/H4 directional context.
            </p>
          </div>
          <div className="cy-card">
            <BarChart3 size={22} color="#1E6BF1" />
            <h3 style={{ margin: "12px 0 6px" }}>21 Minor / Cross Pairs</h3>
            <p style={{ fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.6 }}>
              Full EUR, GBP, AUD, NZD, CAD, CHF, and JPY crosses powered by live Relative Currency
              Strength rankings and rolling correlation monitoring.
            </p>
          </div>
          <div className="cy-card">
            <Activity size={22} color="#F59E0B" />
            <h3 style={{ margin: "12px 0 6px" }}>15 Exotic Pairs & Discovery</h3>
            <p style={{ fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.6 }}>
              USDTRY, USDZAR, USDMXN, USDSGD, USDPLN, USDSEK, USDNOK, USDCNH and more — plus
              automatic discovery of extra crosses offered by your connected broker.
            </p>
          </div>
        </div>
      </section>

      {/* 6. CYRVANTA Radar, 7. AI & Market Intelligence, 8. Strategy Coordination, 9. Risk Management */}
      <section
        id="radar"
        style={{
          background: "rgba(13, 30, 54, 0.45)",
          borderTop: "1px solid var(--cy-border-subtle)",
          borderBottom: "1px solid var(--cy-border-subtle)",
          padding: "64px 20px",
        }}
      >
        <div style={{ maxWidth: 1180, margin: "0 auto" }} className="cy-grid-2">
          <div className="cy-card">
            <Radar size={24} color="#00D5EB" />
            <h3 style={{ margin: "12px 0 8px", fontSize: 20 }}>CYRVANTA RADAR Scanner</h3>
            <p style={{ color: "var(--cy-text-secondary)", fontSize: 14, lineHeight: 1.6 }}>
              Holographic multi-pair scanner spanning M15 through D1. Detects trends, breakouts,
              mean-reversion stretches, volatility expansions, and price anomalies using strictly
              verified data — never fabricating signals when feeds are stale or disconnected.
            </p>
          </div>

          <div className="cy-card">
            <Sparkles size={24} color="#00D5EB" />
            <h3 style={{ margin: "12px 0 8px", fontSize: 20 }}>Read-Only AI Market Analyst</h3>
            <p style={{ color: "var(--cy-text-secondary)", fontSize: 14, lineHeight: 1.6 }}>
              Explains market regimes, macroeconomic calendar events, rejected risk decisions, and
              personal journal history while strictly separating verified data facts from advisory
              interpretation. Cannot execute trades or edit risk limits.
            </p>
          </div>

          <div className="cy-card">
            <Cpu size={24} color="#1E6BF1" />
            <h3 style={{ margin: "12px 0 8px", fontSize: 20 }}>Strategy Coordination & Arena</h3>
            <p style={{ color: "var(--cy-text-secondary)", fontSize: 14, lineHeight: 1.6 }}>
              Compare Trend Following, Mean Reversion, and Breakout on identical out-of-sample
              datasets with realistic spread, commission, and slippage drag, plus causal trade
              replay and volatility shock testing in the Simulation Laboratory.
            </p>
          </div>

          <div id="risk" className="cy-card" style={{ borderColor: "rgba(239, 68, 68, 0.35)" }}>
            <ShieldCheck size={24} color="#22C55E" />
            <h3 style={{ margin: "12px 0 8px", fontSize: 20 }}>Independent 17-Rule Risk Engine</h3>
            <p style={{ color: "var(--cy-text-secondary)", fontSize: 14, lineHeight: 1.6 }}>
              Enforces Manual, Assisted, and Autonomous permissions, fixed-fractional sizing down to
              $10, daily loss & drawdown caps, currency concentration, correlation limits, economic
              blackout windows, reconciliation halts, and instant Emergency Stop.
            </p>
          </div>
        </div>
      </section>

      {/* 10. Product Features & 12. Security and Transparency */}
      <section style={{ maxWidth: 1180, margin: "0 auto", padding: "64px 20px" }}>
        <div className="cy-grid-2">
          <div>
            <span className="cy-badge cy-badge-green">SECURITY & TRANSPARENCY</span>
            <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 28, margin: "12px 0 10px" }}>
              Built Like Financial Infrastructure from Day One
            </h2>
            <p style={{ color: "var(--cy-text-secondary)", lineHeight: 1.65, fontSize: 14.5 }}>
              Security is engineered at every boundary: bcrypt passwords, RFC-6238 TOTP MFA,
              server-tracked revocable sessions, brute-force lockout, 7-tier RBAC, strict tenant
              workspace isolation, Fernet-encrypted write-only broker credentials, and a 7-point
              immutable trade audit trail.
            </p>
          </div>
          <div className="cy-card" style={{ display: "grid", gap: 10, fontSize: 13.5 }}>
            {[
              "TradingView live multi-pair charts + offline CYRVANTA candle fallback",
              "Economic Intelligence Centre with DST timezone conversion & pre/post blackouts",
              "Global Sessions (Sydney, Tokyo, London, NY), Currency Strength, Heatmap & Correlations",
              "System Observatory monitoring verified DB, broker, feed freshness & latency",
              "Zero credential exposure in frontend bundles or application logs",
            ].map((feat) => (
              <div key={feat} style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
                <CheckCircle2 size={16} color="#00D5EB" style={{ marginTop: 2, flexShrink: 0 }} />
                <span>{feat}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 11. Subscription Information */}
      <section
        id="subscriptions"
        style={{
          background: "rgba(13, 30, 54, 0.45)",
          borderTop: "1px solid var(--cy-border-subtle)",
          borderBottom: "1px solid var(--cy-border-subtle)",
          padding: "64px 20px",
        }}
      >
        <div style={{ maxWidth: 1180, margin: "0 auto" }}>
          <div style={{ textAlign: "center", marginBottom: 32 }}>
            <span className="cy-badge cy-badge-cyan">SUBSCRIPTION ARCHITECTURE</span>
            <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 30, margin: "10px 0 8px" }}>
              Configurable SaaS Tiers
            </h2>
            <p style={{ color: "var(--cy-text-secondary)", margin: 0, fontSize: 14 }}>
              Commercial pricing is configurable and currently in Demo Trial mode — no live payment gateway active.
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
                  <h3 style={{ margin: "12px 0 4px", fontSize: 20 }}>{tier.name}</h3>
                  <div style={{ fontSize: 12, color: "var(--cy-text-muted)", marginBottom: 14 }}>
                    Pricing TBD · Demo Trial Available
                  </div>
                  <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8, fontSize: 13 }}>
                    {tier.items.map((item) => (
                      <li key={item} style={{ display: "flex", gap: 8, color: "#CBD5E1" }}>
                        <Lock size={13} color="#00D5EB" style={{ marginTop: 3, flexShrink: 0 }} />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <Link
                  href="/auth/register"
                  className={`cy-btn ${tier.featured ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ width: "100%", marginTop: 18 }}
                >
                  Start Demo Trial
                </Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 13. FAQ & 14. Contact / Support */}
      <section id="faq" style={{ maxWidth: 960, margin: "0 auto", padding: "64px 20px" }}>
        <h2 style={{ fontFamily: "var(--cy-font-display)", fontSize: 28, textAlign: "center", marginBottom: 24 }}>
          Frequently Asked Questions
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
                  padding: "16px 18px",
                  textAlign: "left",
                  fontSize: 15,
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
                <div style={{ padding: "0 18px 16px", fontSize: 13.5, color: "var(--cy-text-secondary)", lineHeight: 1.6 }}>
                  {item.a}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="cy-card" style={{ marginTop: 36, textAlign: "center" }}>
          <h3 style={{ margin: "0 0 8px" }}>Contact & Engineering Support</h3>
          <p style={{ margin: "0 0 14px", color: "var(--cy-text-secondary)", fontSize: 13.5 }}>
            Questions about broker adapter integrations, commercial data feeds, or workspace onboarding?
          </p>
          <div style={{ display: "flex", justifyContent: "center", gap: 10, flexWrap: "wrap" }}>
            <Link href="/dashboard" className="cy-btn cy-btn-primary">
              Launch Demo Platform
            </Link>
            <Link href="/legal" className="cy-btn cy-btn-secondary">
              Review Legal & Risk Disclosures
            </Link>
          </div>
        </div>
      </section>

      {/* 15. Legal Footer */}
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
          <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
            <Link href="/legal">Terms of Service</Link>
            <Link href="/legal">Privacy Policy</Link>
            <Link href="/legal">Cookie Policy</Link>
            <Link href="/legal">Risk Disclosure</Link>
            <Link href="/legal">Automated Trading Disclosure</Link>
            <Link href="/legal">Broker Agreement</Link>
          </div>
        </div>
        <p style={{ maxWidth: 1180, margin: "16px auto 0", fontSize: 11.5, lineHeight: 1.6 }}>
          <strong>Risk Warning:</strong> Trading foreign exchange and leveraged financial instruments
          carries a high level of risk and may not be suitable for all investors. CYRVANTA is a
          software engineering and quantitative research platform operating in DEMO mode. All policy
          documents are drafts awaiting legal counsel review. Brand name CYRVANTA is provisional.
        </p>
      </footer>
    </div>
  );
}

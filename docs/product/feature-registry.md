# CYRVANTA Feature Registry & Priority Matrix

Priority levels:
- **P0**: Critical reliability, trading safety, or security control.
- **P1**: High-value core product enhancement.
- **P2**: Advanced quantitative research and innovation.
- **P3**: Long-term commercial & enterprise expansion.

Audit classification: **A** (Verified) · **B** (Needs improvement) · **C** (Partially implemented) · **D** (Implemented in V2.0 now) · **E** (Future release).

| Feature | Domain | Priority | Pre-V2 | V2.0 Status | Notes |
| :--- | :--- | :---: | :---: | :---: | :--- |
| Deterministic Risk Engine & Kill-Switch | Risk | **P0** | A | **A (Enhanced)** | Added currency concentration, correlation, event blackout & `$10` adaptive sizing |
| Adaptive Micro-Capital Sizing (`$10+`) | Risk / Portfolio | **P0** | D | **A** | Supports `standard`/`mini`/`micro`/`nano`/`cent` modes + explicit broker lot-floor warning |
| IAM (MFA, Sessions, Email Verify, Reset, Lockout) | Security | **P0** | C | **A** | Server-side session revocation (`jti`), RFC-6238 TOTP MFA, brute-force lockout, 7 RBAC roles |
| Multi-Tenant Isolation & Legal Consent Framework | Security / Legal | **P0** | C | **A** | Eligibility (age/country), consent version tracking, 7 draft policy docs |
| System Observatory (5-State Health & Latency) | Operations | **P0** | D | **A** | Real DB/broker/data-freshness/error telemetry; never fakes `operational` |
| Complete 43-Pair Forex Universe & Symbol Mapper | Market Coverage | **P1** | C | **A** | 7 Majors, 21 Minors, 15 Exotics, auto broker prefix/suffix normalization & availability flags |
| CYRVANTA RADAR (Multi-Pair Scanner) | Intelligence | **P1** | D | **A** | M15–D1 scan, Start/Pause/Resume, deduplicated ranked opportunities, holographic UI |
| Economic Calendar & News Intelligence | Macro Data | **P1** | D | **A** | TE & FMP adapters + demo fallback, DST timezones, blackout controls, verified vs unverified news |
| Global Market Intelligence | Intelligence | **P1** | D | **A** | Sessions/Overlaps, Currency Strength Matrix, Heatmap, Correlation Observatory, Liquidity Watch |
| AI Market Analyst (Read-Only) | AI Research | **P1** | D | **A** | Tenant-scoped Q&A & reports strictly separating `verified_facts` vs `generated_interpretation` |
| Multi-Strategy Suite (Trend, Mean Rev, Breakout) | Strategies | **P1** | B | **A** | 3 versioned causal strategies; none enters autonomous mode without explicit authorization |
| Strategy Competition Arena | Research | **P2** | D | **A** | Identical-data, realistic-cost IS/OOS multi-strategy ranking with drawdown penalty |
| Market Simulation Laboratory | Research | **P2** | D | **A** | Bar-by-bar replay timeline, sizing/SL/cost scenarios, volatility shock stress tests |
| Trading Intelligence Journal (Replay & Attribution) | Analytics | **P1** | B | **A** | Search/filter, 7-pt timeline, attribution by strategy/symbol/regime |
| Public Homepage & Full Motion-Engineered Web UI | Frontend | **P1** | C | **A** | 15-section homepage, TradingView charting, Startup Sequence, Radar, 5-tab mobile nav |
| Subscription Architecture (4 Configurable Tiers) | SaaS | **P1** | C | **A** | `Explorer`, `Professional`, `Advanced`, `Enterprise` + `BillingProviderAdapter` (no paid billing active) |
| Portfolio Optimization Research | Quantitative | **P2** | E | **E** | Planned Phase 7 (Mean-Variance / Risk-Parity multi-asset allocation) |
| Live Multi-Broker Expansion (FIX/REST/MT5 Live) | Execution | **P3** | E | **E** | Planned Phase 7 after forward demo certification |
| Commodities, Indices & Digital Assets Live Feeds | Markets | **P3** | E | **E** | Architecture & registry ready; live feeds deferred to Phase 7 |
| Desktop App (Tauri) & Native Mobile App | Clients | **P3** | E | **E** | `apps/desktop/` reserved for Phase 7 |
| Team Workspaces & Enterprise SSO Administration | Enterprise | **P3** | E | **E** | Planned Phase 7B |

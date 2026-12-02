# CYRVANTA Audit — Missing Features Inventory (Class D)

The following capabilities requested in the **V2.0 Advanced Intelligence Directive** and the **Market Coverage, Identity, Account Management & Homepage Expansion** were **not yet implemented** in v0.1.0:

| # | Area | Missing Feature | Priority | Planned V2 Target |
| :---: | :--- | :--- | :---: | :--- |
| 1 | Forex Coverage | Complete 43-pair FX universe (7 Majors, 21 Minors/Crosses, 15 Exotics) | P1 | V2.0 Stage 2 |
| 2 | Broker Discovery | Automatic broker symbol discovery, canonical normalization, prefix/suffix mapping (`EURUSDm`, `EURUSD.raw`) | P0 | V2.0 Stage 2 |
| 3 | Micro-Capital Adaptation | Adaptive sizing for small accounts down to **`$10`** (cent/nano/unit-based lot modes + explicit min-lot capital warnings) | P0 | V2.0 Stage 2 |
| 4 | Strategies | Validated **Mean Reversion** (`v1.0.0`) & **Breakout** (`v1.0.0`) strategies | P1 | V2.0 Stage 3 |
| 5 | Research | **Strategy Competition Arena** (multi-strategy identical-dataset OOS comparison) | P1 | V2.0 Stage 3 |
| 6 | Research | **Market Simulation Laboratory** (historical replay timeline, cost/SL/sizing scenarios, market shock stress testing) | P2 | V2.0 Stage 3 |
| 7 | Economic Calendar | **CYRVANTA Economic Intelligence Centre** (`trading/economic_calendar/`) with Trading Economics & FMP adapters, DST timezone conversion, countdowns, and pre/post-event blackout windows | P1 | V2.0 Stage 4 |
| 8 | News Intelligence | `trading/news_intelligence/` with verified vs unverified source separation & instrument exposure tagging | P1 | V2.0 Stage 4 |
| 9 | Global Markets | Trading Sessions (Sydney/Tokyo/London/NY + overlaps), Currency Strength Matrix, Market Heatmap, Correlation Observatory, Liquidity Watch | P1 | V2.0 Stage 4 |
| 10 | CYRVANTA Radar | Multi-pair, multi-timeframe (`M15`–`D1`) holographic scanner with real analysis, deduplication, ranked opportunities, and Pause/Resume/Filter controls | P1 | V2.0 Stage 4 & 8 |
| 11 | AI Analyst | Strictly read-only, tenant-scoped **AI Market Analyst** separating `verified_facts` from `generated_interpretation` | P1 | V2.0 Stage 5 |
| 12 | Advanced Risk | Currency concentration risk, rolling correlation overlap risk, strategy-specific exposure, economic-event blackout enforcement | P0 | V2.0 Stage 5 |
| 13 | System Observatory | Centralized infrastructure monitor (DB/broker/feed latency, freshness, error rates, honest 5-state health model) | P0 | V2.0 Stage 5 |
| 14 | IAM & Security | Logout/session revocation, email verification, password reset, RFC-6238 TOTP MFA, brute-force lockout, account recovery/suspension/deletion, Google OAuth hook, 7 RBAC roles | P0 | V2.0 Stage 6 |
| 15 | Account Policies | Minimum age, jurisdiction restrictions, sanctions/KYC hooks, legal consent versioning, 7 legal policy draft documents | P0 | V2.0 Stage 6 |
| 16 | Subscriptions | 4-tier architecture (`Explorer`, `Professional`, `Advanced`, `Enterprise`), trials, upgrade/downgrade/cancel, billing adapter interface | P1 | V2.0 Stage 6 |
| 17 | Public Website | Complete 15-section unauthenticated CYRVANTA Homepage with `Get Started`, `Explore Platform`, `Sign In` CTAs | P1 | V2.0 Stage 8 |
| 18 | Full Web & Mobile UI | Authenticated Dashboard (with TradingView chart embed + offline fallback), Radar UI, Trade, Portfolio, Markets, Calendar, News, Strategies/Arena, Simulation Lab, AI Analyst, Risk Centre, Analytics/Journal, System Observatory, Account/IAM, 5-tab Mobile Nav | P1 | V2.0 Stage 8 |
| 19 | Motion Design | Startup initialization sequence, holographic Radar beam, restrained AI pathways, dashboard transitions, `prefers-reduced-motion` | P1 | V2.0 Stage 8 |

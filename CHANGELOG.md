# Changelog

All notable changes to the CYRVANTA platform are documented in this file.

## [0.2.0] — 2026-12-02 — Advanced Intelligence, Market Coverage, IAM & Full Web Platform

### Added — Stage 1 Audit & Policy Documentation
- Full project audit artifacts in `docs/audit/` (`existing-features.md`, `missing-features.md`, `incomplete-features.md`, `technical-debt.md`, `expansion-roadmap.md`).
- Product feature registry (`docs/product/feature-registry.md`), expansion roadmap (`docs/product/expansion-roadmap.md`), motion design system (`docs/design/motion-system.md`), commercial API provider registry (`docs/integrations/provider-registry.md`), 43-pair FX specification (`docs/market-coverage/forex-universe.md`), and account policy framework + 7 draft legal policy templates (`docs/account-management/`).

### Added — Complete 43-Pair Forex Universe & Adaptive `$10+` Capital Sizing
- Expanded `shared/constants/markets.py` to all **43 canonical FX pairs** (7 Majors, 21 Minors/Crosses, 15 Exotics) plus Gold (`XAUUSD`), `US500`, and `BTCUSD` registry specs.
- Implemented `BrokerSymbolMapper` (`trading/market_data/symbol_mapper.py`) supporting dynamic broker symbol discovery, prefix/suffix normalization (`EURUSDm`, `EURUSD.raw`, `FX:EURUSD`), availability vs classification separation, enable/disable flags, and custom watchlists.
- Added adaptive micro-capital position sizing (`AccountLotMode`: `standard`, `mini`, `micro`, `cent`, `nano`) in `PositionSizer` and `RiskEngine`, enabling safe risk-capped trading from **`$10.00`** demo accounts upward while honestly warning when strict `0.01`-lot brokers forbid small-account risk sizing.
- Added coherent multi-pair Forex dataset generator (`trading/market_data/multi_pair.py`) and MT5 `/symbols` discovery endpoint.

### Added — Multi-Strategy Suite, Competition Arena & Simulation Lab
- Added `MeanReversionStrategy` (`v1.0.0`), `BreakoutStrategy` (`v1.0.0`), and `MultiPairTrendFollowingStrategy` (`v2.0.0`).
- Implemented `StrategyCompetitionArena` (`trading/backtesting/competition.py`) ranking strategies by composite out-of-sample risk-adjusted score on identical datasets and realistic transaction costs.
- Implemented `MarketSimulationLab` (`trading/backtesting/simulation_lab.py`) with 4 stress scenarios (baseline, conservative sizing, stressed costs, 2.2x volatility shock) and causal visual trade-replay timeline.

### Added — CYRVANTA Radar, Economic Calendar, News & Global Market Intelligence
- Built `EconomicCalendarService` (`trading/economic_calendar/`) with replaceable adapters (`TradingEconomicsAdapter`, `FMPCalendarAdapter`, transparent `DemoReferenceCalendarProvider`), DST-aware `zoneinfo` timezone conversion, exposed instrument mapping, and Risk Engine pre/post-event blackout integration.
- Built `NewsIntelligenceService` (`trading/news_intelligence/`) strictly separating `verified_official`, `editorial_report`, and `unverified_headline` items.
- Built Global Market Intelligence (`trading/intelligence/global_markets.py`): DST-aware Sessions (Sydney/Tokyo/London/NY + overlaps), Relative Currency Strength Matrix, Market Heatmap, Rolling Correlation Observatory, and Broker Liquidity Watch (explicitly distinguishing broker tick counts from centralized volume).
- Built `CyrvantaRadar` (`trading/intelligence/radar.py`): real-data multi-pair/multi-timeframe (`M15`–`D1`) scanner with Start/Pause/Resume, deduplication, anomaly detection, honest disconnected/stale reporting, and polar holographic UI coordinates.

### Added — AI Analyst, Advanced Risk, System Observatory & Enhanced Journal
- Built strictly read-only, tenant-scoped `AIMarketAnalyst` (`trading/intelligence/ai_analyst.py`) separating `verified_facts` from `generated_interpretation`.
- Upgraded `RiskEngine` to **17 deterministic server-side rules** (added currency concentration, strategy exposure, rolling correlation conflict, and economic blackout gates).
- Built `SystemObservatory` (`backend/observatory/monitor.py`) tracking real DB/broker/data-freshness/API latency/error rates across an honest 5-state health model (`operational`, `degraded`, `disconnected`, `maintenance`, `critical_failure`).
- Built `TradingIntelligenceJournal` (`trading/analytics/journal.py`) with search/filtering, performance attribution, and 5-step replayable trade timelines.

### Added — Full IAM, Policies, 7 Roles & 4-Tier Subscriptions
- Upgraded IAM (`backend/authentication/`, `backend/api/routes/auth.py`): server-tracked revocable JWT sessions (`jti`), logout, device revocation, email verification, password reset, RFC-6238 TOTP MFA, brute-force account lockout, admin suspension, self-service account deletion, Google OAuth status hook, 7 RBAC roles, age/country eligibility & legal consent tracking, and 4 configurable subscription tiers (`Explorer`, `Professional`, `Advanced`, `Enterprise`) with `DemoNoOpBillingAdapter`.
- Expanded FastAPI API from 26 to **68 OpenAPI endpoints**.

### Added — Public Homepage, Motion Design & Full Responsive Next.js 15 UI (`apps/web/`)
- Built complete 15-section unauthenticated CYRVANTA Homepage (`/`), Auth flows (`/auth/login`, `/auth/register`, `/legal`), real diagnostic `StartupSequence`, and responsive `AppShell` with desktop sidebar + exact 5-tab Mobile Bottom Navigation (`Home`, `Radar`, `Trade`, `Portfolio`, `Account`) + secondary drawer.
- Integrated **TradingView Advanced Chart Widget** + offline built-in SVG Candlestick/EMA chart fallback across `/dashboard` and `/trade`.
- Built interactive pages for `/dashboard`, `/radar` (holographic circular scanner with offscreen & `prefers-reduced-motion` pausing), `/trade`, `/portfolio`, `/markets`, `/calendar`, `/news`, `/strategies`, `/simulation`, `/analyst`, `/risk`, `/analytics`, `/observatory`, `/account`, and `/settings`.
- Added one-command local launcher `scripts/dev_start.sh`.

---

## [0.1.0] — 2026-12-02 — Initial Platform Foundation (Phases 0–6A)
- Initialized CYRVANTA monorepo, EUR/USD M15/H4 Trend Following strategy, 13-rule Risk Engine, Simulated Demo & Windows MT5 Bridge adapters, cost-aware Backtester, FastAPI v1 (26 endpoints), Docker/CI configs, and full baseline test suite (32 tests).

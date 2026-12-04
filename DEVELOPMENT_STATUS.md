# CYRVANTA Development Status

**Last Updated**: 2026-12-04  
**Version**: `1.1.0` (Institutional Release + Additive Multi-Strategy Voting, Drawdown Throttle, Tap-to-Trade & Specialist Desks)  
**Trading Environment**: `DEMO` only (`CYRVANTA_ALLOW_LIVE_TRADING=false`)

---

## Release & Phase Status

| Milestone | Scope | Status | Verification |
| :--- | :--- | :--- | :--- |
| **v0.1.0 (Phases 0–6A)** | Architecture, EUR/USD M15/H4 Trend Following, 13-rule Risk Engine, MT5 Bridge, Backtester, FastAPI Core | **Completed** | 32/32 baseline tests passing |
| **v0.2.0 – v0.2.2** | Multi-Provider Failover, Verified Strategy Passport, Regime Meta-Allocator, Monte Carlo Survival, Devil's Advocate, English Guardrails, CSV Walk-Forward, WebSockets, 24/7 Daemon, Multi-Broker, DB Runtime Persistence, UX Audit | **Completed** | 49/49 pytest; 7/7 frontend tests |
| **v1.0.0 Institutional Launch-Readiness** | 112 Global Instruments (zero `insufficient_data`), Multi-Strategy A+/A/B Confluence & One-Click Radar, Top Global Brokers (**IC Markets, Pepperstone, FP Markets, Tickmill, XM, HFM**) + Symbol Import, **3 Rival Innovations** (Broker X-Ray, Cross-Asset Correlation Shield, Trade Autopsy + Prop-Firm Shield), Continue with Google OAuth 2.0, TradingView Webhooks, Tick-Level Replay, Simulated Demo DB Persistence, Redis Distributed Scaling + Docker Worker, Favicon, Desktop Sidebar Fix, Institutional Copy Sweep & Go-Live Readiness Gate | **Completed** | 52/52 pytest; 10/10 frontend UX/security/copy tests; 0 Ruff; 0 Mypy; 24/24 Next.js routes |
| **v1.1.0 Target-Spec Additive Upgrade** | Expanded SMC (Order Blocks/Sweeps/PDH-PDL) & News/Fundamental strategies, Multi-Timeframe Weighted Voting Engine & Hard Pre-Trade Gates, Optional Adaptive Learner (`0.40×–1.35×` + auto-bench), Automatic Drawdown Throttle (`100%→40%` past 2% DD + gradual recovery), Non-USD Account Sizer + Open-SL Cap + Loss-Streak Pause, Tap-to-Trade Parser/Builder (`/trade?tap=...`) with Alias Resolver & Mandatory Confirmation, 6 Specialist Desks (Demo/Live isolated + auto-rest), Performance-Aware Motion (`Full/Lite/Off`) + KPI Count-Up | **Completed** | 58/58 pytest; 11/11 frontend UX/security/motion tests; 0 Ruff; 0 Mypy; 24/24 Next.js routes |
| **v1.1.1 Production-Hardening & Audit Cleanup** | Legacy DB additive column auto-upgrade (`session.py`), Multi-asset public calculator `reference_price` fix (`XAUUSD/US100/BTCUSD`), Docker Compose/Worker/Web production container & legal-policy copy fixes, `/health/live`, WS revoked-session enforcement & DB hydration, bounded rate-limiter GC + `Retry-After` + HSTS/Permissions-Policy, React `error.tsx` + `not-found.tsx` + Next.js headers + silent refresh-token rotation, README refresh & Rival Innovations Audit | **Completed** | **62/62 pytest**; **12/12 frontend UX/hardening tests**; 0 Ruff; 0 Mypy (133 files); 24/24 Next.js production routes |
| **External Commercial Pre-Launch Gates** | Real 30–90 day MT5 / OANDA Demo soak certification, PostgreSQL+Redis+TLS cloud deploy with rotated secrets, paid commercial data & Stripe live activation, live Chromium desktop/mobile browser console audit (Playwright/DevTools), attorney legal policy sign-off & `CYRVANTA` trademark registration | **Externally Gated** | Tracked programmatically at `GET /api/v1/system/readiness` & `docs/audit/final-launch-readiness-audit.md` |

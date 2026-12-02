# CYRVANTA V2.0 Expansion Roadmap & Implementation Order

## Release Plan

| Release | Stage(s) | Scope | Complexity |
| :--- | :--- | :--- | :--- |
| **v0.1.0 (Completed)** | Phases 0–6A | Core monorepo, EUR/USD M15/H4 Trend Following, Risk Engine, Execution, Backtester, FastAPI v1, Minimal Web Scaffold | Baseline |
| **v0.2.0 (Current Expansion)** | Stages 1–11 | **Full Audit & Docs**, **43-Pair FX Universe + Symbol Mapper + `$10` Adaptive Sizing**, **Mean Reversion & Breakout Strategies**, **Strategy Competition Arena & Simulation Lab**, **Economic Calendar & News Intelligence (TE/FMP adapters)**, **Global Markets (Sessions, Currency Strength, Heatmap, Correlations, Liquidity)**, **CYRVANTA Radar**, **Read-Only AI Market Analyst**, **Advanced Risk & System Observatory**, **Full IAM (MFA, Sessions, Verification, Reset, 7 Roles, Account Policies, Legal Drafts, 4-Tier Subscriptions)**, **Public Homepage + Full Motion-Engineered Next.js Dashboard & Mobile UI with TradingView Charting** | High |
| **v0.3.0 (Phase 7A)** | Live Demo Certification | Real multi-year broker historical datasets, Windows MT5 terminal forward demo testing (30–90 days), WebSocket live tick streaming | High |
| **v1.0.0 (Phase 7B)** | Commercial Launch | Legal/regulatory sign-off, paid billing provider integration (Stripe/Paddle), Gold/Indices/Digital Assets live feeds, Tauri desktop app, enterprise SSO | Very High |

## Security & Compatibility Risks Mitigated
1. **Backward Compatibility**: All 26 v0.1.0 API paths and all 32 existing tests remain intact and passing. Legacy roles (`user`, `trader`) map cleanly onto the expanded 7-role RBAC hierarchy.
2. **External API Protection**: Trading Economics and FMP API keys reside exclusively in backend environment variables; frontend communicates only with CYRVANTA `/api/v1` endpoints.
3. **Zero Fake Claims**: Demo/synthetic datasets and demo reference calendars carry explicit `data_source` tags; System Observatory verifies real DB/broker/feed states before showing `operational`.
4. **Risk Boundary Preserved**: Neither CYRVANTA Radar nor AI Market Analyst can submit orders or weaken server-side `RiskEngine` limits.

# CYRVANTA Product & Engineering Roadmap

| Phase | Milestone | Scope & Exit Criteria | Status |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Project Discovery | Inspect folder, verify OS/Python/Node/Docker/Git toolchains, confirm zero conflicts | Completed |
| **Phase 1** | Architecture & Initialization | Monorepo layout, dependency management, environment templates, full docs, design specifications | Completed |
| **Phase 2** | Core Foundation | Shared domain models, validated config, structured JSON logging, SQLAlchemy DB layer, Alembic setup, health checks | Completed |
| **Phase 3** | Trading Foundation | Market data models & validator (stale-data, spread), isolated MT5 bridge + Simulated Demo adapter, Market Intelligence regime detector, EUR/USD M15/H4 Trend Following strategy | Completed |
| **Phase 4** | Risk & Execution | Independent deterministic Risk Engine, position sizing, order state machine, bounded retries, slippage tracking, reconciliation, emergency stop, 7-point trade audit trail | Completed |
| **Phase 5** | Research & Validation | Look-ahead-free backtester with spread/commission/slippage, Risk Engine integration, out-of-sample split evaluation, analytics engine, reproducible CLI reports | Completed |
| **Phase 6A** | Backend SaaS APIs & Minimal Web Scaffold | FastAPI REST APIs, JWT auth, RBAC, multi-tenant workspaces, encrypted broker credentials, rate limiting, minimal Next.js scaffold & design tokens | Completed |
| **Phase 6B** | Interactive Web Dashboard Implementation | Screen-by-screen Next.js UI matching `docs/design/screen-specifications.md` | **Pending Product Owner Design Approval** |
| **Phase 7** | Multi-Asset, Multi-Broker & Enterprise Expansion | Gold/Indices/Digital Assets, Mean Reversion & Breakout strategies, live Windows MT5 terminal certification, Tauri desktop app, Stripe/billing subscriptions, enterprise SSO & observability | Planned |

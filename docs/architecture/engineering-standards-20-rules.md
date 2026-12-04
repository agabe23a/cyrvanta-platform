# CYRVANTA — 20 Permanent Engineering & Product Standards

> **Binding Standard**: These 20 rules are permanent engineering governance laws for the CYRVANTA platform. Every pull request, architectural update, strategy release, and UI change MUST comply with all 20 rules.

| # | Rule | Concrete Engineering Enforcement in CYRVANTA |
| :---: | :--- | :--- |
| 1 | **Security First** | `bcrypt` password hashing, `Fernet` encryption for broker/MFA secrets, automatic JSON log redaction, security headers, brute-force lockout, server-tracked revocable JWT sessions. |
| 2 | **No Fake Data** | Never display fabricated market prices, invented signals, fake win rates, or unverified `operational` statuses. Offline/demo datasets carry explicit `demo` / `demo_reference` provenance badges. |
| 3 | **Risk Management First** | Independent 20-rule server-side `RiskEngine` gates every order; `ExecutionEngine` rejects forged or unverified approvals. |
| 4 | **Demo Before Live** | `CYRVANTA_TRADING_ENVIRONMENT=demo` and `CYRVANTA_ALLOW_LIVE_TRADING=false` enforced at config, broker, and Risk Engine layers. |
| 5 | **User Authorization** | `MANUAL` and `ASSISTED` modes require explicit `approved_by_user_id`; `AUTONOMOUS` requires explicit opt-in per strategy. Live execution requires separate audited production release approval. |
| 6 | **Clean Architecture** | Strict separation across `apps/web` (UI), `backend/` (FastAPI SaaS), `trading/` (pure domain & quant core), `shared/` (models/schemas/utilities), and `backend/database/` (ORM/migrations). |
| 7 | **Reusable Components** | Shared React primitives (`AppShell`, `CyrvantaLogo`, `CyrvantaLoader`, `TradingViewChart`, `CyrvantaRadarWidget`, `EmergencyStopPanel`) and modular Python engines without code duplication. |
| 8 | **Mobile Responsive** | Verified responsive grids across mobile (`<768px` with 5-tab bottom nav), tablet (`768–1199px`), and desktop (`≥1200px`). |
| 9 | **Fast Performance** | Vectorized/precomputed causal indicators, GPU-composited animations, offscreen `IntersectionObserver` pausing, `prefers-reduced-motion`, lightweight static-compiled Next.js bundles. |
| 10 | **Error Handling** | Typed domain exception hierarchy (`CyrvantaError` subclasses), structured JSON error payloads, graceful UI error banners and retry paths. |
| 11 | **Automatic Testing** | Multi-level automated suite (unit, strategy, risk, execution failure, backtest, security/IAM, API integration) plus `ruff`, `mypy`, `tsc --noEmit`, and `next build`. |
| 12 | **No Broken Features** | Every button, tab, form, download, modal, and navigation link is wired to verified backend logic or explicitly marked `Planned (Phase 7)`—never dead placeholders. |
| 13 | **Database Integrity** | SQLAlchemy 2.0 typed schema, foreign-key constraints, unique idempotency keys (`client_order_id`), Alembic migrations, backup/restore procedures. |
| 14 | **Authentication Protection** | Email verification, password reset revoking all sessions, RFC-6238 TOTP MFA, brute-force account lockout (`423`), multi-device session revocation, rate limiting. |
| 15 | **Broker Compatibility** | `BrokerSymbolMapper` dynamically discovers broker symbols, prefix/suffix variants, lot steps, contract sizes, spreads, and availability—never assuming every pair exists on every broker. |
| 16 | **Accurate Scanner** | `CyrvantaRadar` scans enabled, broker-available Majors, Minors, and Exotics using real strategy/regime math and explicitly reports stale or disconnected feeds. |
| 17 | **Audit Everything** | 7-point `TradeAuditRecord` for every accepted/rejected trade intent + `SecurityAuditLogModel` for logins, broker edits, mode changes, risk edits, and Emergency Stops. |
| 18 | **Easy Maintenance** | Consistent naming, concise modular files, strict typing, ADRs (`DECISIONS.md`), synchronized `CHANGELOG.md` and `DEVELOPMENT_STATUS.md`. |
| 19 | **Controlled Updates** | Inspect existing files before edits, preserve backward-compatible API contracts and tests, never delete user files without approval. |
| 20 | **Production Quality** | Every shipped feature is verified against security, tests, docs, and honest release readiness disclosures. |

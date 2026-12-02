# Changelog

All notable changes to the CYRVANTA platform are documented in this file.

## [0.1.0] — 2026-12-02

### Added — Phase 0: Discovery & Phase 1: Architecture Initialization
- Created CYRVANTA monorepo structure (`apps/`, `backend/`, `trading/`, `shared/`, `infrastructure/`, `tests/`, `docs/`, `scripts/`, `.github/`).
- Saved product visual reference to `docs/design/cyrvanta-product-reference.png` and authored full `docs/design/design-system.md` and `docs/design/screen-specifications.md` (pending Product Owner design approval).
- Authored complete documentation across `docs/product/`, `docs/architecture/`, `docs/trading/`, `docs/security/`, `docs/operations/`, `README.md`, and `DECISIONS.md`.
- Configured Python 3.12 packaging (`pyproject.toml`), `.gitignore`, `.env.example`, Dockerfiles, `docker-compose.yml`, Alembic migrations, and GitHub Actions CI workflow.

### Added — Phase 2: Core Foundation
- Shared domain models (`shared/models/trading.py`), market constants & instrument registry (`shared/constants/markets.py`), domain exceptions, structured JSON logging with recursive secret redaction, and Fernet credential cipher.
- Fail-fast `pydantic-settings` configuration (`backend/config.py`) enforcing `demo` trading environment by default and blocking unauthorized live trading.
- SQLAlchemy 2.0 multi-tenant ORM schema (`backend/database/models.py`) and health probes (`/health`, `/health/ready`).

### Added — Phase 3: Trading Foundation
- Market data interfaces, `DataValidator` (OHLC checks, continuity, spread limits, stale-data rejection), `SpreadMonitor`, and causal `M15 -> H4` resampling (`trading/market_data/`).
- Broker adapter abstraction (`BrokerAdapter`), `SimulatedDemoBrokerAdapter`, and Linux-safe isolated Windows MetaTrader 5 bridge (`MT5BridgeClient` + `windows_mt5_worker.py` enforcing `ACCOUNT_TRADE_MODE_DEMO`).
- Strictly causal `MarketIntelligenceEngine` (H4 trend / M15 volatility regime detection and advisory-only `AIInsight`).
- Versioned `EURUSDTrendFollowingStrategy` (v1.0.0 — M15 entry + H4 directional context) with `StrategyRegistry` and `StrategyCoordinator`.

### Added — Phase 4: Risk, Portfolio & Execution
- Independent deterministic `RiskEngine` enforcing 13 sequential pre-trade controls (Emergency Stop, New Trades Disabled, Demo Guard, Autonomy Mode permissions, Stale Data, Spread, Stop Loss & R:R, Duplicate/Cooldown, Daily Loss, Max Drawdown, Max Open Positions, Fixed-Fractional `PositionSizer`, Total & Single-Instrument Exposure caps).
- `PortfolioManager`, `PositionReconciler`, `TradeAuditLedger` (7-point traceable trade records), and `ExecutionEngine` (verified `RiskApproval` gating, bounded retries with broker idempotency check, slippage tracking, and Emergency Stop flatten controller).

### Added — Phase 5: Research, Backtesting & Analytics
- Look-ahead-free, Risk-Engine-coupled `BacktestEngine` with realistic spread, commission, and slippage cost modeling, conservative intrabar SL-before-TP resolution, chronological in-sample/out-of-sample evaluation, reproducible hashes, and Markdown/JSON report generation (`scripts/run_backtest.py`).
- `AnalyticsEngine` calculating Win Rate, Profit Factor, Expectancy, Gross vs Net P/L, Cost Drag, Max Drawdown, Sharpe, Sortino, Calmar, weekday P/L breakdown, and trading journal export.

### Added — Phase 6A: SaaS Backend APIs & Minimal Web Scaffold
- FastAPI REST APIs (`/api/v1/...`) covering JWT auth (`bcrypt` + `PyJWT`), RBAC (`user`/`trader`/`admin`), multi-tenant workspace isolation, encrypted broker connection storage, trading controls, Risk Centre endpoints, strategy toggles, analytics, backtests, and 7-point audit logs.
- Security headers and sliding-window API rate limiting middleware.
- Minimal Next.js technical scaffold (`apps/web/`) with design tokens and typed API client; full screen UI implementation intentionally held pending Product Owner approval.

# CYRVANTA Module Design

## 1. `shared/` — Cross-Cutting Domain Foundation
- `shared/models/trading.py`: Immutable dataclasses / Pydantic models for `OHLCVBar`, `Tick`, `InstrumentSpec`, `MarketRegime`, `MarketContext`, `TradeSignal`, `OrderRequest`, `RiskDecision`, `RiskApproval`, `ExecutionReport`, `Position`, `AccountSnapshot`, `TradeAuditRecord`, `BacktestCostModel`.
- `shared/constants/markets.py`: Instrument specifications (`EURUSD` pip size `0.0001`, contract size `100_000`, min/max/step lots) and enumerations (`OrderSide`, `OrderType`, `OrderStatus`, `Timeframe`, `AutonomyMode`, `TradingEnvironment`, `AssetClass`, `RiskStatus`).
- `shared/schemas/`: Versioned FastAPI request/response Pydantic schemas (`auth.py`, `trading.py`, `risk.py`, `analytics.py`).
- `shared/utilities/`: Structured JSON logger (`logging.py`), domain exception hierarchy (`exceptions.py`), Fernet credential cipher (`crypto.py`), deterministic hashing & time helpers (`time_utils.py`).

## 2. `trading/` — Quantitative, Risk & Execution Core
- `trading/market_data/`: `MarketDataProvider` interface, `DataValidator` (OHLC integrity, timestamp ordering, gap checks, max spread, **stale-data age check**), `SpreadMonitor`, `HistoricalDataStore` (CSV/deterministic EUR/USD M15 + H4 market generator & loader).
- `trading/intelligence/`: Technical indicators (`indicators.py`: EMA, ATR, ADX, RSI, slope), `MarketIntelligenceEngine` classifying market regime (`TRENDING_BULLISH`, `TRENDING_BEARISH`, `RANGING`, `HIGH_VOLATILITY`) and emitting advisory insights.
- `trading/strategies/`: `BaseStrategy` abstract class, `StrategyRegistry`, `StrategyCoordinator`, and **`EURUSDTrendFollowingStrategy`** (`eurusd_trend_following.py` v1.0.0 — H4 directional filter + M15 entry trigger).
- `trading/portfolio/`: `PortfolioManager` tracking equity, balance, realized/unrealized daily P/L, high-water mark drawdown, open positions, and notional exposure per instrument and asset class.
- `trading/risk_engine/`: `RiskEngine` (authoritative deterministic validator), `PositionSizer` (fixed fractional risk sizing), `RiskLimits`, `KillSwitchState`. Produces signed/stamped `RiskApproval` required by `ExecutionEngine`.
- `trading/brokers/`: `BrokerAdapter` abstract interface (`base.py`), `SimulatedDemoBrokerAdapter` (`simulated_demo.py`), and `mt5/` (`bridge_client.py` + `windows_mt5_worker.py` isolated Windows MT5 service).
- `trading/execution/`: `ExecutionEngine` accepting only `RiskApproval`, managing order state machine, bounded retries, slippage calculation, `PositionReconciler`, `EmergencyStopController`, and 7-point `TradeAuditLedger`.
- `trading/backtesting/`: `BacktestEngine` (strict causal bar replay, realistic spread/commission/slippage, RiskEngine enforcement, in-sample/out-of-sample split & walk-forward runner, reproducible JSON/Markdown report generator).
- `trading/analytics/`: `AnalyticsEngine` calculating Win Rate, Profit Factor, Expectancy, Sharpe, Sortino, Calmar, Max Drawdown, Cost Drag, and Trade Journal rows.

## 3. `backend/` — SaaS Application Layer
- `backend/config.py`: `pydantic-settings` configuration with fail-fast validation (enforcing `demo` default, rejecting weak secrets in production, validating numeric risk bounds).
- `backend/database/`: SQLAlchemy engine/session factory (`session.py`), declarative ORM models (`models.py`), and Alembic configuration.
- `backend/authentication/`: `bcrypt` password hashing, `PyJWT` token issuance/verification, RBAC dependency guards (`require_role`), workspace ownership checks.
- `backend/users/`, `backend/subscriptions/`, `backend/notifications/`: Workspace/user services, SaaS plan tiers & entitlements, structured notification dispatcher.
- `backend/api/`: FastAPI app factory, security headers, sliding-window rate limiter, structured exception handlers, health endpoints, and `/api/v1` routers.

# CYRVANTA

**INTELLIGENCE. PRECISION. CONTROL.**

> **Brand Status**: Provisional, subject to trademark, company-name, and domain clearance.
> **Trading Environment Policy**: Development and validation operate in **DEMO mode only**. Live real-money execution is strictly disabled by default and requires a separate, audited production approval process.
> **Disclaimer**: CYRVANTA is an algorithmic trading engineering platform. It makes no claim or guarantee of trading profitability; credibility rests on engineering discipline, transparent reporting, realistic cost modeling, and deterministic capital protection.

---

## Overview

CYRVANTA is a modular, multi-asset algorithmic trading intelligence SaaS platform designed around strict separation of concerns:

- **Market Data** (`trading/market_data/`): Normalized tick and OHLCV feeds, spread monitoring, integrity validation, and stale-data detection.
- **Market Intelligence** (`trading/intelligence/`): Market structure, multi-timeframe trend/volatility regime detection, and advisory AI insights (strictly non-authoritative).
- **Strategy Engine** (`trading/strategies/`): 6 core versioned causal strategies (**Trend Following**, **Bollinger+RSI Mean Reversion**, **Donchian Volatility Breakout**, **MACD+EMA50 Momentum**, **EMA 5/13/34 Ribbon Scalping**, and **Smart-Money Structure BOS+Fib**) competing in the Strategy Competition Arena.
- **Portfolio & Live Position Management** (`trading/portfolio/`, `trading/execution/position_manager.py`, `trading/execution/bot_runner.py`): Equity, margin, exposure, Break-Even auto-move, ratcheting Trailing Stop, Partial Take-Profit scale-out, Assisted Proposal Queue, and Autonomous Bot Orchestrator.
- **Independent Risk Engine** (`trading/risk_engine/`): Deterministic 17-rule gatekeeper enforcing adaptive `$10+` position sizing, daily loss limits, max drawdown, exposure/currency/correlation caps, economic blackouts, stale-data/spread rejection, autonomy-mode rules, duplicate-order protection, and emergency shutdown. **Strategies and AI can never bypass the Risk Engine.**
- **Execution Engine & Broker Adapters** (`trading/execution/`, `trading/brokers/`): Risk-approved order submission, bounded retries, slippage tracking, position reconciliation, 7-point traceable trade audit records, CSV/JSON exports, and an isolated **Windows MT5 Bridge Adapter** alongside a local deterministic **Simulated Demo Broker**.
- **Backtesting & Analytics** (`trading/backtesting/`, `trading/analytics/`): Look-ahead-free simulation with realistic spreads, commissions, and slippage; out-of-sample evaluation; 6-way Strategy Competition Arena; Market Simulation Laboratory; and enriched Intelligence Journal.
- **SaaS Backend** (`backend/`): FastAPI REST API (**86 OpenAPI endpoints**), JWT + revocable sessions, RFC-6238 TOTP MFA, 7-role RBAC, multi-tenant workspaces, Fernet-encrypted write-only broker credentials, rate limiting, full legal policy serving, and SQLAlchemy + Alembic persistence.
- **Web Client** (`apps/web/`): Complete Next.js 15 responsive platform (22 routes) featuring an institutional public homepage with live `$10+` calculator, compact CYRVANTA Radar + live scanned matrix, TradingView charting, unified 6-tab Settings Hub (Broker & MT5 Logins, Bot Rules, IAM, Observatory, Plans, Policies), and orbital diagnostic loading animations.
- **Permanent Engineering Standards**: Governed by the [20 Permanent CYRVANTA Engineering Standards](docs/architecture/engineering-standards-20-rules.md).

---

## Repository Structure

```text
cyrvanta-platform/
├── apps/
│   ├── web/                 # Next.js + React + TypeScript frontend (scaffolded)
│   └── desktop/             # Tauri desktop release target (Phase 7)
├── backend/                 # FastAPI SaaS application (API, auth, users, DB, subscriptions)
├── trading/                 # Core quantitative & execution domain packages
│   ├── market_data/         # Feeds, normalization, validation, stale-data checks
│   ├── intelligence/        # Regime detection & advisory insights
│   ├── strategies/          # Versioned strategies (EUR/USD M15/H4 trend-following v1)
│   ├── portfolio/           # Account state, exposure & position tracking
│   ├── risk_engine/         # Independent deterministic risk validation & kill-switch
│   ├── execution/           # Order lifecycle, slippage, reconciliation & audit trail
│   ├── brokers/mt5/         # Isolated MT5 bridge client & Windows worker + demo adapter
│   ├── backtesting/         # Cost-aware backtester & out-of-sample evaluator
│   └── analytics/           # Journal, risk-adjusted metrics & reports
├── shared/                  # Shared domain models, schemas, constants & security utilities
├── infrastructure/          # Docker, Postgres init, deployment & monitoring templates
├── tests/                   # Unit, strategy, risk, execution, backtest, security & API tests
├── docs/                    # Product, design, architecture, trading, security & ops docs
└── scripts/                 # Developer & quantitative research CLI utilities
```

---

## Quick Start (Local Development)

### 1. Create Virtual Environment & Install Dependencies

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Configure Local Environment

```bash
cp .env.example .env
# Replace CYRVANTA_JWT_SECRET_KEY and CYRVANTA_ENCRYPTION_KEY in .env
```

### 3. Run Automated Test Suite

```bash
pytest
```

### 4. Run Reproducible EUR/USD M15/H4 Backtest & Out-of-Sample Report

```bash
python scripts/run_backtest.py
```

### 5. Run CYRVANTA V2.1 (Backend + Frontend Together)

#### Option A — Single Command Launcher (Recommended)

```bash
./scripts/dev_start.sh
```

Then open **http://127.0.0.1:3000** (Institutional Homepage -> *Launch Interactive Demo Workspace* or *Settings Hub* for MT5 Demo logins).

#### Option B — Separate Terminals (Full Control)

Terminal 1 — FastAPI Backend (`:8000`, 86 OpenAPI endpoints):

```bash
source .venv/bin/activate
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2 — Next.js 15 Web Application (`:3000`):

```bash
cd apps/web
npm install   # first time only
npm run dev
```

API docs & health probes:
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health: `GET http://127.0.0.1:8000/health` and `GET http://127.0.0.1:8000/health/ready`

---

## Important Note on MetaTrader 5 (MT5)

The official Python `MetaTrader5` library operates exclusively against a Windows MT5 terminal. On Linux development and production servers, CYRVANTA isolates MT5 behind the `BrokerAdapter` protocol and communicates with an isolated Windows MT5 execution worker (`trading/brokers/mt5/windows_mt5_worker.py`) over authenticated HTTP/JSON (`MT5BridgeClient`), enforcing demo-account verification (`ACCOUNT_TRADE_MODE_DEMO`) by default.

---

## Documentation Index

- **Product**: [product-specification.md](docs/product/product-specification.md) · [product-roadmap.md](docs/product/product-roadmap.md)
- **Design**: [design-system.md](docs/design/design-system.md) · [screen-specifications.md](docs/design/screen-specifications.md) · [cyrvanta-product-reference.png](docs/design/cyrvanta-product-reference.png)
- **Architecture**: [system-architecture.md](docs/architecture/system-architecture.md) · [database-design.md](docs/architecture/database-design.md) · [module-design.md](docs/architecture/module-design.md)
- **Trading**: [strategy-specification.md](docs/trading/strategy-specification.md) · [risk-policy.md](docs/trading/risk-policy.md) · [execution-policy.md](docs/trading/execution-policy.md) · [backtesting-methodology.md](docs/trading/backtesting-methodology.md)
- **Security**: [security-policy.md](docs/security/security-policy.md) · [credential-management.md](docs/security/credential-management.md)
- **Operations**: [deployment-guide.md](docs/operations/deployment-guide.md) · [recovery-guide.md](docs/operations/recovery-guide.md) · [monitoring-guide.md](docs/operations/monitoring-guide.md)
- **Project Governance**: [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) · [DECISIONS.md](DECISIONS.md) · [CHANGELOG.md](CHANGELOG.md)

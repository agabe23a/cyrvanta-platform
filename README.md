# CYRVANTA

**INTELLIGENCE. PRECISION. CONTROL.**

> **Brand Status**: Provisional, subject to trademark, company-name, and domain clearance.
> **Trading Environment Policy**: Development and validation operate in **DEMO mode only**. Live real-money execution is strictly disabled by default and requires a separate, audited production approval process.
> **Disclaimer**: CYRVANTA is an algorithmic trading engineering platform. It makes no claim or guarantee of trading profitability; credibility rests on engineering discipline, transparent reporting, realistic cost modeling, and deterministic capital protection.

---

## Overview

CYRVANTA is a modular, multi-asset algorithmic trading intelligence SaaS platform designed around strict separation of concerns:

- **Market Data** (`trading/market_data/`): 112+ global instruments (62 Forex, 14 Metals/Commodities, 16 Indices, 20 Digital Assets) with multi-provider failover (Twelve Data, Finnhub, iTick, Alpha Vantage), keyless FX conversion (Frankfurter, ExchangeRate-API), tick-level CSV replay, and stale-data detection.
- **Market Intelligence** (`trading/intelligence/`): Multi-timeframe trend/volatility regime detection, **CYRVANTA Radar** (`A+ / A / B` multi-strategy confluence + one-click risk-checked orders), **Tap-to-Trade** signal parser & shareable link builder (`/trade?tap=...`), Devil's Advocate pre-trade scrutiny, and advisory AI insights (strictly non-authoritative).
- **Strategy Engine & 6 Specialist Desks** (`trading/strategies/`): Expanded versioned causal strategies (**Trend Following**, **Mean Reversion**, **Volatility Breakout**, **MACD Momentum**, **EMA Ribbon Scalping**, **SMC BOS+Fib**, **SMC Order Blocks / Liquidity Sweeps / PDH-PDL**, and **News/Fundamental Catalyst**), **Multi-Timeframe Weighted Voting Engine** (`M15/H1/H4` with hard rollover/spread-to-ATR/news/weekend gates), opt-in **Adaptive Strategy Learner** (`0.40×–1.35×` bounded weights + auto-bench), Regime-Adaptive Meta-Allocator, and **6 Specialist Desks** with losing-streak auto-rest.
- **Portfolio & Live Position Management** (`trading/portfolio/`, `trading/execution/position_manager.py`, `trading/execution/bot_runner.py`): Equity, margin, exposure, Break-Even auto-move, ratcheting Trailing Stop, Multi-TP Ladder, Assisted Proposal Queue, and 24/7 Headless Background Daemon.
- **Independent Risk Engine** (`trading/risk_engine/`): Deterministic multi-rule gatekeeper enforcing adaptive `$10+` & non-USD position sizing, **Automatic Drawdown Throttle (`100% → 40%` past 2% DD with gradual recovery)**, **Cross-Asset Correlation Shield**, **One-Click Prop-Firm Compliance Shield**, total open SL risk caps, loss-streak pauses, economic blackouts, English Custom Guardrails, and Emergency Stop. **Strategies and AI can never bypass the Risk Engine.**
- **Execution Engine & Broker Adapters** (`trading/execution/`, `trading/brokers/`): Risk-approved order submission, **Broker X-Ray** all-in cost router, Top Global Brokers directory (**IC Markets, Pepperstone, FP Markets, Tickmill, XM, HFM, OANDA, cTrader, IBKR, MT5 Bridge**), Windows MT5 Bridge Adapter, and DB-persisted Simulated Demo Broker.
- **Backtesting & Analytics** (`trading/backtesting/`, `trading/analytics/`): Look-ahead-free simulation, Walk-Forward CSV validation, Monte Carlo Survival simulator, **Cryptographically Verified Strategy Passport** (`/verify/[id]`), **Trade Autopsy** behavioral forensics, and enriched Intelligence Journal.
- **SaaS Backend** (`backend/`): FastAPI REST & WebSocket API, JWT + refresh-token rotation + revocable server sessions, Continue with Google (OAuth 2.0), RFC-6238 TOTP MFA, 7-role RBAC, TradingView Webhooks, Fernet-encrypted write-only broker credentials, rate limiting, Prometheus `/metrics`, Redis distributed scaling, and SQLAlchemy + additive auto-upgrade persistence.
- **Web Client** (`apps/web/`): Complete Next.js 15 responsive platform (24 routes) featuring an institutional public homepage with live `$10+` multi-asset calculator, CYRVANTA Radar, TradingView charting, Tap-to-Trade modal, Performance-Aware Motion (`Full / Lite / Off`), unified 6-tab Settings Hub, and institutional error boundaries.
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

### 5. Run CYRVANTA (Backend + Frontend Together)

#### Option A — Fast Prebuilt Launcher (Recommended on Ubuntu / Linux / macOS — `<150ms` Page Loads)

```bash
./scripts/start_fast.sh
```

Or for hot-reload UI development:

```bash
./scripts/dev_start.sh
```

Then open **http://127.0.0.1:3000** (Institutional Homepage -> *Launch Interactive Demo Workspace* or *Settings Hub* for MT5 Demo logins).

#### Option B — Separate Terminals (Full Control)

Terminal 1 — FastAPI Backend (`:8000`, 160+ OpenAPI endpoints):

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

## Running Real MetaTrader 5 (MT5) on Ubuntu Linux (No Windows PC Needed)

The official Python `MetaTrader5` library requires a Windows MT5 terminal. On **Ubuntu / Linux**, CYRVANTA provides two clean production paths:

1. **Local Ubuntu Docker MT5 Bridge (Free, Self-Hosted)**:
   ```bash
   ./scripts/ubuntu_mt5_docker.sh
   ```
   This starts an isolated Wine MetaTrader 5 container (`docker-compose.mt5-ubuntu.yml`), exposes the MT5 desktop inside your browser at `http://127.0.0.1:6080` (sign into your broker e.g. `XMGlobal-MT5 6` and enable *Algo Trading*), and launches CYRVANTA's MT5 Execution Bridge (`trading/brokers/mt5/windows_mt5_worker.py`) on `http://127.0.0.1:8700` over `mt5linux` (`:18812`) with XM symbol aliasing (`GOLD`, `EURUSDmicro`), dynamic `FOK`/`IOC`/`RETURN` filling mode detection, and pending limit/stop execution.
2. **Cloud MT5 Gateway (Zero-Install Alternative)**:
   Select **Cloud MT5 Gateway (MetaAPI)** in `Settings -> Brokers` using your MetaAPI Account ID and Token to trade any MT5 broker directly from Linux without Docker or Windows.

On Windows hosts, `scripts/start_mt5_bridge.bat` runs the native MT5 terminal bridge directly on `http://127.0.0.1:8700`. Demo-account enforcement (`ACCOUNT_TRADE_MODE_DEMO`) remains on by default unless explicitly opted in.

---

## Documentation Index

- **Product**: [product-specification.md](docs/product/product-specification.md) · [product-roadmap.md](docs/product/product-roadmap.md)
- **Design**: [design-system.md](docs/design/design-system.md) · [screen-specifications.md](docs/design/screen-specifications.md) · [cyrvanta-product-reference.png](docs/design/cyrvanta-product-reference.png)
- **Architecture**: [system-architecture.md](docs/architecture/system-architecture.md) · [database-design.md](docs/architecture/database-design.md) · [module-design.md](docs/architecture/module-design.md)
- **Trading**: [strategy-specification.md](docs/trading/strategy-specification.md) · [risk-policy.md](docs/trading/risk-policy.md) · [execution-policy.md](docs/trading/execution-policy.md) · [backtesting-methodology.md](docs/trading/backtesting-methodology.md)
- **Security**: [security-policy.md](docs/security/security-policy.md) · [credential-management.md](docs/security/credential-management.md)
- **Operations**: [deployment-guide.md](docs/operations/deployment-guide.md) · [recovery-guide.md](docs/operations/recovery-guide.md) · [monitoring-guide.md](docs/operations/monitoring-guide.md)
- **Project Governance**: [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) · [DECISIONS.md](DECISIONS.md) · [CHANGELOG.md](CHANGELOG.md)

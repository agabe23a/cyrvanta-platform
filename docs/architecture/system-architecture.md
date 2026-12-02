# CYRVANTA System Architecture

## 1. Architectural Principles

1. **Deterministic Safety Boundary**: The Strategy Engine and Market Intelligence modules are strictly separated from the Execution Engine by an independent **Risk Engine**. No strategy or AI component holds a reference to a broker execution adapter. Execution requires a verified `RiskApproval` object issued solely by `RiskEngine.evaluate()`.
2. **OS & Broker Isolation (Windows MT5 Requirement)**: Because the official Python `MetaTrader5` package requires a Windows MT5 terminal process, all core CYRVANTA backend, research, and orchestration services run on Linux and talk exclusively to the abstract `BrokerAdapter` protocol. Live/demo MT5 execution lives behind an isolated HTTP/JSON bridge (`MT5BridgeClient` → `windows_mt5_worker.py` running on a Windows host/VM).
3. **Single Source of Quantitative Truth**: Live/demo execution and historical backtesting share the exact same `Strategy`, `MarketIntelligenceEngine`, `DataValidator`, and `RiskEngine` classes — preventing research-to-production divergence.
4. **Multi-Tenant SaaS Isolation**: Every persisted user resource (workspaces, broker connections, risk configs, orders, audit records) is scoped by `workspace_id` and protected by JWT + RBAC authorization.

---

## 2. High-Level Data & Control Flow

```text
[Market Data Feed / MT5 Bridge / Historical Loader]
                        │
                        ▼
        [DataValidator & Spread Monitor]  ──(stale / invalid / wide spread)──▶ REJECT
                        │
                        ▼
   [Market Intelligence (H4/M15 Regime & Advisory AI)]
                        │
                        ▼
         [Strategy Engine (Versioned Plugins)]
                        │  emits immutable TradeSignal
                        ▼
    ┌───────────────────────────────────────────┐
    │      INDEPENDENT RISK ENGINE              │◀── Emergency Stop / Kill Switch
    │  • Demo-Only Guard                        │◀── Autonomy Mode (Manual/Assisted/Auto)
    │  • Stale Data & Spread Cap                │◀── Portfolio Equity & High-Water Mark
    │  • Duplicate Order & Cooldown Guard       │◀── Workspace Risk Limits
    │  • Fixed-Fractional Position Sizing       │
    │  • Daily Loss / Max Drawdown / Exposure   │
    └───────────────────┬───────────────────────┘
                        │  RiskApproval (approved=True/False)
                        ▼
          [Execution Engine & Order FSM]
            • Bounded retry policy
            • Slippage calculation
            • Position reconciliation
            • 7-Point Immutable Trade Audit Record
                        │
                        ▼
     [BrokerAdapter Interface]
       ├── SimulatedDemoBrokerAdapter (Linux Dev / CI / Demo Simulation)
       └── MT5BridgeClient ──(HTTPS/API-Key)──▶ Windows MT5 Execution Worker (Demo Only)
```

---

## 3. Monorepo Mapping

The repository aligns with the Product Owner's layout:
- `shared/`: Cross-cutting domain models, Pydantic schemas, financial constants, structured logging, exceptions, cryptographic utilities.
- `trading/`: Pure Python trading domain packages (`market_data`, `intelligence`, `strategies`, `portfolio`, `risk_engine`, `execution`, `brokers/mt5`, `backtesting`, `analytics`). Zero dependency on FastAPI so quantitative modules remain independently testable and deployable as dedicated workers.
- `backend/`: FastAPI SaaS application (`api`, `authentication`, `users`, `subscriptions`, `database`, `notifications`).
- `apps/web/` & `apps/desktop/`: Client applications consuming the versioned `/api/v1` REST contract.
- `infrastructure/`: Dockerfiles, Compose stack (PostgreSQL + Redis + API + Web), SQL init, monitoring, deployment checklists.

# CYRVANTA Execution Policy

## 1. Broker Adapter Isolation

- Core CYRVANTA services execute on Linux and interact exclusively with `trading.brokers.base.BrokerAdapter`.
- **Simulated Demo Adapter** (`SimulatedDemoBrokerAdapter`): Deterministic demo broker supporting market/limit orders, spread, slippage, commissions, stop-loss/take-profit evaluation, and simulated fault injection for automated failure testing.
- **MetaTrader 5 Adapter** (`MT5BridgeClient` + `windows_mt5_worker.py`): Because official `MetaTrader5` Python bindings require a Windows MT5 terminal, CYRVANTA delegates MT5 terminal calls over authenticated HTTPS/JSON to a standalone Windows execution worker. The worker verifies `account_info.trade_mode == ACCOUNT_TRADE_MODE_DEMO` before executing any order when demo-only enforcement is enabled.

---

## 2. Order Lifecycle State Machine

```text
CREATED ──▶ RISK_REJECTED (terminal)
   │
   ▼ (RiskApproval verified)
RISK_APPROVED ──▶ SUBMITTED ──▶ FILLED ──▶ CLOSED (terminal)
                      │            └──▶ PARTIALLY_FILLED ──▶ FILLED / CLOSED
                      ├──▶ REJECTED_BY_BROKER (terminal)
                      ├──▶ CANCELLED (terminal)
                      └──▶ FAILED (terminal, after bounded retries)
```

---

## 3. Reliability, Retries & Reconciliation

- **Duplicate Protection**: Every order carries a deterministic `client_order_id` (`idempotency_key`). Re-submitting an existing key returns the original order record rather than placing a second broker order.
- **Bounded Retry Policy**: Transient connectivity errors retry at most `3` times with exponential backoff (never unbounded loops). Before every retry, the Execution Engine queries the broker for `client_order_id` to guarantee a timed-out request did not already execute.
- **Slippage Tracking**: Every filled order records `slippage_pips = (fill_price - requested_price) / pip_size` signed relative to trade direction (positive = adverse slippage, negative = price improvement).
- **Position Reconciliation**: `PositionReconciler` compares CYRVANTA's internal open-position ledger against the broker's reported open positions (symbol, side, volume, SL/TP). Any discrepancy flags a `ReconciliationReport` alert and can automatically trigger `new_trades_disabled` or `emergency_stop` until resolved.

---

## 4. Mandatory 7-Point Traceable Trade Audit Record

Every trade intent (whether filled, rejected by risk, or failed at broker) produces a persisted `TradeAuditRecord` capturing:
1. **Signal origin** (`signal_id`, side, prices, timestamp, rationale)
2. **Strategy identity** (`strategy_id`, `strategy_version`, parameters)
3. **Detected market conditions** (H4 bias, M15 trend, ADX, ATR, RSI, regime, spread)
4. **Risk calculation** (equity, risk %, SL pips, computed lot size, exposure %)
5. **Accept / reject verdict** (all evaluated rule checks and specific rejection codes)
6. **Execution result** (broker order ID, requested vs fill price, slippage pips, commission, retries)
7. **Close outcome** (close price, close reason — SL/TP/Manual/EmergencyStop, gross & net P/L)

# CYRVANTA Deterministic Risk Policy

## 1. Core Doctrine

Capital preservation overrides signal frequency and profit targets.
**Invariant**: Neither the Strategy Engine nor AI Insights may bypass, weaken, or override the Risk Engine. Execution requires an explicit `RiskApproval` stamped by `RiskEngine.evaluate()`.

---

## 2. Mandatory Pre-Trade Controls (Evaluated in Strict Order)

| # | Control | Default Limit | Failure Action |
| :--- | :--- | :--- | :--- |
| 1 | **Emergency Stop / Kill-Switch** | Inactive | Immediate reject (`EMERGENCY_STOP_ACTIVE`) |
| 2 | **New Trades Disabled Flag** | False | Immediate reject (`NEW_TRADES_DISABLED`) |
| 3 | **Demo Environment Guard** | `demo` only | Reject any `live` account unless explicitly authorized (`LIVE_TRADING_BLOCKED`) |
| 4 | **Autonomy Mode Permission** | `assisted` | `MANUAL`/`ASSISTED` require explicit `approved_by_user_id`; `AUTONOMOUS` requires strategy allowlist (`AUTONOMY_APPROVAL_REQUIRED`) |
| 5 | **Market Data Freshness** | `<= 60s` age | Reject stale ticks/bars (`STALE_MARKET_DATA`) |
| 6 | **Spread Ceiling** | `<= 3.0 pips` (EURUSD) | Reject widened spreads (`EXCESSIVE_SPREAD`) |
| 7 | **Stop-Loss & R:R Validation** | Mandatory SL; `R:R >= 1.5` | Reject naked or inverted SL/TP orders (`INVALID_STOP_LOSS` / `INSUFFICIENT_RISK_REWARD`) |
| 8 | **Duplicate Order & Cooldown Guard** | Unique `idempotency_key`; `300s` per symbol+side | Reject duplicates (`DUPLICATE_ORDER` / `COOLDOWN_ACTIVE`) |
| 9 | **Daily Loss Limit** | `3.0%` of start-of-day equity | Block new entries when daily realized+unrealized loss breaches limit (`DAILY_LOSS_LIMIT_BREACHED`) |
| 10 | **Maximum Drawdown Limit** | `10.0%` from high-water mark | Block new entries & escalate status to `BREACHED` (`MAX_DRAWDOWN_BREACHED`) |
| 11 | **Max Concurrent Positions** | `3` open positions | Reject excess positions (`MAX_OPEN_POSITIONS_REACHED`) |
| 12 | **Fixed-Fractional Position Sizing** | `1.0%` risk per trade; cap `1.0 lot` | Compute exact lots from equity & SL distance; reject if below broker `min_lot` (`POSITION_SIZE_TOO_SMALL`) |
| 13 | **Exposure Caps** | `30%` total / `15%` single instrument | Reject or reject when capped notional exceeds exposure limit (`MAX_EXPOSURE_EXCEEDED`) |

---

## 3. Emergency Stop Protocol

Triggering Emergency Stop immediately:
1. Sets `emergency_stop_active = True` and `new_trades_disabled = True`.
2. Persists an immutable audit record with trigger reason, actor, and timestamp.
3. Cancels any pending unfilled orders via the broker adapter.
4. Optionally submits market-close instructions for all open positions (`flatten_positions=True`).
5. Requires an explicit, audited manual reset (`reset_emergency_stop`) by an authorized user (`TRADER`/`ADMIN`) before trading can resume.

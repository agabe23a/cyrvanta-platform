# CYRVANTA Automated Trading & Bot Execution Disclosure

**Document Version**: `1.0.0` · **Effective Date**: Provisional Pre-Launch Draft (`2026-12-02`)

---

## 1. How Automation Works in CYRVANTA
CYRVANTA separates signal generation from capital authorization across three explicit operational modes:
- **Manual Mode**: Automated bots do not submit orders; only explicit trader-initiated tickets pass through the Risk Engine.
- **Assisted Mode (Default)**: Automated strategy scans evaluate markets and stage **Pending Trade Proposals**. No order reaches the broker until you review the risk preview and click **Approve & Execute**.
- **Autonomous Mode**: Only strategies you explicitly authorize may route signals through the 17-rule server-side Risk Engine to the active broker adapter.

## 2. Deterministic Safeguards & Position Management
- Every automated trade requires a defined Stop Loss and minimum Reward:Risk ratio, fixed-fractional position sizing, spread & freshness validation, duplicate/cooldown suppression, and daily/drawdown/exposure caps.
- Automated position management features (**Trailing Stop**, **Break-Even Move**, **Partial Take-Profit**, and **Economic Calendar Blackouts**) execute on deterministic server rules and are recorded in the 7-point Trade Audit Trail.
- **Zero AI Autonomy**: Neither AI Insights nor AI Market Analyst can initiate autonomous orders or alter Risk Limits.

## 3. Operator Supervision Obligations
Automated trading is **not** "set-and-forget." You remain responsible for:
1. Validating strategy behavior in backtests, Competition Arena, Simulation Lab, and extended Demo forward-testing before enabling Autonomous Mode.
2. Monitoring **System Observatory** for feed disconnects, stale data, or position reconciliation mismatches.
3. Exercising **Disable New Trades** or **Emergency Stop** immediately during abnormal market conditions or broker anomalies.

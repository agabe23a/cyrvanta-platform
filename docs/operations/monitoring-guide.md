# CYRVANTA Monitoring & Observability Guide

## 1. Health & Readiness Endpoints

- `GET /health`: Liveness probe returning application version, environment (`demo`), and UTC timestamp.
- `GET /health/ready`: Readiness probe validating database connectivity, Risk Engine status (Emergency Stop state), and broker adapter health.

## 2. Structured JSON Logging

Every log event emits structured JSON via `shared/utilities/logging.py` containing:
- `timestamp` (ISO-8601 UTC), `level`, `logger`, `message`
- Contextual fields (`workspace_id`, `correlation_id`, `strategy_id`, `client_order_id`, `slippage_pips`, `rule_code`)
- Automatic secret redaction for sensitive keys.

## 3. Key Operational Alerts (Recommended Thresholds)

| Metric / Signal | Warning Threshold | Critical Action |
| :--- | :--- | :--- |
| Market data age | `> 30s` | `> 60s` → Risk Engine blocks new trades |
| EUR/USD spread | `> 2.0 pips` | `> 3.0 pips` → Risk Engine rejects entry |
| Daily loss utilization | `>= 70%` of limit | `100%` → Auto-block new entries (`BREACHED`) |
| Account drawdown | `>= 7.0%` | `>= 10.0%` → Escalate halt & notify operator |
| Reconciliation mismatch | Any count > 0 | Disable new trades & alert immediately |
| Execution slippage | `> 1.5 pips` | Investigate broker liquidity / MT5 bridge latency |
| Auth failure spike | `> 10 / min` per IP | Rate limiter enforces HTTP 429 |

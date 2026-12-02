# CYRVANTA Recovery & Incident Response Guide

## 1. Trading Safety Incident (Runaway Loss, Feed Anomaly, or Reconciliation Mismatch)

1. **Engage Emergency Stop Immediately**:
   - Via UI (`Emergency Stop` button) or API: `POST /api/v1/risk/emergency-stop` with `{"reason": "...", "flatten_positions": true}`.
2. **Verify Zero Pending / Open Exposure**:
   - Run `POST /api/v1/trading/reconcile` and confirm internal ledger matches broker open positions.
3. **Preserve Forensics**:
   - Export `GET /api/v1/audit/decisions` and structured JSON logs before making changes.
4. **Root Cause & Controlled Resume**:
   - Resolve underlying feed, broker, or strategy defect; verify via automated test suite.
   - Explicitly reset halt via `POST /api/v1/risk/reset-halt` (audited action).

## 2. Database Backup & Restore (PostgreSQL)

```bash
# Daily encrypted logical backup
pg_dump --format=custom --no-owner "$CYRVANTA_DATABASE_URL" -f "cyrvanta_$(date -u +%Y%m%dT%H%M%SZ).dump"

# Restore verification into isolated staging DB
pg_restore --clean --if-exists --dbname="$STAGING_DB_URL" cyrvanta_backup.dump
```

## 3. Broker Disconnection Recovery

- `ExecutionEngine` retries transient disconnects at most 3 times with idempotency checks (`client_order_id`) to guarantee zero duplicate fills.
- If the MT5 Bridge remains unreachable, `DataValidator` marks ticks stale (`> 60s`) and `RiskEngine` deterministically rejects all new entries until fresh verified ticks resume and reconciliation passes.

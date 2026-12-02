# CYRVANTA Database Design

## 1. Engine & Migration Strategy

- **Production / Docker**: PostgreSQL 16+ via `SQLAlchemy 2.0` (`psycopg` driver) with Alembic schema migrations (`backend/database/migrations/`).
- **Local Development & Automated Tests**: SQLite (`sqlite:///./cyrvanta_dev.db` or in-memory SQLite for unit/integration tests) sharing the exact same declarative ORM schema.

## 2. Core Tables & Multi-Tenant Isolation

Every tenant-scoped entity includes `workspace_id` (foreign key to `workspaces.id`), indexed and enforced at the API authorization boundary.

| Table | Purpose | Key Security / Integrity Notes |
| :--- | :--- | :--- |
| `users` | User identity, `email` (unique), `password_hash` (bcrypt), `role` (`user`/`trader`/`admin`), `is_active` | Passwords hashed with bcrypt; never returned in responses |
| `workspaces` | Tenant isolation boundary (`id`, `name`, `owner_id`, `autonomy_mode`, `trading_environment`, `subscription_tier`) | `trading_environment` defaults to `demo`; cross-workspace reads blocked |
| `broker_connections` | Broker adapter config (`broker_type`, `account_label`, `server_name`, `environment`, `encrypted_credentials`, `is_active`) | `encrypted_credentials` encrypted with Fernet (AES-128-CBC + HMAC-SHA256); never returned via API or logged |
| `risk_configs` | Per-workspace deterministic limits (`max_per_trade_pct`, `max_daily_loss_pct`, `max_drawdown_pct`, `max_exposure_pct`, `max_open_positions`, `max_spread_pips`, `emergency_stop_active`, `new_trades_disabled`) | Upper safety ceilings enforced in schema validation |
| `strategy_configs` | Per-workspace strategy registry state (`strategy_id`, `version`, `instrument`, `enabled`, `parameters_json`) | Version-pinned configuration with audit timestamp |
| `trade_orders` | Full order lifecycle (`client_order_id` unique idempotency key, `broker_order_id`, `symbol`, `side`, `order_type`, `requested_lots`, `filled_lots`, `requested_price`, `fill_price`, `stop_loss`, `take_profit`, `slippage_pips`, `status`, `risk_approval_id`) | Enforces `risk_approval_id` presence; tracks slippage and state transitions |
| `trade_audit_records` | Immutable 7-point trade decision record (`signal_json`, `strategy_id`, `strategy_version`, `market_conditions_json`, `risk_calculation_json`, `decision_outcome`, `rejection_reasons_json`, `execution_json`, `close_outcome_json`) | Append-only decision trail for compliance and post-trade review |
| `backtest_runs` | Reproducible research records (`config_hash`, `dataset_hash`, `strategy_id`, `metrics_json`, `in_sample_metrics_json`, `out_of_sample_metrics_json`) | Guarantees reproducible evaluation provenance |
| `security_audit_logs` | Security & operational events (`user_id`, `workspace_id`, `action`, `resource`, `ip_address`, `outcome`, `details_json`, `created_at`) | Captures logins, risk limit edits, emergency stops, mode switches, broker edits |

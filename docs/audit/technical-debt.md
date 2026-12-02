# CYRVANTA Audit — Technical Debt & Risk Register

| ID | Severity | Area | Finding | Remediation Plan |
| :---: | :---: | :--- | :--- | :--- |
| **TD-01** | Medium | Testing / Coverage | `trading/strategies/registry.py` (48%) and `trading/brokers/mt5/bridge_client.py` (55%) have lower coverage than core risk/backtest modules | Expand tests to cover multi-strategy conflict resolution, MT5 symbol discovery, and full bridge lifecycle |
| **TD-02** | High | Capital Scaling | Standard `min_lot=0.01` ($0.10/pip) causes `$10`–`$100` accounts to exceed 1% per-trade risk on a 15-pip stop | Implement `account_lot_mode` (`cent` / `nano` / `micro` / `standard`) in `PositionSizer` and `RiskLimits` + clear broker lot-floor guidance |
| **TD-03** | High | Auth / Session Revocation | Stateless JWTs in v0.1.0 cannot be individually revoked on logout, password reset, or device loss | Add `user_sessions` table keyed by JWT `jti` checked on authenticated requests + device revocation endpoints |
| **TD-04** | Medium | Data Realism | Synthetic EUR/USD dataset validates engine mechanics only; no multi-pair historical data or real economic calendar adapter yet | Add deterministic multi-pair FX series (with realistic cross-rate math & correlations) for offline dev plus real HTTP provider adapters for Trading Economics & FMP |
| **TD-05** | Low | Upstream Warning | Starlette 1.10 logs a deprecation warning for `httpx` in `TestClient` | Track upstream `fastapi`/`starlette` release; no action required in application logic |
| **TD-06** | Medium | Security / Brute Force | Rate limiter currently limits globally by IP; login endpoint needs per-account failed-attempt lockout counter | Add failed-login tracking & temporary account lockout window in IAM service |
| **TD-07** | Medium | Legal / Compliance | Provisional brand (`CYRVANTA`) and draft legal policies have not undergone professional legal or regulatory counsel review | Clearly mark all policy templates as DRAFT and never assert legal/regulatory certification |

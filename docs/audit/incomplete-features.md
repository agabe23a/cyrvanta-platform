# CYRVANTA Audit — Incomplete Features Inventory (Classes B & C)

| Feature | Classification | What Exists Today | What Is Needed for Completion |
| :--- | :---: | :--- | :--- |
| **Instrument Registry** | B | 4 instruments (`EURUSD`, `GBPUSD`, `XAUUSD`, `US500`); only `EURUSD` enabled | Full 43-pair FX universe, swaps, sessions, tick values, dynamic broker discovery & custom watchlists |
| **Position Sizer & Capital Floor** | B | Fixed-fractional sizing works cleanly on `$1,000+` standard accounts; backtest API rejected `< $100` | Support any capital down to `$10` via configurable `account_lot_mode` (`standard`/`mini`/`micro`/`nano`/`cent`), exact unit sizing, and honest min-lot warnings |
| **Risk Engine** | B | 13 solid deterministic rules (99% test coverage) | Add currency-leg concentration cap, correlated pair check, strategy exposure cap, and configurable economic-event blackout enforcement |
| **Trading Journal** | B | 7-point `TradeAuditRecord` and basic closed-trade list | Add search/filter by symbol/strategy/regime, SL/TP change history, performance attribution, and step-by-step replay narrative |
| **Authentication & RBAC** | B | `bcrypt`, JWT access/refresh, 3 roles (`user`, `trader`, `admin`), tenant isolation | Expand to 7 roles, server-side session tracking/revocation, TOTP MFA, email verification, password reset, brute-force lockout, account deletion & legal consent gating |
| **Subscription Plans** | C | 3 basic dataclasses in `backend/subscriptions/plans.py` with no API routes or DB persistence | Replace with 4 configurable tiers (`Explorer`, `Professional`, `Advanced`, `Enterprise`), trial tracking, history, entitlements API, and `BillingProviderAdapter` |
| **Web Frontend (`apps/web`)** | C | Empty route folders, `package.json`, `tokens.css`, `apiClient.ts`, placeholder home page | Install packages, build complete design system, motion library, public homepage, auth flows, TradingView charting, Radar, and all dashboard/intelligence screens |
| **MT5 Windows Worker** | C | Health, account, tick endpoints implemented | Add symbol discovery endpoint (`/symbols`) and order/position endpoints for Windows demo testing |

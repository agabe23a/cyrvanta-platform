# Changelog

All notable changes to the CYRVANTA platform are documented in this file.

## [1.2.8] — 2026-12-09 — Ubuntu MT5 Docker Execution, Latency Fix, News First-Spike Predictor, Realistic Scalper Mode, VPIN Slicer & Post-Trade TCA

### Fixed — Severe Page-Load Latency & Offline Bridge Blocking
- **Eliminated Per-Request 112-Pair Bar Regeneration (`trading/brokers/simulated_demo.py`, `backend/api/runtime.py`)**: Added module-level `_DEFAULT_SEED_BARS` cache (reused across instances in `<5ms` instead of regenerating `116,480` M15 bars + `112` H4 resamples) and a thread-safe `_SHARED_DEMO_FALLBACK` singleton inside `WorkspaceRuntime.get_bars_resilient()`.
- **Offline MT5 Bridge Fast-Fail Circuit-Breaker (`trading/brokers/mt5/bridge_client.py`, `backend/api/routes/auth.py`, `trading/news_intelligence/service.py`)**: Added `connect=1.5s` timeout + `10s` offline cooldown (`_offline_until`) to `MT5BridgeClient` (bypassed immediately on explicit `health_check(force=True)` / `Test Connection`), added `90s` error backoff + `3.5s` timeout in `NewsIntelligenceService`, and added `scripts/start_fast.sh` launching prebuilt `next start` + `uvicorn` for `<150ms` local route loads.

### Added — Real XM/Ubuntu MT5 Execution, News First-Spike Predictor, Realistic Scalper Mode & Institutional Microstructure Tools
- **Ubuntu Linux Real MT5 Execution (`trading/brokers/mt5/windows_mt5_worker.py`, `docker-compose.mt5-ubuntu.yml`, `scripts/ubuntu_mt5_docker.sh`)**: Upgraded the MT5 HTTP bridge to run natively on Windows OR on Ubuntu/Linux via Docker Wine + `mt5linux` (`CYRVANTA_MT5LINUX_HOST`/`PORT`, browser noVNC terminal on `:6080`), added `POST /connect` & env auto-login, dynamic XM symbol alias resolution (`GOLD` -> `XAUUSD`, `EURUSDmicro`, `#`, `.raw`, `symbol_select`), dynamic `filling_mode` bitmask detection (`FOK`/`IOC`/`RETURN`, eliminating XM `retcode 10030`), and real `TRADE_ACTION_PENDING` (`BUY_LIMIT`/`SELL_LIMIT`/`BUY_STOP`/`SELL_STOP`) execution.
- **News First-Spike Reaction & Buy/Sell Predictor (`trading/news_intelligence/spike_predictor.py`, `backend/api/routes/macro.py`, `apps/web/app/news/page.tsx`)**: Added `GET /workspaces/{id}/news/spike-analysis` analyzing first post-news impulse candles (body conviction %, opposing wick %, ATR expansion multiple, retrace %) alongside economic calendar actual-vs-consensus surprises, FRED policy rates, and live Finnhub headline polarity to emit `BUY` / `SELL` / `WAIT_FADE_RISK` / `NEUTRAL` verdicts, advisory SL/TP levels, 1-click Trade Ticket handoff, and a multi-pair spike radar strip.
- **Realistic Scalper Mode vs. Normal Trading Mode (`trading/execution/position_manager.py`, `trading/execution/bot_runner.py`, `backend/api/routes/trading.py`, `apps/web/app/settings/page.tsx`)**: Added `max_hold_minutes` time-stop auto-exit (`scalp_max_hold_exit`), `trading_style` (`"realistic_scalper" | "normal_trading"`), and 1-click `POST /workspaces/{id}/trading/style` preset atomically updating & persisting tight spread caps (`1.6p`), `+0.8R` break-even, `50%` partial TP at `+1.0R`, `10p` trailing stop, `45m` time-stop, and `$100`-safe micro sizing.
- **VPIN Order-Flow Toxicity & TWAP/Limit Execution Slicer (`trading/execution/microstructure_desk.py`, `backend/api/routes/v23_institutional.py`, `apps/web/app/trade/page.tsx`)**: Added `GET /workspaces/{id}/execution/microstructure` computing Bulk Volume Classification VPIN (`0–100`), spread shock z-score, volatility expansion ratio, and optimal child slicing (`INSTANT_MARKET`, `PASSIVE_LIMIT`, `TWAP_3_SLICE`, `HOLD_TOXIC_FLOW`).
- **Post-Trade Transaction Cost Analysis (TCA) (`trading/analytics/tca.py`, `backend/api/routes/analytics.py`, `apps/web/app/analytics/page.tsx`)**: Added `GET /workspaces/{id}/analytics/tca` reporting Implementation Shortfall (bps & USD), arrival-price slippage, Spread/Commission/Slippage cost share, per-symbol/strategy efficiency, and execution grade (`A`–`D`).
- **Verification**: `97/97 pytest` (including `5/5` in `tests/integration/test_v27_xm_scalper_news_spike_and_tca.py` covering `$100` scalping end-to-end), `14/14` `verify_web_ui.mjs`, `0 ruff`, `0 mypy` (`148` files), `tsc --noEmit` `0`, and `25/25` Next.js production routes.

## [1.2.7] — 2026-12-06 — Real-Money Broker Sync, Microstructure Guardrails, Live Browser Fixes & 4 Institutional Innovations

### Fixed — Remaining Real-Money Broker, Live Browser Audit, Research Provenance & Auth Gaps
- **Live Browser Audit Blockers (`simulated_demo.py`, `logging.py`, `economic_calendar/providers.py`, `market_data/providers.py`, `trading/backtesting/{engine.py,walk_forward.py}`, `radar.py`, `apiClient.ts`, `useAuth.tsx`, `TradingViewChart.tsx`, `useWorkspaceStream.ts`, `dashboard/page.tsx`, `trade/page.tsx`, `risk/page.tsx`, `AppShell.tsx`)**:
  - **Continuous Demo Tick Freshness**: Refreshed non-pinned `SimulatedDemoBrokerAdapter.get_latest_tick()` timestamps to `utc_now()` while preserving explicit stale-timestamp test injections, eliminating `STALE_MARKET_DATA` stalls and false `/observatory` `DISCONNECTED` states past 60s server uptime.
  - **Telemetry Secret Redaction**: Added `redact_secret_params()` masking `apikey`, `token`, `auth_token`, `key`, `secret`, and `password` URL parameters in `_last_error` telemetry exposed via `/observatory` and `/providers/status`.
  - **Causal H4 Warmup in OOS & Walk-Forward**: Passed causal pre-split `h4_bars` (`<= split_end`) into `BacktestEngine.run_out_of_sample()` and `WalkForwardValidator.run()` so 1,800–2,000 M15 bar runs evaluate real Out-of-Sample trades instead of skipping due to `52 H4 bars` warmup starvation; fixed `trading/intelligence/radar.py` `TYPE_CHECKING` cycle when importing `trading.strategies.registry`.
  - **Frontend Reliability & UX**: Added single-flight `401 -> /api/v1/auth/refresh` auto-retry inside `apiFetch()` + `useAuth` listener, fixed `/dashboard` proposal approval reporting rejected Risk Engine decisions honestly, deferred TradingView embed DOM bootstrapping to `requestAnimationFrame` with `.tradingview-widget-container__widget` cleanup (`TypeError: querySelector` fix), eliminated `CONNECTING` WebSocket close warnings, replaced `tick.mid` (`"undefined"`) in `/trade` Price Alerts, aligned `/risk` mobile inputs (`min={0} step={15}` Cooldown, rounded `max_spread_to_sl_ratio`), added mobile workspace switcher to `AppShell` drawer, fixed `scripts/broker_certification.py` CLI args + `cloud_mt5_demo`, added `redis` extra in `pyproject.toml`, and switched `apps/web/package.json` `lint` to `tsc --noEmit`.
- **Radar Bar Failover (`trading/intelligence/radar.py`, `backend/api/runtime.py`)**: Added optional `bar_fetcher` injection wired to `WorkspaceRuntime.get_bars_resilient()` so non-historical broker gateways (such as `CloudMT5BridgeAdapter`) resolve M15/H4/multi-timeframe candles via broker -> `MarketDataFailoverRouter` without failing scans.
- **External Mid-Session Closed-Trade Sync & 1-Click Position Adoption (`trading/brokers/{base.py,multi_broker.py,simulated_demo.py}`, `trading/brokers/mt5/{windows_mt5_worker.py,bridge_client.py,cloud_mt5_adapter.py}`, `trading/execution/engine.py`, `backend/api/runtime.py`, `backend/workers/background_engine.py`, `backend/database/runtime_store.py`, `backend/api/routes/trading.py`, `apps/web/app/portfolio/page.tsx`)**: Implemented `get_recent_closed_trades()` across `OandaV20DemoAdapter` (`/trades?state=CLOSED`), `MT5BridgeClient` (`/history/deals`), and `CloudMT5BridgeAdapter` (`/history-deals/time/...`), wired idempotent SHA-256 fingerprint persistence (`save_live_closed_trade`) and `sync_external_broker_trades()` into `BackgroundTradingDaemon` and `POST /trading/positions/sync-closed`, plus `POST /trading/reconcile/adopt` to adopt manual phone/terminal positions cleanly.
- **Resting `LIMIT`/`STOP` Order Book (`shared/constants/markets.py`, `trading/brokers/simulated_demo.py`, `trading/execution/bot_runner.py`, `shared/schemas/trading.py`, `backend/api/routes/trading.py`, `apps/web/app/trade/page.tsx`)**: Added `OrderStatus.PENDING`, resting `LIMIT`/`STOP` trigger evaluation (`evaluate_pending_orders()`), DB serialization (`export_state`/`import_state`), `GET`/`DELETE /trading/orders/pending`, and entry-trigger UI fields on `/trade`.
- **Historical Data Provenance in Backtests, Arena & Simulation (`backend/api/runtime.py`, `shared/schemas/trading.py`, `backend/api/routes/{analytics,strategies}.py`, `apps/web/app/{strategies,simulation}/page.tsx`)**: Added shared `WorkspaceRuntime.resolve_research_bars()` and `data_source` (`"auto" | "broker_or_live" | "synthetic_reference"`), stamping explicit `candle_source` + `is_synthetic_data` provenance and returning HTTP `503` if real candles are demanded without sufficient market history.
- **Verified-Email Live Switch Gate & Broker Capability Honesty (`backend/config.py`, `backend/api/routes/auth.py`, `trading/brokers/{base.py,catalog.py,multi_broker.py}`, `apps/web/app/{account,settings}/page.tsx`)**: Enforced `require_verified_email_for_live=True` in `production` on `PUT /workspaces/{id}/environment`, added `POST /auth/resend-verification` + Account UI button, and marked `ctrader_demo` / `ibkr_paper` explicitly with `execution_supported=False` (`Probe Only` badges in Settings).
- **Optional Redis Distributed Rate Limiter (`backend/api/middleware.py`, `backend/api/routes/macro.py`, `apps/web/app/{observatory,settings}/page.tsx`)**: Upgraded `SlidingWindowRateLimiterMiddleware` to use Redis sorted-set sliding windows when `DistributedScalingCoordinator` is active with automatic fallback to bounded local memory and explicit `rate_limit_backend` reporting in `/observatory`.

### Added — Microstructure Guardrails & 4 Institutional Innovations
- **Dynamic Margin Sufficiency, Spread-to-SL Ratio, Opt-In Rollover Gate & Slippage Sentinel (`trading/risk_engine/{limits.py,engine.py}`, `trading/execution/engine.py`, `backend/database/models.py`, `backend/database/migrations/versions/c9b4d1e2a830_*.py`, `apps/web/app/risk/page.tsx`)**: Enforced `MARGIN_SUFFICIENCY_CHECK` (using live broker `get_symbol_trading_terms()` leverage/margin rate vs `free_margin_usd * 0.92`), `SPREAD_TO_SL_RATIO` (`<= 0.45`), opt-in `ROLLOVER_LIQUIDITY_GUARD` (`21:50–22:15 UTC`), and post-fill slippage warnings recorded onto Passport ledger.
- **Prop-Firm Live Rulebook Tracker & Consistency Sentinel (`trading/risk_engine/prop_firm_shield.py`, `backend/api/routes/v23_institutional.py`, `apps/web/app/risk/page.tsx`)**: Live `GET /risk/prop-tracker` tracking daily loss buffer `$`, trailing HWM DD buffer `$`, active trading days, and single-day best-profit share vs `30%` consistency cap.
- **Portfolio Macro-Factor Shock Sandbox (`trading/risk_engine/macro_shock.py`, `backend/api/routes/v23_institutional.py`, `apps/web/app/risk/page.tsx`)**: `POST /risk/macro-shock` projecting open-book MTM P&L, spread expansion drag, margin level, and DD breach survival across 5 institutional macro scenarios.
- **Session & Liquidity Auto-De-Risker ("London Fix & NY Cut Shield") (`trading/execution/session_shield.py`, `backend/database/models.py`, `backend/api/routes/v23_institutional.py`, `apps/web/app/portfolio/page.tsx`)**: Opt-in risk scaling across WMR London 16:00 Fix, NY 15:00 Options Cut, Sunday Gap Open, Friday Late, and 22:00 UTC Rollover via `GET`/`PUT /execution/session-shield`.
- **Execution Slippage & MFE/MAE Candlestick Replay Forensics (`trading/analytics/shadow_playbook.py`, `backend/api/routes/analytics.py`, `apps/web/app/analytics/page.tsx`)**: Added `GET /analytics/trade-replay/{trade_id}` returning cost drag attribution, Shadow Playbook counterfactuals, and OHLC candlestick SVG replay inside `/analytics`.
- **Verification**: `92/92 pytest` (including `7/7` in `tests/integration/test_v26_real_money_and_innovations.py`), `14/14` frontend UX/security checks (`verify_web_ui.mjs`), `0 ruff`, `0 mypy` across `145` files, `npm run lint` (`tsc --noEmit`) `0` errors, Alembic schema parity (`alembic check` clean), and `25/25` Next.js production routes.

## [1.2.6] — 2026-12-06 — Harsh Live-Money Audit Fixes, News/Calendar Hardening, Lazy Loading & Institutional Landing

### Fixed — Screenshot Bugs, Live-Broker Lifecycle & Hydration Gaps
- **News HTML Injection / Garbled Markup (`trading/news_intelligence/service.py`, `apps/web/app/news/page.tsx`)**: Added `_clean_news_text()` stripping raw HTML tags/entities (`<ul><li><a href=...>`) prior to word-boundary truncation, added validated `NewsItem.url` links (`https://`/`http://`), and added `provider`/`failover_note` banners with expanded currency filters in `/news`.
- **Economic Calendar Silent Demo Reference Masking & 403 Storms (`trading/economic_calendar/{providers,service}.py`, `backend/api/runtime.py`, `apps/web/app/calendar/page.tsx`)**: Added `600s` HTTP `401`/`402`/`403`/`429` error-backoff cooldowns, added keyless `FairEconomyCalendarAdapter` live weekly feed fallback (non-test environments), exposed `active_provider` & `failover_events`, and displayed a clear synthetic-calendar warning banner whenever `!is_live_provider`. Scrubbed internal dev jargon (`"Security Rule #1"`) from `apps/web/app/settings/page.tsx` and surfaced live calendar health alongside Finnhub News.
- **Live Closed-Trade Analytics, Throttle & DB Restart Persistence (`trading/execution/engine.py`, `backend/api/runtime.py`, `backend/database/runtime_store.py`, `analytics.py`, `macro.py`, `v22_intelligence.py`, `v23_institutional.py`)**: Replaced `isinstance(rt.broker, SimulatedDemoBrokerAdapter)` blocks with universal `ClosedTrade` tracking (`close_position()` -> `record_close_outcome()` -> `save_live_closed_trade()` / `load_live_closed_trades()`), fixing live-account `DrawdownThrottle`, `AdaptiveStrategyLearner`, `SpecialistDesksCoordinator`, `ShadowPlaybookEngine`, `/analytics/summary`, `/analytics/journal`, `/analytics/export.csv`, `/analytics/autopsy`, `/passport`, and `/analyst/query` across restarts.
- **Cold-Start DB Hydration, Portfolio Boot Sync & Bar Failover (`backend/api/routes/{analytics,macro,radar,strategies,trading}.py`, `backend/api/runtime.py`)**: Passed `db: Session = Depends(get_db_session)` across every unhydrated route, added `PortfolioManager.sync_from_broker()` on broker activation/hydration to eliminate false `/trading/reconcile` halts, added `WorkspaceRuntime.get_bars_resilient()`, and fixed `workspace_position_calculator` multi-asset fallback (`spec.reference_price`).
- **User Account & Async SMTP Flow (`backend/api/routes/auth.py`, `apps/web/app/auth/register/page.tsx`, `apps/web/app/account/page.tsx`)**: Wired `BackgroundTasks` SMTP verification & password-reset emails in non-test environments, fixed `/auth/register` passing `refresh_token` to `setSession()`, and replaced `"demo-only"` fallback credential logic in `/account`.

### Added — Lazy Loading & Zero-Assumption Institutional Landing
- **Route-Level Code Splitting (`next/dynamic`) (`AppShell.tsx`, `trade/page.tsx`, `dashboard/page.tsx`, `radar/page.tsx`)**: Lazy-loaded `TapToTradeModal` on open and dynamic-imported `TradingViewChart`, `ExecutionOverlayChart`, and `CyrvantaRadarWidget` (reducing initial JS on `/radar` from `9.73 kB` to `2.76 kB` and `/trade` from `9.98 kB` to `6.85 kB`).
- **Institutional Landing Page (`apps/web/app/page.tsx`)**: Updated hero, supported liquidity/execution venues (`IC Markets`, `Pepperstone`, `FP Markets`, `Tickmill`, `XM`, `HFM`, `OANDA v20`, `Cloud & Windows MT5`), governance matrix, FAQs, and tier copy for isolated Demo + opt-in Live standards.
- **Regression Verification (`tests/trading/test_production_audit_fixes.py`)**: Added News HTML sanitization, Calendar `403` cooldown + FairEconomy failover, and Live `OandaV20DemoAdapter` closed-trade lifecycle + reconcile + restart persistence tests (`85/85 pytest`, `14/14` frontend tests, `0 Ruff`, `0 Mypy`, `25/25` Next.js routes).

## [1.2.5] — 2026-12-06 — Opt-In Live Broker Routing, Log Storm Elimination & Institutional UI Polish

### Fixed — Server Logs, Concurrency & Live Safety Isolation
- **`OPTIONS 429` Storm & `WebSocket 403` Loop (`ToastProvider.tsx`, `settings/page.tsx`, `trade/page.tsx`, `useWorkspaceStream.ts`, `useAuth.tsx`, `middleware.py`, `app.py`, `config.py`)**:
  - Memoized `ToastProvider` context value and dropped unstable `toast` from `settings/page.tsx`'s `loadAll` `useCallback` dependencies to prevent infinite retry cascades whenever an API call fails.
  - Exempted `OPTIONS` CORS preflights from `SlidingWindowRateLimiterMiddleware`, raised default `rate_limit_requests` from `120` to `300`, and registered `CORSMiddleware` last (outermost in Starlette) so `429` and error responses preserve CORS headers.
  - Switched `/trade` `computeSlTpPrices` to read `liveTickRef` instead of re-firing `/orders/preview` on every 3s WebSocket tick, halted tight WS reconnect retries after `4401`/`4403` pre-open rejections (`useWorkspaceStream.ts`), and synced auth tokens across tabs via `storage` listeners (`useAuth.tsx`).
- **Bot Proposal Env Leakage (`trading/execution/bot_runner.py`)**: Fixed `approve_proposal()` to stamp `TradingEnvironment.LIVE` only when `self.environment == TradingEnvironment.LIVE` AND `allow_live_trading=True`, closing cross-workspace Demo-to-Live order leakage.
- **External Provider Tick Metadata & Symbol Mapping (`trading/market_data/providers.py`)**: Added `_spec_tick_meta(symbol)`, `_TWELVEDATA_SYMBOL_MAP`, `_FINNHUB_SYMBOL_MAP`, crypto candle routing on Finnhub, and accurate `pip_size` / `digits` across all 4 market-data providers.

### Added — End-to-End Live Account Linking & Institutional Polish
- **Runtime Broker Hydration & Workspace Environment Switcher (`runtime.py`, `auth.py`, `shared/schemas/auth.py`, broker adapters, `trading.py`, `ws.py`, `background_engine.py`, `v23_institutional.py`)**:
  - Added `TradingRuntimeManager.apply_broker_connection()` and `hydrate_runtime()` broker rebinding across `OandaV20DemoAdapter` (`api-fxtrade.oanda.com/v3` when `LIVE`), `CloudMT5BridgeAdapter`, `MT5BridgeClient`, and `SimulatedDemoBrokerAdapter`, with strict fail-closed handling so `LIVE` workspaces never silently fall back to simulated paper fills.
  - Added `PUT /api/v1/workspaces/{workspace_id}/environment` gated by `.env` `CYRVANTA_ALLOW_LIVE_TRADING=true`, `confirm_live_capital_risk=true`, active `LIVE` broker verification, and automatic bot disarming on transitions.
  - Hardened `/trading/status`, `/trading/positions`, `/orders/preview`, WS frames, and `BackgroundTradingDaemon` against offline `BrokerConnectionError` exceptions.
- **Settings Hub Live Mode & Anti-AI-Slop Polish (`AppShell.tsx`, `settings/page.tsx`, `dashboard/page.tsx`, `strategies/page.tsx`, `risk/page.tsx`, `page.tsx`, `CyrvantaRadarWidget.tsx`)**:
  - Removed the blocking full-screen `StartupSequence` splash gate, replaced generic `Sparkles` icons and stale `"6 Core Strategies"` / `"DEMO ENVIRONMENT ONLY"` / `"Non-Bypassable"` copy with dynamic `DEMO SANDBOX` vs `LIVE TRADING ACTIVE` status and understated institutional terminology.
  - Added `Demo / Practice` vs `Live Real Account` selection, `_live` broker mapping, workspace environment switcher with explicit live confirmation, and `.env` opt-in status banner in `/settings`.
- **Verification & Documentation (`tests/trading/test_production_audit_fixes.py`, `tests/backend/test_core_foundation.py`, `docs/audit/production-readiness-audit.md`)**: Expanded audit regression coverage (`83/83 pytest`, `14/14` frontend tests, `0 ruff`, `0 mypy`, `25/25 Next.js routes`).

## [1.2.4] — 2026-12-06 — Full Algorithmic Trading Production-Readiness Audit & Hardening

### Fixed — Critical & High Algorithmic, Execution, Broker & Concurrency Findings
- **Windows MT5 Bridge Execution Routes (`trading/brokers/mt5/windows_mt5_worker.py`)**: Implemented the 6 endpoints expected by `MT5BridgeClient` (`/bars/{symbol}`, `/positions`, `/orders`, `/orders/{client_order_id}`, `/positions/{position_id}/close`, `/orders/cancel-all`) with `_DEMO_ONLY_ENFORCED` blocking, constant-time `hmac.compare_digest` key verification, retcode checks, and instrument-spec `pip_size` resolution.
- **Cross-Currency Margin / Exposure Accuracy (`shared/constants/markets.py`, `sizer.py`, `simulated_demo.py`, `portfolio/manager.py`, `backtesting/engine.py`)**: Added `InstrumentSpec.notional_usd_per_standard_lot()` so USD-base and cross pairs (e.g., `USDJPY`, `EURJPY`, `GBPJPY`) compute true USD margin exposure instead of ~150x quote-currency overstatement.
- **Atomic Redis Leader Lock & Cloud MT5 Demo Safety (`backend/infrastructure/scaling.py`, `trading/brokers/mt5/cloud_mt5_adapter.py`)**: Replaced `get()` + `expire()` with an atomic Lua script failing **closed** when Redis scaling is enabled and unavailable; enforced `LiveTradingBlockedError`, remote Demo check, MT5 retcode verification, connection pooling, and close-position metadata resolution in `CloudMT5BridgeAdapter`.
- **Thread-Safe Runtime Locking & Strict Bot Env Isolation (`runtime.py`, `execution/engine.py`, `background_engine.py`, `ws.py`, `bot_runner.py`, routes)**: Added `WorkspaceRuntime.lock` (`RLock`) and `ExecutionEngine._lock` across concurrent HTTP/daemon/WebSocket flows, and bound `AutomationBotOrchestrator.environment` per workspace so global `allow_live_trading=true` never leaks into Demo workspaces.
- **OANDA Adapter, Volatility SL Scaling, Backtest Parity & Security Hardening (`multi_broker.py`, `strategies/*.py`, `backtesting/engine.py`, `metrics.py`, `drawdown_throttle.py`, `validator.py`, `dispatchers.py`, `middleware.py`, `v23_institutional.py`, `scalp_burst.py`)**: Added OANDA non-FX instrument mapping + retry `find_order_by_client_id()` + contract sizing, shared `BaseStrategy.compute_volatility_stop_pips()` preventing sub-0.1% `BTCUSD`/index SL choking, backtest `record_trade_outcome()` + open-risk + micro precision + time-annualized Sharpe, isolated `DrawdownThrottle` by environment, added OHLC validator checks, blocked Discord SSRF, hardened `X-Forwarded-For` proxy trust, added TradingView webhook validation/dedup, and added nano-lot support to `SmartScalpBurstEngine`.
- **Audit Regression Suite (`tests/trading/test_production_audit_fixes.py`, `docs/audit/production-readiness-audit.md`)**: Added 10 regression tests locking every Critical/High/Medium/Low fix (`80/80 pytest`, `14/14` frontend tests, `0 ruff`, `0 mypy`).

## [1.2.3] — 2026-12-06 — Final Algo Audit, Demo SL/TP Execution, Bot Sync, Global Toasts, 112-Asset TradingView & Responsive Landing

### Fixed — Critical Algo-Trading & Persistence Bugs
- **Automated Demo SL/TP Execution & $10 Nano Precision (`trading/brokers/simulated_demo.py`)**: Added `evaluate_sl_tp_triggers()` on `SimulatedDemoBrokerAdapter` (invoked inside `AutomationBotOrchestrator.run_cycle()` and `BackgroundTradingDaemon.run_once()`) so Stop-Loss and Take-Profit levels auto-execute on live ticks and feed closed outcomes into `RecordCloseOutcome`, while preserving 4-decimal micro-balance precision on accounts under `$500` (`$10 → $100` scalping).
- **Autonomous Bot Order & SL/TP Lifecycle Sync (`trading/execution/bot_runner.py`, `trading.py`, `background_engine.py`)**: Queued executed autonomous orders & SL/TP closures via `drain_executed_events()` / `drain_sl_tp_closed_ids()` into `TradingRuntimeManager.record_order_outcome()` / `record_close_outcome()`, fixed hardcoded `DEMO` environment to follow workspace `allow_live_trading`, and authorized all 8 strategies on `AUTONOMOUS` switch.
- **Lot Mode & Cooldown DB Persistence (`models.py`, `runtime.py`, `risk.py`, Alembic `a517e0f85b72`)**: Added `account_lot_mode`, `adaptive_micro_sizing`, and `duplicate_cooldown_seconds` to `RiskConfigModel` with Enum coercion and Alembic revision `a517e0f85b72_risk_config_lot_mode_and_cooldown.py`.

### Added — Scalping Guardrails, Global Toasts, Full TradingView & Landing Polish
- **Settings Hub Scaling, Risk % & Strict Scalp Controls (`settings/page.tsx`, `bot_runner.py`, `shared/schemas/trading.py`)**: Added `scalping_mode_enabled`, `strict_a_plus_only`, `max_trades_per_day`, **Strict Never-Blow-Account Fortress** / **$10–$100 Micro-Scalp (Nano)** presets, and server-synced `Account Lot Mode` + `Risk / Daily / Max DD %` controls in Settings Hub.
- **Global Professional Toast Notification System (`ToastProvider.tsx`, `layout.tsx`, `apiClient.ts`, `trade`, `risk`, `radar`)**: Built an accessible top-right toast stack catching API/validation failures, `"Change Not Applied"` notices, Risk Engine rejections, and applied confirmations across the entire app.
- **TradingView 112+ Multi-Asset Upgrade & `/trade` Quick Controls (`TradingViewChart.tsx`, `trade/page.tsx`)**: Added `resolveTradingViewSymbol()` mapping FX, Metals, Oil, Indices & Crypto (`OANDA:XAUUSD`, `OANDA:NAS100USD`, `TVC:USOIL`, `COINBASE:BTCUSD`, etc.), enabled drawing tools, 24-symbol watchlist, RSI/EMA/MACD studies, searchable 112-asset category filter, multi-timeframe switching (`M1–D1`), scalp pip presets, and in-chart `Instant BUY / SELL` bar.
- **Legal Word-Count Removal & Responsive Landing Footer (`PolicyReader.tsx`, `page.tsx`, `AppShell.tsx`)**: Removed `word_count` and internal `doc_path` display from `/legal`, trimmed verbose Landing copy, added responsive mobile navbar toggle, and added an Institutional Footer with Quick Navigation, Legal links, copyable Desk Contact (`support@cyrvanta.io`), and Community links.

## [1.2.2] — 2026-12-05 — Lifecycle Unification, Cloud MT5 Wiring, Risk Guardrails Persistence & UI Polish (P0–P3)

### Fixed — P0 Auth & Broker Wiring
- **Refresh-Token Session Revocation (`backend/api/routes/auth.py`)**: Updated `refresh_tokens()` to inspect `payload.get("jti") or payload.get("sid")` so logged-out or revoked server sessions can no longer mint fresh tokens via refresh tokens.
- **End-to-End `CloudMT5BridgeAdapter` Wiring (`catalog.py`, `auth.py`, `shared/schemas/auth.py`, `runtime.py`, `config.py`, `settings/page.tsx`)**: Exposed `cloud_mt5_demo` in the broker schema validator, catalog directory, Settings Hub / Account quick connect, connectivity test probe, symbol importer, and runtime adapter builder, and documented `CYRVANTA_CLOUD_MT5_*` environment variables in `.env.example`.

### Changed — P1 Lifecycle Unification, Guardrails & Risk Parity
- **Unified Order & Close Lifecycle (`backend/api/runtime.py`, `trading.py`, `v23_institutional.py`, `v24_upgrades.py`, `background_engine.py`)**: Consolidated order persistence (`TradeOrderModel`, `TradeAuditLogModel`, `VerifiedPassportLedger`, `BrokerXRay`, `ShadowPlaybook`) and close feedback (`RiskEngine` Loss-Streak/Throttle, `AdaptiveLearner`, `SpecialistDesks`, `ShadowPlaybook`, broker/intelligence DB state) behind `TradingRuntimeManager.record_order_outcome()` and `record_close_outcome()`, including persistence on `run_bot_cycle`, `approve_trade_proposal`, `radar_one_click_order`, `receive_tradingview_webhook`, `execute_tap_to_trade_signal`, `execute_a_plus_scalp_burst`, `immediate_cut_scalp_burst`, and `BackgroundTradingDaemon`.
- **Persisted Guardrail Limits & Scalp Burst State (`models.py`, `runtime_store.py`, `trading/execution/scalp_burst.py`, Alembic `7093a64d2a42`)**: Persisted `account_currency`, `drawdown_throttle_enabled`, `drawdown_throttle_trigger_pct`, `drawdown_throttle_min_scale_pct`, `max_total_open_risk_pct`, `max_consecutive_losses`, and `loss_streak_pause_minutes` in `RiskConfigModel`, added `ScalpBurstStateModel`, generated follow-up Alembic revision `7093a64d2a42_risk_config_guardrails_and_scalp_burst_.py`, and exposed editable controls in `/risk`.
- **Preview Risk & Logical Scalp Burst Slots (`trading.py`, `trading/risk_engine/engine.py`)**: Updated `/trading/orders/preview` to apply `DrawdownThrottle` scaling and non-USD `account_currency` conversion, fixed `RiskEngine` `EXCESSIVE_POSITION_SIZE` non-USD equity normalization, and tracked `scalp_burst_existing_legs` so a 4-leg A+ burst shares one logical position slot cleanly.

### Improved — P2/P3 Sub-Pages, Copy & Regression Tests
- Expanded symbol selectors on `/analyst`, `/strategies`, and `/simulation` (plus all 8 strategies on `/simulation`), added `<CyrvantaLoader />`, multi-broker venue selector, and Settings Hub navigation banner to `/account`, corrected stale `17-rule` / `6-strategy` / `V2.x` references to exact counts (`20-rule` / `8-strategy` / `100+ endpoints`), and extended `test_production_hardening.py`, `test_v25_innovations_and_scalp_burst.py`, and `verify_web_ui.mjs`.

## [1.2.1] — 2026-12-05 — All 7 Blind-Spot Closures, Re-Audit Refactor & Institutional Copy Polish

### Added — Blind-Spot Closures (#1 through #7)
- **Zero-Friction MT5 Onboarding (`#1`)**: Added 1-click Windows MT5 Connector launchers (`scripts/mt5_windows_connector.bat`, `scripts/mt5_windows_connector.ps1`), downloadable via `GET /api/v1/brokers/mt5-connector-script` and Settings Hub, plus MetaAPI-compatible `CloudMT5BridgeAdapter` (`trading/brokers/mt5/cloud_mt5_adapter.py`) with strict DEMO enforcement.
- **Multi-Symbol Live WebSocket Streaming (`#2`)**: Upgraded `/api/v1/ws/{workspace_id}` and `useWorkspaceStream.ts` to stream live multi-symbol `ticks` (`EURUSD, GBPUSD, USDJPY, XAUUSD, US100, BTCUSD` + dynamic client subscribe) directly into `/trade`, `/markets`, and `/radar`.
- **Interactive Execution Overlay Chart (`#3`)**: Built `ExecutionOverlayChart.tsx` rendering live OHLC candles with Bid/Ask, proposed Entry/SL/TP shaded zones, and open-position / 4-Leg Scalp Burst lines alongside TradingView Chart on `/trade`, plus fixed multi-asset `pip_size` pricing on `/trade` for Gold, Indices, Oil & Crypto.
- **Background A+ Browser Push & PWA Manifest (`#4`)**: Extended `useAPlusSound.ts` with native OS `Notification` alerts (strictly Grade `A+` only) and added `apps/web/public/manifest.json` linked in `layout.tsx`.
- **Email Verification Banner (`#5`)**: Added a sleek dismissible verification reminder in `AppShell.tsx` for unverified non-demo accounts.
- **Alembic Baseline Migration (`#6`)**: Generated and verified versioned baseline migration `backend/database/migrations/versions/8cb4e5167850_initial_cyrvanta_schema.py` covering all 23 SQLAlchemy tables (`alembic upgrade head`).
- **Desktop Architecture Spec (`#7`)**: Documented Tauri v2 desktop wrapper architecture in `apps/desktop/README.md`.

### Refactored — Institutional Copy & OpenAPI Polish
- Scrubbed all internal dev-milestone phrasing (`V2.2`, `Target-Spec`, `Rival Innovation #`, `Innovative Feature #`) from OpenAPI route tags, backend docstrings, and frontend source files, locked permanently with regression guard #13 in `tests/frontend/verify_web_ui.mjs`.

## [1.2.0] — 2026-12-05 — Rival Innovations #1 & #5, Smart A+ 4-Leg Scalp Burst, A+-Only Sound, Iconic Crest Logo, Easy Broker Connect & Forgot-Password Flow

### Added — Veteran-Trader Rival Innovations #1 & #5
- **Shadow Playbook Counterfactual Twin & Live Tick MAE/MFE Forensics** (`trading/analytics/shadow_playbook.py`, `ShadowPlaybookStateModel`, `/shadow-playbook`, `/analytics`): Spawns a Rule-Compliant Shadow Twin on every trade to quantify emotional leakage (early exits, widened stops, manual cuts) alongside automatic tick-level MAE/MFE, Exit Efficiency %, and Skipped A+ Setup Opportunity Cost — strictly Demo vs. Live isolated.
- **Human-in-the-Loop Hybrid Copilot & Prop-Shield Multi-Account Copier** (`trading/execution/hybrid_copilot.py`, `HybridCopilotStateModel`, `/hybrid-copilot`, `/portfolio`): Automates 24/7 trade hygiene (ATR Break-Even, Trailing SL, 3-Stage Multi-TP, Pre-News 50% De-Risk before CPI/FOMC, Weekend Gap Guard) for manually opened trades, plus Prop-Shield multi-account copying that independently scales lots per follower's Drawdown Throttle and auto-skips accounts near daily prop-firm breach limits.

### Added — Smart & Strict A+ 4-Leg Scalp Burst & A+-Only Sound
- **Smart A+ 4-Leg Same-Pair Scalp Burst & Atomic Immediate-Cut Guard** (`trading/execution/scalp_burst.py`, `/scalp-burst/execute`, `/scalp-burst/{burst_id}/cut-now`, `CyrvantaRadarWidget.tsx`, `radar/page.tsx`): Strictly gated to verified Grade A+ (`>= 80%`) setups; splits `1×` Drawdown-Throttled risk budget cleanly across 4 staggered micro-scalp legs (`0.6R / 1.0R / 1.5R / 2.2R`) so combined risk NEVER exceeds `max_per_trade_pct`, with 1-click **Immediate Cut All Legs** and background daemon auto-cut on adverse snap (`-0.45R`), spread spike, or scalp hold-timer expiry.
- **A+-Only Web Audio Chime** (`apps/web/hooks/useAPlusSound.ts`, `CyrvantaRadarWidget.tsx`): Zero-asset synthesized crystal chime firing strictly for newly detected Grade `A+` setups only (never `A`, `B`, or `Monitoring` noise), with persistent ON/OFF toggle.

### Improved — Brand Mark, Easy Broker/MT5 Onboarding & Overlooked Gaps
- **Redesigned CYRVANTA Institutional Crest Logo & Favicons** (`CyrvantaLogo.tsx`, `icon.svg`, `apple-icon.svg`): New octagonal shield crest + precision vector `C` quant pulse emblem.
- **Easy 4-Field Broker / MT5 Quick Connect** (`apps/web/app/settings/page.tsx`): Simplified broker onboarding to **Broker Preset → Login → Password → Server**, tucking optional Bridge URL, Gateway Key, Lot Mode, Magic Number, and Max Slippage cleanly behind an expandable Advanced Options drawer.
- **Forgot Password Frontend Flow** (`apps/web/app/auth/forgot-password/page.tsx`, `login/page.tsx`): Wired complete password-reset UI to existing `/auth/password-reset/request` & `/confirm` endpoints.

## [1.1.1] — 2026-12-04 — Final Audit, Production-Readiness Hardening & Cleanup

### Fixed — Critical Bugs Found in Full Codebase Audit
- **Existing-Database Additive Auto-Upgrade** (`backend/database/session.py`): Added idempotent `_ensure_additive_columns()` inside `init_database()` so pre-existing SQLite/PostgreSQL databases safely acquire new additive columns (`trade_orders.desk_id`, `trade_orders.environment`, etc.) without `OperationalError` crashes.
- **Multi-Asset Public Position Calculator** (`backend/api/routes/auth.py`): Replaced hardcoded `1.0850` FX reference price with true `InstrumentSpec.reference_price` so Gold (`XAUUSD`), Nasdaq (`US100`), Bitcoin (`BTCUSD`), Crude Oil (`USOIL`), and all 112 instruments calculate accurate stop-loss prices and required margins.
- **Docker Compose & Container Fixes** (`infrastructure/docker/docker-compose.yml`, `Dockerfile.backend`, `Dockerfile.web`, `backend/api/routes/health.py`): Added `/health/live` liveness probe alias, fixed worker entrypoint (`backend.main:app`), copied `docs/account-management/legal-policies` into the backend container so `/api/v1/policies/{key}` works in Docker, and upgraded `Dockerfile.web` to a multi-stage production build running as non-root `node` user.
- **WebSocket Session Revocation & State Hydration** (`backend/api/routes/ws.py`): Enforced server-side `UserSessionModel.revoked` checks on authenticated WebSocket connections (closing revoked tokens with `4401`) and passed `db=db` to `runtime_manager.get_or_create()` so WS-first startup hydrates persisted broker/bot/desk state.

### Improved — Security, Resilience & Documentation Cleanup
- **Bounded Rate Limiter & Security Headers** (`backend/api/middleware.py`): Added periodic stale-IP eviction (preventing unbounded memory growth), `X-Forwarded-For` awareness, `Retry-After` on HTTP 429, `Permissions-Policy`, and conditional `Strict-Transport-Security` behind HTTPS proxies.
- **Frontend Resilience & Session Continuity** (`apps/web/app/error.tsx`, `not-found.tsx`, `next.config.ts`, `useAuth.tsx`, `auth/login`, `auth/callback`): Added institutional React error boundary, custom 404 route, Next.js security headers, and silent `refresh_token` rotation on session restore.
- **Audit & Verification**: Added `tests/integration/test_production_hardening.py`, updated `README.md`, and published `docs/audit/v11-final-audit-and-rival-innovations.md`.

## [1.1.0] — 2026-12-04 — Additive Target-Spec Intelligence Upgrade: Multi-Strategy Voting, Adaptive Learner, Drawdown Throttle, Tap-to-Trade, 6 Specialist Desks & Motion Modes

### Added — Multi-Strategy Voting Engine, Expanded SMC/News Strategies & Adaptive Learner
- **Expanded Strategy Library**: Added `SmartMoneyOrderBlockLiquidityStrategy` (`trading/strategies/smc_orderblocks.py` — Order Blocks, Liquidity Sweeps & PDH/PDL across all 112 instruments) and `NewsFundamentalCatalystStrategy` (`trading/strategies/news_fundamental.py`) alongside the existing 6 core strategies.
- **Multi-Timeframe Weighted Voting Engine & Hard Pre-Trade Gates** (`trading/strategies/voting_engine.py`, `GET /api/v1/workspaces/{id}/voting/evaluate`): Combines M15/H1/H4 alignment and strategy votes into `BUY / SELL / WAIT` with `0–100` confidence, visible spread/slippage/drawdown limits, plain-English decision-support rationale, and deterministic hard blocks for **rollover window (`21:45–22:15 UTC`)**, **spread-to-ATR ratio (`> 0.25`)**, **high-impact news blackouts**, **weekend closed markets (24/7 crypto exempt)**, and **minimum confidence**.
- **Optional Adaptive Strategy Learner** (`trading/strategies/adaptive_learner.py`, `/learner`, `/learner/toggle`, `/learner/unbench`): Opt-in per-market performance tracker isolated by `(environment, symbol, strategy_id)` with bounded `0.40×–1.35×` weights, automatic benching of underperforming strategies, and SQLAlchemy persistence (`AdaptiveLearnerStateModel`).

### Added — Automatic Drawdown Throttle (`100% → 40%`) & Enhanced Risk Guardrails
- **Automatic Drawdown Throttle** (`trading/risk_engine/drawdown_throttle.py`): Scales per-trade risk smoothly from `100%` (`DD <= 2%`) down to a `40%` floor (`DD >= 6%`) and restores gradually (`+15%` per winning recovery step with hysteresis), strictly never exceeding `100%` of the configured risk limit.
- **Enhanced Risk Engine & Non-USD Account Sizer** (`trading/risk_engine/sizer.py`, `limits.py`, `engine.py`, `/risk/status`, `POST /risk/loss-streak/reset`): Added non-USD `account_currency` + `account_to_usd_rate` sizing conversion, floating-point precision fix on lot stepping, total open stop-loss risk cap (`max_total_open_risk_pct`), and environment-isolated **Loss-Streak Pause** surfaced in `/risk`.

### Added — Tap-to-Trade Signal Parser/Builder, 6 Specialist Desks & Performance-Aware Motion
- **Tap-to-Trade Signal Parser & Shareable Link Builder** (`trading/intelligence/signal_parser.py`, `/tap-to-trade/parse`, `/build`, `/execute`, `TapToTradeModal.tsx`, `/trade?tap=...`): Parses free-text signals (`"BUY GOLD 2350 SL 2340 TP 2370"`) and encoded links with symbol alias resolution (`GOLD → XAUUSD`, `NAS100 → US100`, `GU → GBPUSD`, `OIL → USOIL`, etc.), Drawdown-Throttle-aware lot sizing, spread/drift warnings, and mandatory explicit confirmation.
- **6 Specialist Desks Arena** (`trading/strategies/specialist_desks.py`, `/desks`, `/desks/evaluate`, `/desks/{desk_id}/resume`, `SpecialistDeskStateModel`, additive `TradeOrderModel.desk_id` & `environment`): Live orchestration for **Trend, Reversal, Smart-Money, Institutional Macro, Breakout, and House Fallback** desks under shared risk rules, strict Demo vs. Live P&L isolation, and automatic resting after losing streaks.
- **Performance-Aware Motion (`Full / Lite / Off`)** (`hooks/useMotion.ts`, `KpiCountUp.tsx`, `globals.css`, `AppShell.tsx`): User-toggleable topbar motion preference honoring `prefers-reduced-motion`, plus lightweight rAF KPI count-up and subtle P&L status indicators.
- **Deterministic Test Coverage**: Added `tests/trading/test_v24_voting_throttle_tap_desks_isolation.py` (**58/58 pytest** passing) and UX motion/confirmation guard #10 (`tests/frontend/verify_web_ui.mjs`, **11/11** passing).

## [1.0.0] — 2026-12-04 — Institutional Launch-Readiness Release: 112 Global Instruments, A+/A/B One-Click Radar, Top Brokers, 3 Innovative Rivals, Google OAuth & 6 Production Readiness Upgrades

### Added — 3 Must-Have Innovative Rivals
- **Broker X-Ray & Smart Multi-Broker Execution Router** (`trading/brokers/execution_router.py`, `GET /api/v1/workspaces/{id}/brokers/xray`): Benchmarks true all-in execution cost (spread + commission-in-pips + realized fill slippage + swap drag) across IC Markets, Pepperstone, FP Markets, Tickmill, XM, HFM, OANDA, cTrader, and IBKR with exact USD savings per lot.
- **Cross-Asset Currency Correlation & Hidden Exposure Shield** (`trading/risk_engine/correlation_shield.py`, `POST /api/v1/workspaces/{id}/risk/correlation-shield`): Decomposes open & proposed positions into net underlying macro/currency factor risk using rolling OHLCV correlations and computes exact de-correlated lot scaling (`25%–100%`).
- **Trade Autopsy Behavioral Edge Forensics & One-Click Prop-Firm Shield** (`trading/analytics/trade_autopsy.py`, `trading/risk_engine/prop_firm_shield.py`, `/analytics/autopsy`, `/risk/prop-shield`): Factual R-multiple attribution across sessions, strategies & rule discipline plus one-click FTMO, FundedNext, The5ers, and Conservative compliance presets.

### Added — 112 Global Instruments, Multi-Strategy A+/A/B Radar, Top Brokers, Google OAuth & Competitive Bot Features
- Expanded global universe to **112 most-traded instruments** (`shared/constants/markets.py`): 62 Forex pairs, 14 Metals/Commodities, 16 Global Indices, and 20 Digital Assets, all seeded with 1,040 M15 bars (~65 H4 bars) for **zero `insufficient_data`**.
- Upgraded **CYRVANTA Radar** (`trading/intelligence/radar.py`, `CyrvantaRadarWidget.tsx`) with weighted multi-strategy confluence (`A+`, `A`, `B`, `Monitoring`), configurable confluence acceptance %, Strict A+ lock, plain-English BUY/SELL rationale beside the spinner, and **One-Click Risk-Checked Confirmed Orders** (`POST /radar/one-click-order`).
- Added Top Global Brokers Directory (`trading/brokers/catalog.py`) with presets & **One-Click Import All Broker Symbols** (`POST /brokers/{id}/import-symbols`) for **IC Markets, Pepperstone, FP Markets, Tickmill, XM, HFM, OANDA, cTrader, IBKR, and MT5 Bridge**.
- Implemented complete **Continue with Google (OAuth 2.0)** flow (`/auth/oauth/google/status`, `/start`, `/callback`, `/token`, `GoogleSignInButton.tsx`, `/auth/callback`).
- Added **TradingView Pine Script Webhook Receiver** (`/webhooks/tradingview`), **Multi-TP Ladder & Daily Profit Lock**, **Public Verified Passport Page** (`/verify/[id]`), **Tick-Level Variable-Spread CSV Replay** (`trading/market_data/tick_replay.py`), **SQLAlchemy Simulated Demo Position Persistence** (`SimulatedBrokerStateModel`), **Redis Distributed Scaling Coordinator** (`backend/infrastructure/scaling.py` + Docker Worker service), and live **Production Go-Live Readiness Gate** (`GET /api/v1/system/readiness`).

### Fixed — Visual, UX & Institutional Polish
- Fixed desktop/wide-screen dual sidebar toggle bug (`cy-mobile-only` on topbar `<Menu />` button in `AppShell.tsx`).
- Added CYRVANTA SVG & Apple Touch Favicons (`apps/web/app/icon.svg`, `apple-icon.svg`, `layout.tsx`).
- Removed all internal dev/version jargon (`V2.1`, `v1.0.0 Draft`, `v{s.version}`) across trader-facing pages; locked with 10 automated regression guards in `tests/frontend/verify_web_ui.mjs`.

## [0.2.2] — 2026-12-03 — Multi-Provider Real Data Failover, 4 Innovative Quant Engines, WebSockets, 24/7 Worker & UX Audit

### Added — Multi-Provider Real Market Data, Keyless FX Converters, News & Macro Failover
- Built `MarketDataFailoverRouter` (`trading/market_data/providers.py`) with `ProviderQuotaGuard` (rolling minute/day token limits, TTL cache, HTTP 429 cooldown circuit breaker) routing across **Twelve Data → Finnhub → iTick → Alpha Vantage → Broker Fallback**.
- Built `FXConverterRouter` (`trading/market_data/fx_rates.py`) chaining **Frankfurter (Keyless ECB) → ExchangeRate-API (Keyless Open / Keyed v6) → Transparent Offline Fallback**.
- Expanded Economic Calendar & Macro (`trading/economic_calendar/providers.py`) with `FinanceCalendarAdapter`, `FinnhubEconomicCalendarAdapter`, `FREDMacroAdapter` (`FEDFUNDS`, `CPIAUCSL`, `UNRATE`, `DGS10`, `DEXUSEU`), and `FailoverEconomicCalendarProvider`.
- Upgraded `NewsIntelligenceService` (`trading/news_intelligence/service.py`) with live **Finnhub Market News** fetching + graceful demo fallback.

### Added — 4 Must-Have Innovative Features
- **Cryptographically Verified Strategy Passport** (`trading/analytics/passport.py`, `GET /passport`, public `GET /passport/verify/{id}`): Append-only SHA-256 hash-chained audit ledger with tamper detection & public verification.
- **Regime-Adaptive Meta-Allocator** (`trading/strategies/meta_allocator.py`, `GET /strategies/meta-allocation`): Real-time 100%-normalized capital weights across all 6 core strategies based on live market regime and volatility.
- **Prop-Firm & Personal Drawdown Survival Monte Carlo Simulator** (`trading/backtesting/monte_carlo.py`, `POST /strategies/monte-carlo`): 100–2,500 bootstrap permutations against daily loss, trailing/static max drawdown, profit target & slippage stress with P5/P50/P95 equity fan.
- **Pre-Trade "Devil's Advocate" Copilot & Plain-English Custom Guardrails** (`trading/intelligence/devils_advocate.py`, `trading/risk_engine/custom_guardrails.py`): Factual counter-argument scrutiny on `/trade` + DB-persisted English rules compiled into deterministic pre-trade server blocks on `/risk`.

### Added — Competitive Reality & Infrastructure Persistence Upgrades
- **Real OHLCV CSV Importer & Multi-Fold Walk-Forward Validator** (`trading/backtesting/walk_forward.py`, `POST /backtests/walk-forward`) with overnight swap drag and Walk-Forward Efficiency (WFE).
- **Authenticated Real-Time WebSocket Streaming** (`backend/api/routes/ws.py`, `/api/v1/ws/{ws_id}`, `useWorkspaceStream.ts`) + topbar `WS LIVE` indicator.
- **24/7 Headless Background Execution & Tick Daemon** (`backend/workers/background_engine.py`) wired into FastAPI `lifespan`, managing open-position Break-Even/Trailing Stops, alerts, and armed bot cycles.
- **Multi-Broker Demo Adapters Beyond MT5** (`trading/brokers/multi_broker.py`, `trading/brokers/certification.py`, `scripts/broker_certification.py`): Linux-native `OandaV20DemoAdapter`, `CTraderOpenApiAdapter`, and `InteractiveBrokersClientPortalAdapter`.
- **Database Persistence, Refresh Token Rotation, Alert Dispatchers & Observability**: Added 6 persistent SQLAlchemy tables (`bot_states`, `trade_proposals`, `price_alerts`, `custom_guardrails`, `notification_channels`, `audit_hash_chain`), `POST /api/v1/auth/refresh`, encrypted **Telegram / Discord / SMTP** dispatchers (`backend/notifications/dispatchers.py`), HMAC-SHA256 `StripeWebhookBillingAdapter` (`POST /api/v1/billing/webhook/stripe`), and Prometheus `GET /metrics`.

### Improved — Full Frontend UX, Layout & Loading Audit
- Fixed CSS sticky sidebar scrolling by migrating `html, body` from `overflow-x: hidden` to `overflow-x: clip` and added desktop collapsible icon-rail mode (`244px` ↔ `70px`).
- Eliminated nested vertical scroll traps on `/markets` (replaced with Major/Minor/Exotic filters + search) and `/trade`.
- Wired URL state synchronization (`useUrlParam.ts`) across `/settings`, `/dashboard`, `/trade`, `/markets`, `/calendar`, `/simulation`, and `/legal`.
- Added descriptive `<CyrvantaLoader label="..." />` states to every async workspace page and added automated Node frontend verification suite (`tests/frontend/verify_web_ui.mjs`).
- Added comprehensive audit report in `docs/audit/v22-full-platform-audit.md`.

---

## [0.2.1] — 2026-12-02 — V2.1 Institutional Refinement, 6 Core Strategies, Automation Engine & Unified Settings Hub

### Added — 20 Permanent Engineering Standards & Full Non-Placeholder Legal Policies
- Codified the **20 Permanent CYRVANTA Engineering Rules** in `docs/architecture/engineering-standards-20-rules.md`.
- Upgraded all 7 legal/governance policies under `docs/account-management/legal-policies/` from brief stubs into thorough multi-section legal drafts (preserving honest pre-counsel-review disclaimers) and exposed whitelisted full Markdown reading via `GET /api/v1/policies/{policy_key}` and `<PolicyReader />` on `/legal` and `/settings`.

### Added — All 6 Core Trading Strategies
- Added `compute_macd()` (`trading/intelligence/indicators.py`) and implemented 3 additional causal strategy families:
  - `MACDMomentumStrategy` (`macd_momentum` v1.0.0)
  - `EMAScalpingStrategy` (`ema_scalping` v1.0.0)
  - `SmartMoneyStructureStrategy` (`smc_structure_pullback` v1.0.0)
- Updated `StrategyRegistry.core_six_competitors()`, Strategy Competition Arena (`POST /strategies/arena/run`), CYRVANTA Radar, and Simulation Lab to support all **6 core strategy families** head-to-head.

### Added — Live Position Management, Automation Bot Orchestrator, Alerts & Exports
- Built `LivePositionManager` (`trading/execution/position_manager.py`): Break-Even auto-move, ratcheting Trailing Stop (strictly never loosens), Partial Take-Profit scale-out, and directional-validated manual SL/TP modification (`PUT /trading/positions/{position_id}`).
- Built `AutomationBotOrchestrator` (`trading/execution/bot_runner.py`): Assisted Pending Trade Proposal Queue (`approve`/`reject`), deterministic Autonomous Risk-Gated cycle runner, trading session filter, economic blackout gating, and automatic open-position maintenance.
- Built `PriceAlertEngine` (`trading/market_data/alerts.py`) supporting `price_above`, `price_below`, and `spread_above` triggers.
- Added interactive `$10+` Position Size / Pip / Margin Calculator (`POST /api/v1/calculator/position-size` & workspace `/trading/calculator`), downloadable Trade Journal CSV (`GET /analytics/export.csv`), and 7-Point Audit JSON (`GET /audit/export.json`).
- Upgraded Broker Connection APIs with honest live connectivity probing (`POST /brokers/{id}/test`), active broker switching (`PUT /brokers/{id}/activate`), credential purging (`DELETE /brokers/{id}`), and masked non-secret metadata (passwords & bridge API keys strictly write-only).
- Expanded FastAPI API from 68 to **86 OpenAPI endpoints**; added V2.1 test suite (`44/44` tests passing, `0` Ruff errors, `0` Mypy issues across 100 files).

### Improved — Compact Radar, Unified Settings Hub, Institutional Homepage & Motion UI
- Redesigned `CyrvantaRadarWidget` around a compact `185px` precision holographic dial paired with a **Live Scanned Instruments Matrix** (`scanned_instruments` telemetry showing real H4 bias, ADX, M15 RSI, ATR, spread, and `validated_signal` / `near_setup` / `monitoring` state — zero fabricated signals).
- Streamlined `AppShell` into a grouped non-scrolling sidebar (`Trading`, `Intelligence`, `Control`) with working `⌘K` / `Ctrl+K` Quick Jump and consolidated secondary controls into a 6-tab **Settings Hub (`/settings`)** featuring **Broker & MT5 Automation Logins**, **Bot & Execution Rules**, **Account & Security**, **System Observatory**, **Plans**, and **Legal Policies**.
- Upgraded `StartupSequence` into an orbital-emblem diagnostic loader with live ms latency readouts, created reusable `<CyrvantaLoader />` & shimmer skeletons, and fixed SVG gradient ID uniqueness via React `useId()` in `CyrvantaLogo`.
- Rebuilt public Homepage (`/`) with live API verification strip, 5-stage non-bypassable execution blueprint, live interactive `$10`–`$50K` backend calculator, 6-strategy showcase, and transparent "What CYRVANTA Does vs. Never Does" governance matrix.

---

## [0.2.0] — 2026-12-02 — Advanced Intelligence, Market Coverage, IAM & Full Web Platform

### Added — Stage 1 Audit & Policy Documentation
- Full project audit artifacts in `docs/audit/` (`existing-features.md`, `missing-features.md`, `incomplete-features.md`, `technical-debt.md`, `expansion-roadmap.md`).
- Product feature registry (`docs/product/feature-registry.md`), expansion roadmap (`docs/product/expansion-roadmap.md`), motion design system (`docs/design/motion-system.md`), commercial API provider registry (`docs/integrations/provider-registry.md`), 43-pair FX specification (`docs/market-coverage/forex-universe.md`), and account policy framework + 7 draft legal policy templates (`docs/account-management/`).

### Added — Complete 43-Pair Forex Universe & Adaptive `$10+` Capital Sizing
- Expanded `shared/constants/markets.py` to all **43 canonical FX pairs** (7 Majors, 21 Minors/Crosses, 15 Exotics) plus Gold (`XAUUSD`), `US500`, and `BTCUSD` registry specs.
- Implemented `BrokerSymbolMapper` (`trading/market_data/symbol_mapper.py`) supporting dynamic broker symbol discovery, prefix/suffix normalization (`EURUSDm`, `EURUSD.raw`, `FX:EURUSD`), availability vs classification separation, enable/disable flags, and custom watchlists.
- Added adaptive micro-capital position sizing (`AccountLotMode`: `standard`, `mini`, `micro`, `cent`, `nano`) in `PositionSizer` and `RiskEngine`, enabling safe risk-capped trading from **`$10.00`** demo accounts upward while honestly warning when strict `0.01`-lot brokers forbid small-account risk sizing.
- Added coherent multi-pair Forex dataset generator (`trading/market_data/multi_pair.py`) and MT5 `/symbols` discovery endpoint.

### Added — Multi-Strategy Suite, Competition Arena & Simulation Lab
- Added `MeanReversionStrategy` (`v1.0.0`), `BreakoutStrategy` (`v1.0.0`), and `MultiPairTrendFollowingStrategy` (`v2.0.0`).
- Implemented `StrategyCompetitionArena` (`trading/backtesting/competition.py`) ranking strategies by composite out-of-sample risk-adjusted score on identical datasets and realistic transaction costs.
- Implemented `MarketSimulationLab` (`trading/backtesting/simulation_lab.py`) with 4 stress scenarios (baseline, conservative sizing, stressed costs, 2.2x volatility shock) and causal visual trade-replay timeline.

### Added — CYRVANTA Radar, Economic Calendar, News & Global Market Intelligence
- Built `EconomicCalendarService` (`trading/economic_calendar/`) with replaceable adapters (`TradingEconomicsAdapter`, `FMPCalendarAdapter`, transparent `DemoReferenceCalendarProvider`), DST-aware `zoneinfo` timezone conversion, exposed instrument mapping, and Risk Engine pre/post-event blackout integration.
- Built `NewsIntelligenceService` (`trading/news_intelligence/`) strictly separating `verified_official`, `editorial_report`, and `unverified_headline` items.
- Built Global Market Intelligence (`trading/intelligence/global_markets.py`): DST-aware Sessions (Sydney/Tokyo/London/NY + overlaps), Relative Currency Strength Matrix, Market Heatmap, Rolling Correlation Observatory, and Broker Liquidity Watch (explicitly distinguishing broker tick counts from centralized volume).
- Built `CyrvantaRadar` (`trading/intelligence/radar.py`): real-data multi-pair/multi-timeframe (`M15`–`D1`) scanner with Start/Pause/Resume, deduplication, anomaly detection, honest disconnected/stale reporting, and polar holographic UI coordinates.

### Added — AI Analyst, Advanced Risk, System Observatory & Enhanced Journal
- Built strictly read-only, tenant-scoped `AIMarketAnalyst` (`trading/intelligence/ai_analyst.py`) separating `verified_facts` from `generated_interpretation`.
- Upgraded `RiskEngine` to **17 deterministic server-side rules** (added currency concentration, strategy exposure, rolling correlation conflict, and economic blackout gates).
- Built `SystemObservatory` (`backend/observatory/monitor.py`) tracking real DB/broker/data-freshness/API latency/error rates across an honest 5-state health model (`operational`, `degraded`, `disconnected`, `maintenance`, `critical_failure`).
- Built `TradingIntelligenceJournal` (`trading/analytics/journal.py`) with search/filtering, performance attribution, and 5-step replayable trade timelines.

### Added — Full IAM, Policies, 7 Roles & 4-Tier Subscriptions
- Upgraded IAM (`backend/authentication/`, `backend/api/routes/auth.py`): server-tracked revocable JWT sessions (`jti`), logout, device revocation, email verification, password reset, RFC-6238 TOTP MFA, brute-force account lockout, admin suspension, self-service account deletion, Google OAuth status hook, 7 RBAC roles, age/country eligibility & legal consent tracking, and 4 configurable subscription tiers (`Explorer`, `Professional`, `Advanced`, `Enterprise`) with `DemoNoOpBillingAdapter`.
- Expanded FastAPI API from 26 to **68 OpenAPI endpoints**.

### Added — Public Homepage, Motion Design & Full Responsive Next.js 15 UI (`apps/web/`)
- Built complete 15-section unauthenticated CYRVANTA Homepage (`/`), Auth flows (`/auth/login`, `/auth/register`, `/legal`), real diagnostic `StartupSequence`, and responsive `AppShell` with desktop sidebar + exact 5-tab Mobile Bottom Navigation (`Home`, `Radar`, `Trade`, `Portfolio`, `Account`) + secondary drawer.
- Integrated **TradingView Advanced Chart Widget** + offline built-in SVG Candlestick/EMA chart fallback across `/dashboard` and `/trade`.
- Built interactive pages for `/dashboard`, `/radar` (holographic circular scanner with offscreen & `prefers-reduced-motion` pausing), `/trade`, `/portfolio`, `/markets`, `/calendar`, `/news`, `/strategies`, `/simulation`, `/analyst`, `/risk`, `/analytics`, `/observatory`, `/account`, and `/settings`.
- Added one-command local launcher `scripts/dev_start.sh`.

---

## [0.1.0] — 2026-12-02 — Initial Platform Foundation (Phases 0–6A)
- Initialized CYRVANTA monorepo, EUR/USD M15/H4 Trend Following strategy, 13-rule Risk Engine, Simulated Demo & Windows MT5 Bridge adapters, cost-aware Backtester, FastAPI v1 (26 endpoints), Docker/CI configs, and full baseline test suite (32 tests).

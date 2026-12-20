# CYRVANTA Windows MetaTrader 5 (MT5) & Full API Configuration Guide

This guide covers the **exact Windows setup** for running CYRVANTA with MetaTrader 5 (**both Demo and Real/Live accounts**) and documents **every API key** in [`.env.example`](file:///c:/Users/agabe/Downloads/cyrvanta-platform/.env.example).

---

## 1. Windows MetaTrader 5 (MT5) Download & Terminal Settings

### 1.1 Download & Install MT5 on Windows
1. Download the official MetaTrader 5 Windows installer directly from your regulated broker (recommended for lowest scalping spreads & commission clarity):
   - **IC Markets**: Client Area -> *Downloads -> MetaTrader 5 for Windows* (`ICMarketsSC-Demo` / `ICMarketsSC-MT5-2`)
   - **Pepperstone**: Client Area -> *Platforms -> MetaTrader 5* (`Pepperstone-Demo` / `Pepperstone-MT5-Live01`)
   - **FP Markets / Tickmill / XM / HFM**: Client Area -> *MT5 Desktop Windows*
   - Or MetaQuotes official installer: `https://www.metatrader5.com/en/download` -> connect using your broker's server name.
2. Install into the default `C:\Program Files\MetaTrader 5\` directory (64-bit Windows required).
3. Launch MT5, click **File -> Login to Trade Account**, enter your **Login ID**, **Password**, and exact **Broker Server** (must match the environment: Demo or Live).

### 1.2 Mandatory MT5 Terminal Settings for CYRVANTA Execution
Open MT5 -> **Tools -> Options** (or press `Ctrl+O`):
1. **Expert Advisors tab**:
   - Check **`Allow algorithmic trading`** (REQUIRED so CYRVANTA orders execute cleanly).
   - Uncheck `Disable algorithmic trading when account has been changed` ONLY if switching multiple Demo profiles intentionally; keep checked on Live accounts as a safety interlock.
   - Check **`Allow WebRequest for listed URL`** if running optional MQL5 scripts, and add `http://127.0.0.1:8000` and `http://127.0.0.1:8700`.
2. **Toolbar Toggle**:
   - Click the top toolbar **`Algo Trading`** button until the icon shows a **green play triangle** (if red stop square, MT5 rejects `order_send` with error `10027` *AutoTrading disabled by client*).
3. **Charts / History Depth (for 5-Year Backtests & First-Spike Scans)**:
   - Open **Tools -> Options -> Charts** -> set **`Max bars in chart`** = `Unlimited` (or `500000`).
4. **Market Watch Symbols**:
   - Right-click inside **Market Watch** (`Ctrl+M`) -> click **Show All** (or manually add your broker's exact suffixed symbols, e.g. `EURUSD`, `GBPUSD`, `USDJPY`, `XAUUSD`, `US100`, `BTCUSD` — CYRVANTA's bridge automatically resolves suffixes like `.raw`, `m`, `#`, `micro`, and aliases like `GOLD` -> `XAUUSD`).
5. **1-Click Trading**:
   - **Tools -> Options -> Trade** -> accept One-Click Trading disclaimer so terminal prompts never stall headless execution.

### 1.3 Launch CYRVANTA's Isolated Windows MT5 Bridge
CYRVANTA communicates with Windows MT5 over an authenticated local HTTP bridge (`127.0.0.1:8700`) defined in [`trading/brokers/mt5/windows_mt5_worker.py`](file:///c:/Users/agabe/Downloads/cyrvanta-platform/trading/brokers/mt5/windows_mt5_worker.py).

- **Prerequisite**: Python 3.10+ for Windows (`Add python.exe to PATH` enabled).
- **For DEMO Accounts**:
  - Double-click [`scripts/mt5_windows_connector.bat`](file:///c:/Users/agabe/Downloads/cyrvanta-platform/scripts/mt5_windows_connector.bat) (or run `.\scripts\mt5_windows_connector.ps1` in PowerShell).
- **For REAL / LIVE Accounts**:
  - Run from PowerShell or Command Prompt:
    ```bat
    scripts\mt5_windows_connector.bat --live
    ```
    or in PowerShell:
    ```powershell
    .\scripts\mt5_windows_connector.ps1 -Live
    ```
- Copy the printed **Bridge Shared Secret** into `.env` as `CYRVANTA_MT5_BRIDGE_API_KEY` (and into CYRVANTA **Settings -> Brokers -> Gateway Key** if connecting remotely).

### 1.4 Connecting Inside CYRVANTA (Enforced User Account Details)
Both **Demo** and **Live** external broker accounts strictly require real user-supplied credentials before saving:
1. Open **Settings Hub -> Brokers & X-Ray**.
2. Select **Demo / Practice Account** OR **Live Real Account**.
3. Click your broker preset (e.g., IC Markets, Pepperstone, XM, HFM, OANDA, or MT5 Bridge) — CYRVANTA auto-fills its Demo or Live server presets cleanly.
4. Enter **Account / MT5 Login ID**, **Password / API Token** (Fernet-encrypted at rest, never logged or returned in API responses), and exact **Broker Server**.
5. Click **Save Encrypted Broker Profile** -> **Test Connection** -> **Import Broker Symbols** -> **Activate**.
6. If connecting a **Live** workspace, verify `.env` sets:
   - `CYRVANTA_ALLOW_LIVE_TRADING=true`
   - `CYRVANTA_MT5_DEMO_ONLY_ENFORCED=false`
   Then switch workspace environment to **LIVE** with explicit confirmation (`confirm_live_capital_risk=true`).

---

## 2. Complete `.env` API Key Reference (Just Add Keys & Restart Backend)

Copy `.env.example` to `.env` in `c:\Users\agabe\Downloads\cyrvanta-platform\.env`. CYRVANTA automatically caches, rotates, and fails over across whichever keys you configure — **zero API keys ever reach the frontend bundle**.

| Category | `.env` Variable | Where to Obtain & Tier | What It Powers in CYRVANTA |
|---|---|---|---|
| **Market Data #1** | `CYRVANTA_TWELVE_DATA_API_KEY` | [twelvedata.com](https://twelvedata.com) (Free 800 req/day or Pro) | Primary real-time quotes, live M15/H1/H4 OHLCV candles, Radar & First-Spike scanner |
| **Market Data #2 & News** | `CYRVANTA_FINNHUB_API_KEY` | [finnhub.io](https://finnhub.io) (Free tier: 60 req/min) | Backup FX/Indices/Crypto quotes + live FX Wire headlines + Economic Calendar failover |
| **Market Data #3** | `CYRVANTA_ITICK_API_KEY` | [itick.org](https://itick.org) | Tertiary FX/CFD tick & candle failover |
| **Market Data #4** | `CYRVANTA_ALPHA_VANTAGE_API_KEY` | [alphavantage.co](https://www.alphavantage.co) (Free tier) | Backup historical FX & commodities candle provider |
| **FX Currency Conversion** | `CYRVANTA_EXCHANGE_RATE_API_KEY` | [exchangerate-api.com](https://www.exchangerate-api.com) (Open fallback keyless via Frankfurter) | Non-USD account conversion (`KES`, `EUR`, `GBP`) for Risk Engine & Position Sizer |
| **Calendar Provider Mode** | `CYRVANTA_CALENDAR_PROVIDER` | `auto` \| `trading_economics` \| `fmp` \| `finance_calendar` \| `finnhub` | Controls calendar selection priority (`auto` tries live keys then FairEconomy then reference) |
| **Macro Calendar #1** | `CYRVANTA_TRADING_ECONOMICS_API_KEY` | [tradingeconomics.com/api](https://tradingeconomics.com/api) (Commercial `key:secret`) | Authoritative actual-vs-consensus macro releases + High-Impact Economic Blackout windows |
| **Macro Calendar #2** | `CYRVANTA_FMP_API_KEY` | [financialmodelingprep.com](https://site.financialmodelingprep.com/developer/docs) | Economic calendar actual/consensus/previous + earnings macro failover |
| **Macro Calendar #3** | `CYRVANTA_FINANCE_CALENDAR_API_KEY` | FinanceCalendar API (`CYRVANTA_FINANCE_CALENDAR_BASE_URL`) | Additional economic event calendar failover |
| **US Central Bank Macro** | `CYRVANTA_FRED_API_KEY` | [fred.stlouisfed.org/docs/api/api_key.html](https://fred.stlouisfed.org/docs/api/api_key.html) (Free) | Live Federal Funds Rate (`FEDFUNDS`), CPI, 10Y Treasury yields for News First-Spike & AI Analyst |
| **Windows MT5 Bridge** | `CYRVANTA_MT5_BRIDGE_URL`, `CYRVANTA_MT5_BRIDGE_API_KEY`, `CYRVANTA_MT5_DEMO_ONLY_ENFORCED` | Auto-printed by `mt5_windows_connector.bat` / `.ps1` | Authenticated bridge between CYRVANTA FastAPI backend and Windows MT5 terminal |
| **Cloud MT5 Gateway** | `CYRVANTA_CLOUD_MT5_GATEWAY_URL`, `CYRVANTA_CLOUD_MT5_ACCOUNT_ID`, `CYRVANTA_CLOUD_MT5_AUTH_TOKEN` | [metaapi.cloud](https://metaapi.cloud) | Hosted cloud MT5 REST execution without keeping a Windows PC online |
| **Google OAuth Login** | `CYRVANTA_GOOGLE_OAUTH_CLIENT_ID`, `CYRVANTA_GOOGLE_OAUTH_CLIENT_SECRET`, `CYRVANTA_GOOGLE_OAUTH_REDIRECT_URI` | Google Cloud Console -> OAuth 2.0 Web Client | One-click "Continue with Google" IAM login |
| **TradingView Webhooks** | `CYRVANTA_TRADINGVIEW_WEBHOOK_SECRET` | User-chosen 32+ char random string | HMAC/shared-secret authenticated inbound TradingView alerts (always risk-gated) |
| **Alerts & Billing** | `CYRVANTA_SMTP_HOST`, `CYRVANTA_SMTP_PORT`, `CYRVANTA_SMTP_USER`, `CYRVANTA_SMTP_PASSWORD`, `CYRVANTA_STRIPE_WEBHOOK_SECRET` | SMTP relay (e.g., Resend/SES/Gmail App Password) + Stripe Dashboard | Email verification, drawdown/kill-switch alerts & verified billing webhooks |
| **Database & Scaling** | `CYRVANTA_DATABASE_URL`, `CYRVANTA_REDIS_URL`, `CYRVANTA_ENABLE_REDIS_SCALING` | PostgreSQL 16 (`postgresql+psycopg://...`) & Redis 7 | Persistent trades, Risk Watermarks, audit hash chain, multi-worker coordination |
| **Core Crypto Secrets** | `CYRVANTA_JWT_SECRET_KEY`, `CYRVANTA_ENCRYPTION_KEY` | Generate via Python `secrets` and `Fernet.generate_key()` | Access/refresh JWT signing + Fernet encryption at rest for broker credentials |
| **Execution Mode Flags** | `CYRVANTA_ALLOW_LIVE_TRADING`, `CYRVANTA_BROKER_ADAPTER`, `CYRVANTA_ENABLE_BACKGROUND_WORKER`, `CYRVANTA_WORKER_INTERVAL_SECONDS` | `.env` runtime switches | Enables Live brokers (`true`), sets worker tick cadence (`15s`), enables headless execution |

> **Verification Tip**: After adding any API key to `.env`, restart the backend and open **Settings Hub -> Data APIs & Quotas** (or inspect `GET /api/v1/workspaces/{workspace_id}/providers/status`) to confirm every configured provider shows `ONLINE` with latency & quota telemetry.

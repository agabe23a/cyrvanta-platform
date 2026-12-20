# CYRVANTA Scalping Architecture, News First-Spike Engine, 5-Year Historical Testing & 2-Week Auditable Review

## 1. Scalping Architecture Alignment (How CYRVANTA Scalps Disciplined Setups)

CYRVANTA treats scalping as **cost-aware intraday precision trading** — NEVER high-frequency noise clicking. Every scalping signal passes through the centralized `RiskEngine`, `DataValidator`, `PortfolioAllocationEngine`, `SessionLiquidityShield`, and `CrossAssetCorrelationShield`.

### Core Strategies & Modules Used in Realistic Scalper Mode
Activate one-click **`Realistic Scalper Mode`** in **Trade Desk -> Style Preset** (or `POST /api/v1/workspaces/{ws}/trading/style` with `{"style": "realistic_scalper"}`):
1. **Primary Fast Scalper — [`EMAScalpingStrategy`](file:///c:/Users/agabe/Downloads/cyrvanta-platform/trading/strategies/ema_scalping.py) (`ema_scalping`)**:
   - **Timeframes**: `M15` entry + `H4` directional bias filter (no counter-trend blindly against H4).
   - **Entry Logic**: Tight EMA `5 / 13 / 34` ribbon alignment + pullback wick touching `EMA13` + strong rejection close past `EMA5` within RSI bounds (`45–70` long / `30–55` short).
   - **Spread Gate**: Rejects automatically if live spread exceeds `0.9 × instrument_default_max_spread_pips`.
   - **Volatility Stop**: ATR-scaled SL (`1.35 × ATR`, clamped to `8–35 pips` scaled cleanly to JPY/Metals/Indices) targeting `1.8R`.
2. **Institutional Structure & Liquidity Scalps**:
   - **`SmartMoneyOrderBlockLiquidityStrategy` (`smc_orderblock_liquidity`)**: Order-block mitigation & PDH/PDL liquidity sweep entries aligned with Radar confluence.
   - **`SmartMoneyStructureStrategy` (`smc_structure_pullback`)**: Break-of-Structure pullback entries into 35%–70% discount/premium zones.
   - **`BreakoutStrategy` (`breakout_strategy`)**: Donchian volatility breakouts confirmed by ATR candle body expansion.
3. **Multi-Leg Execution Guard — [`SmartScalpBurstEngine`](file:///c:/Users/agabe/Downloads/cyrvanta-platform/trading/execution/scalp_burst.py)**:
   - Splits **one** single-trade risk budget (`max_per_trade_pct`) across 2–4 micro-legs (`QUICK_LOCK 0.6R`, `CORE_SCALP 1.0R`, `MOMENTUM 1.5R`, `RUNNER 2.2R`) ONLY on verified **`A+` setups (>=80% confluence)** with automatic Break-Even lock and **Immediate-Cut Guard** if spread widens past `2.0x` or adverse excursion hits `-0.45R`.
4. **Session & Microstructure Protection**:
   - [`SessionLiquidityShield`](file:///c:/Users/agabe/Downloads/cyrvanta-platform/trading/execution/session_shield.py) scales risk during thin Asian/Rollover/Friday-late hours (`0.25x–1.0x`) and blocks excessive rollover spread spikes.
   - Economic Calendar Blackout automatically blocks new entries `15 minutes` before and after high-impact red news (`CPI`, `NFP`, `FOMC`, `ECB`, `BoE`).

---

## 2. News & First-Spike Analysis Workflow (Any Scheduled Release or Breaking Headline)

Use **News Intelligence & First-Spike Desk** (`/news`) or API endpoints `GET /news/spike-analysis` and `POST /news/spike-analyze`:
- **When news hits**:
  1. Wait for the first impulse candle (`M1`, `M5`, or `M15`) to close — NEVER market-order inside an unclosed first-second spread spike.
  2. CYRVANTA computes:
     - **First-Spike Range (pips & ATR multiple)** vs pre-news median compression range.
     - **Body Conviction %** vs **Opposing Rejection Wick %** (detecting `CONTINUATION_IMPULSE`, `STOP_HUNT_REVERSAL`, `WHIPSAW_NO_EDGE`, or `PRE_RELEASE_COMPRESSION`).
     - **Spread Shock Multiple** (`observed_spread / baseline_spread`) & **Stabilization Bars Remaining**.
     - **Continuation vs Fade Probability %** combining candle microstructure + Calendar Actual-vs-Consensus Surprise + Finnhub/Custom Headline polarity + FRED Macro rate context.
  3. **Rule of Thumb**:
     - Execute `BUY`/`SELL` continuation ONLY when `scalping_readiness == EXECUTE_CONTINUATION` and `spread_shock.shock_multiple <= 1.8`.
     - If `WAIT_FADE_RISK` or `WAIT_SPREAD_NORMALIZE`, keep Risk Engine blackout/patience active until spread returns below `max_spread_pips`.

---

## 3. How to Execute a Proper 5-Year Historical Backtest

A valid 5-year test requires **real broker history with full spread, commission, slippage, and swap costs** — never optimize blindly on synthetic data.

### Step 1: Export 5 Years of Real Candles from Windows MT5
1. Open MT5 on Windows -> `Ctrl+U` (**Symbols**) -> select e.g. `EURUSD`, `GBPUSD`, `XAUUSD`.
2. Open the **Bars** tab -> select `H1` (5 years ≈ `31,200` bars) or `M15` (5 years ≈ `124,800` bars).
3. Request date range `(Today - 5 Years)` to `Today` -> click **Request** -> wait for full download -> click **Export Bars** (saves CSV/TSV with `DATE, TIME, OPEN, HIGH, LOW, CLOSE, TICKVOL`).

### Step 2: Run Realistic 5-Year Execution in CYRVANTA
- **Via Web UI**: Open **Simulation Lab -> `5-Year Historical Execution`** -> upload your MT5 CSV file -> set spread (e.g. `0.8–1.2p` Raw/Standard), round-turn commission (`$7.0/lot` for Raw, `$0` for Ultra-Low), slippage (`0.3p`), and click **Run 5-Year Historical Execution**.
- **Via CLI (Fastest for 125,000+ M15 Bars)**:
  ```bash
  python scripts/run_historical_5y.py --symbol EURUSD --strategy ema_scalping --timeframe H1 --csv path/to/EURUSD_H1_5Y.csv --spread-pips 1.0 --commission 7.0 --slippage-pips 0.3
  ```
- **What to Verify Before Trusting Any Strategy**:
  1. Positive Profit Factor (`>= 1.25`) across at least 4 of 5 individual calendar years.
  2. Walk-Forward Efficiency (`OOS Sharpe / IS Sharpe`) `>= 0.55` (rules out curve-fitting).
  3. Transaction cost drag (`spread + commission + slippage`) `< 40%` of gross profit.
  4. Identify which UTC session(s) lose money in **Session Attribution** and exclude those hours in **Bot Config -> Allowed Sessions**.

---

## 4. Running the 2-Week Auditable Live/Paper Evaluation & Adjusting Systematically

Do **NOT** tune strategy or risk parameters daily based on 1–3 emotional trades. Lock your settings and let CYRVANTA execute continuously for **14 calendar days** (minimum `15–30` closed trades):

1. **Pre-Run Checklist**:
   - Confirm active workspace **Risk Limits** (`max_per_trade_pct = 0.5%–1.0%`, `max_daily_loss_pct = 3.0%`, `max_weekly_loss_pct = 6.0%`, `drawdown_throttle_enabled = true`, `economic_blackout_enabled = true`).
   - Confirm persistent `RiskWatermarkModel` & hash-chained Audit Ledger are healthy (**Observatory -> Launch Gate**).
   - Enable Automation Bot (`assisted` or `autonomous` mode on Demo/Paper or explicitly approved Live account) and keep the Windows MT5 Bridge running (if using MT5).
2. **After 14 Days — Generate Your Auditable Dossier**:
   - Open **Analytics & Passport -> `14-Day Auditable Trading Evaluation & Adjustment Console`** (or query `GET /api/v1/workspaces/{ws_id}/analytics/two-week-audit?window_days=14&output_format=markdown`).
   - Download the **Tamper-Evident Audit Bundle** (`GET /analytics/audit-export`) for SHA-256 verified record keeping.
3. **Objective Adjustment Decision Rules (Change Only One Variable Per Cycle)**:
   - **High Slippage (`> 1.2 pips avg`)**: Tighten `max_slippage_pips`, widen Economic Blackout window to `20m/20m`, switch broker venue in Broker X-Ray.
   - **Losing UTC Session (e.g., Asian `00–07 UTC` net negative over >=4 trades)**: Remove that session from `allowed_sessions` in Settings -> Bot.
   - **Single Losing Strategy (`WR < 42%` & negative expectancy over >=4 trades)**: Bench that strategy or toggle Adaptive Learner auto-benching (`PUT /learner/toggle`).
   - **Max Drawdown `>= 5%`**: Cut `max_per_trade_pct` in half for the next 14-day cycle before resuming normal sizing.

# CYRVANTA Strategy Specification — Milestone 1

## Strategy ID: `eurusd_trend_following` (v1.0.0)

- **Instrument**: `EURUSD` (Forex Major)
- **Entry Timeframe**: `M15` (15-minute closed candles)
- **Higher-Timeframe Directional Context**: `H4` (4-hour closed candles — strictly completed bars only; zero look-ahead)
- **Strategy Family**: Multi-Timeframe Trend Following (Pullback Continuation)
- **Target Environment**: Demo execution & historical cost-adjusted research

---

## 1. Signal Generation Logic

### Step 1 — Higher-Timeframe Directional Bias (`H4`)
Computed exclusively on completed `H4` candles strictly prior to or closing at the current `M15` bar timestamp:
- `EMA_fast` (default: 20) vs `EMA_slow` (default: 50)
- `ADX(14)` trend-strength filter (default minimum threshold: `18.0`)
- **Bullish H4 Bias**: `EMA_20 > EMA_50`, `Close > EMA_20`, positive `EMA_20` slope, and `ADX >= min_adx`.
- **Bearish H4 Bias**: `EMA_20 < EMA_50`, `Close < EMA_20`, negative `EMA_20` slope, and `ADX >= min_adx`.
- Otherwise: **NEUTRAL / RANGING** → No entry signal permitted.

### Step 2 — Entry Trigger (`M15`)
Evaluated on the newly closed `M15` candle aligned with the H4 bias:
- **M15 Indicators**: `EMA_fast` (9), `EMA_slow` (21), `ATR(14)`, `RSI(14)`.
- **Long Trigger** (requires Bullish H4 Bias):
  - M15 trend aligned (`EMA_9 > EMA_21`) OR fresh bullish crossover (`prev EMA_9 <= prev EMA_21` and `curr EMA_9 > curr EMA_21`),
  - Pullback/continuation confirmation: previous bar low tested near/below `EMA_9` (or crossover occurred) and current bar closes bullish (`close > open` and `close > EMA_9`),
  - Momentum sanity filter: `45 <= RSI(14) <= 72` (avoids chasing extreme overbought blow-offs).
- **Short Trigger** (requires Bearish H4 Bias): symmetric mirror condition (`28 <= RSI(14) <= 55`).

### Step 3 — Volatility-Adaptive Stop Loss & Take Profit
- `Stop Loss Distance = max(atr_sl_multiplier * ATR_14, min_sl_pips)` (default `1.8 × ATR(14)`, floor `10.0 pips`, cap `60.0 pips`).
- `Take Profit Distance = sl_distance * reward_risk_ratio` (default `2.2 × SL`, enforcing Risk Engine floor `>= 1.5`).
- Every emitted `TradeSignal` includes:
  - Unique `signal_id`, `strategy_id`, `strategy_version`, `timestamp`
  - `side`, `entry_price`, `stop_loss`, `take_profit`, `risk_reward_ratio`
  - `confidence` score (`0.0–1.0`, derived deterministically from H4 ADX + EMA separation + M15 momentum)
  - Full `market_context` snapshot & human-readable `rationale`

---

## 2. Explicit Non-Responsibilities
The Strategy Engine NEVER calculates account lot size, NEVER checks broker balances, and NEVER submits orders. All emitted signals pass exclusively to the independent **Risk Engine**.

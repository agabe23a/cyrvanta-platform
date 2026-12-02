# CYRVANTA Backtesting & Quantitative Validation Methodology

## 1. Anti-Overfitting & Realism Rules

A backtest that ignores spreads, commissions, slippage, or look-ahead bias is invalid for engineering decisions. CYRVANTA enforces the following rules:

1. **Zero Look-Ahead Bias**: At bar index $t$ on `M15`, the strategy receives ONLY closed `M15` candles up to $t$ and closed `H4` candles whose close timestamp is $\le \text{close\_time}(t)$. Entries fill at the next bar open (or bid/ask adjusted close with slippage), never retroactively at favorable intrabar prices.
2. **Conservative Intrabar SL/TP Ordering**: If both Stop Loss and Take Profit fall inside the high-low range of a single candle, the simulator conservatively assumes **Stop Loss was hit first**.
3. **Realistic Transaction Cost Model** (`BacktestCostModel`):
   - **Spread**: Bid-ask spread applied explicitly (default `1.2 pips` for EUR/USD + optional volatility expansion).
   - **Commission**: Round-turn broker commission per standard lot (default `$7.00 / lot`).
   - **Slippage**: Configurable adverse execution slippage on entries and stop exits (default `0.3 pips`).
4. **True Risk Engine Coupling**: Every historical signal is routed through the exact production `RiskEngine` (enforcing fixed-fractional sizing, daily loss limits, max drawdown, and exposure caps).
5. **Out-of-Sample & Walk-Forward Evaluation**: Datasets are partitioned chronologically into **In-Sample (70%)** and **Out-of-Sample (30%)** windows so degradation from in-sample to out-of-sample is measured explicitly.
6. **Reproducibility**: Every backtest run outputs a deterministic `config_hash`, `dataset_hash`, Python/strategy version, and full JSON + Markdown report.

---

## 2. Core Evaluation Metrics (`trading/analytics/`)

- **Total Trades**, **Win Rate (%)**, **Average Win / Average Loss**, **Payoff Ratio**
- **Gross Profit / Gross Loss**, **Total Transaction Costs (Spread + Commission + Slippage)**, **Net P/L ($ & %)**
- **Profit Factor** ($\text{Gross Profit} / |\text{Gross Loss}|$)
- **Expected Value / Expectancy** per trade
- **Maximum Drawdown ($ & %)** and **Max Consecutive Losses**
- **Risk-Adjusted Ratios**: Annualized **Sharpe Ratio**, **Sortino Ratio**, and **Calmar Ratio**

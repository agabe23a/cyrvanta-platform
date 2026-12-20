"""CLI runner for CYRVANTA 5-Year Historical Data Execution Backtests (MT5 CSV or multi-year benchmark)."""

from __future__ import annotations

import argparse
from pathlib import Path

from shared.constants.markets import Timeframe
from shared.models.trading import BacktestCostModel
from trading.backtesting.historical_runner import Historical5YearRunner, parse_mt5_or_broker_csv
from trading.risk_engine.limits import RiskLimits
from trading.strategies.registry import StrategyRegistry


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 5-Year CYRVANTA historical execution backtest.")
    parser.add_argument("--symbol", default="EURUSD", help="Instrument symbol (e.g. EURUSD, XAUUSD, GBPUSD)")
    parser.add_argument(
        "--strategy",
        default="ema_scalping",
        help="Strategy ID (ema_scalping, smc_orderblock_liquidity, breakout_strategy, etc.)",
    )
    parser.add_argument("--timeframe", default="H1", choices=["M15", "M30", "H1", "H4"])
    parser.add_argument("--csv", type=Path, default=None, help="Path to 5-year MT5/broker OHLCV CSV/TSV file")
    parser.add_argument("--years", type=float, default=5.0, help="Benchmark years if --csv not supplied")
    parser.add_argument("--capital", type=float, default=10_000.0)
    parser.add_argument("--spread-pips", type=float, default=1.0)
    parser.add_argument("--commission", type=float, default=7.0)
    parser.add_argument("--slippage-pips", type=float, default=0.3)
    parser.add_argument("--output-dir", type=Path, default=Path("reports/generated"))
    args = parser.parse_args()

    tf = Timeframe(args.timeframe)
    runner = Historical5YearRunner(
        initial_capital_usd=args.capital,
        cost_model=BacktestCostModel(
            spread_pips=args.spread_pips,
            commission_per_lot_round_turn_usd=args.commission,
            slippage_pips=args.slippage_pips,
        ),
        risk_limits=RiskLimits(),
    )
    registry = StrategyRegistry()
    strategy = registry.get(args.strategy)

    if args.csv is not None:
        raw_csv = args.csv.read_text(encoding="utf-8", errors="ignore")
        bars = parse_mt5_or_broker_csv(raw_csv, symbol=args.symbol, timeframe=tf)
        data_source = f"csv:{args.csv.name}"
        is_synthetic = False
    else:
        bars = runner.build_benchmark_bars(symbol=args.symbol, years=args.years, timeframe=tf)
        data_source = "synthetic_5y_benchmark"
        is_synthetic = True

    report = runner.run(
        strategy,
        bars,
        symbol=args.symbol,
        timeframe=tf,
        data_source=data_source,
        is_synthetic=is_synthetic,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    md_path = args.output_dir / f"historical_5y_{args.symbol}_{args.strategy}_{report.config_hash[:8]}.md"
    json_path = args.output_dir / f"historical_5y_{args.symbol}_{args.strategy}_{report.config_hash[:8]}.json"
    md_path.write_text(report.to_markdown(), encoding="utf-8")
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(report.to_markdown())
    print(f"\nSaved 5-Year Reports:\n- {md_path}\n- {json_path}")


if __name__ == "__main__":
    main()

"""CLI script to run reproducible EUR/USD M15/H4 backtesting and out-of-sample evaluation."""

from __future__ import annotations

import argparse
from pathlib import Path

from shared.models.trading import BacktestCostModel
from trading.backtesting.engine import BacktestEngine
from trading.market_data.historical import generate_synthetic_eurusd_m15
from trading.risk_engine.limits import RiskLimits
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy


def main() -> None:
    parser = argparse.ArgumentParser(description="Run reproducible CYRVANTA EUR/USD backtest.")
    parser.add_argument("--bars", type=int, default=4200, help="Number of M15 bars to generate")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic dataset RNG seed")
    parser.add_argument("--capital", type=float, default=10_000.0, help="Initial capital (USD)")
    parser.add_argument("--spread-pips", type=float, default=1.2, help="Minimum spread in pips")
    parser.add_argument("--commission", type=float, default=7.0, help="Round-turn commission $/lot")
    parser.add_argument("--slippage-pips", type=float, default=0.3, help="Adverse slippage in pips")
    parser.add_argument("--split", type=float, default=0.70, help="In-sample chronological split ratio")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports/generated"),
        help="Directory for reproducible JSON & Markdown reports",
    )
    args = parser.parse_args()

    m15_bars = generate_synthetic_eurusd_m15(num_bars=args.bars, seed=args.seed)
    strategy = EURUSDTrendFollowingStrategy()
    engine = BacktestEngine(
        initial_capital_usd=args.capital,
        cost_model=BacktestCostModel(
            spread_pips=args.spread_pips,
            commission_per_lot_round_turn_usd=args.commission,
            slippage_pips=args.slippage_pips,
        ),
        risk_limits=RiskLimits(),
    )

    report = engine.run_out_of_sample(strategy, m15_bars, split_ratio=args.split, symbol="EURUSD")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    md_path = args.output_dir / f"eurusd_oos_report_{report.config_hash[:10]}.md"
    json_path = args.output_dir / f"eurusd_oos_report_{report.config_hash[:10]}.json"

    md_text = report.to_markdown()
    md_path.write_text(md_text, encoding="utf-8")
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    print(md_text)
    print(f"Saved reproducible reports:\n  - {md_path}\n  - {json_path}")


if __name__ == "__main__":
    main()

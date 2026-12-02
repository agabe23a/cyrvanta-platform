# CYRVANTA Risk Disclosure Statement

**Document Version**: `1.0.0` · **Effective Date**: Provisional Pre-Launch Draft (`2026-12-02`)
**Legal Review Notice**: *Informational risk disclosure required prior to using trading software. Must be reviewed by financial regulatory counsel before offering live-broker connectivity.*

---

## 1. High Risk of Leveraged Financial Markets
Foreign exchange (Forex), commodities (including Gold), equity indices, and digital assets traded on margin carry a **high degree of risk** and may not be suitable for all individuals. Leverage magnifies both potential gains and potential losses; adverse market movements can result in the rapid loss of your entire deposited capital. Never trade with money you cannot afford to lose.

## 2. Limitations of Backtesting, Synthetic Data & Demo Simulation
1. **No Future Guarantee**: Historical backtests, Strategy Competition Arena rankings, Market Simulation Laboratory stress tests, and Demo trading accounts have inherent limitations. They are prepared with the benefit of historical structure and do not represent actual live liquidity impact.
2. **Synthetic / Reference Data**: During development and offline evaluation, CYRVANTA uses clearly labeled synthetic multi-pair price data and reference economic schedules to validate engineering mechanics. These results must **never** be interpreted as live market edge.
3. **Execution Costs**: Real markets experience variable spreads, negative slippage, stop-hunting gaps, overnight swaps, and broker rejections—especially around high-impact news (CPI, FOMC, NFP, ECB) and session rollovers.

## 3. Signal Quality Scores & AI Market Analyst
- **Quality ≠ Probability of Profit**: CYRVANTA Radar's `signal_quality_score` measures deterministic technical rule alignment only. It is **not** a statistical win probability or return forecast.
- **Advisory AI Only**: AI Market Analyst narratives summarize workspace telemetry and carry no guarantee of accuracy or completeness.

## 4. Small-Capital & Micro-Account Risks (e.g., \$10–\$250)
While CYRVANTA supports adaptive unit-based sizing (`cent` / `micro` / `nano` modes) down to **\$10** accounts to respect percentage risk limits, **not all third-party brokers support sub-`0.01` standard lots**. If your broker enforces a `0.01` standard lot floor (`$0.10/pip`), risking `1%` on a `$10` account (`$0.10`) is mathematically impossible with a normal stop loss, and CYRVANTA's Risk Engine will block the trade rather than silently over-risking your account.

## 5. Technology, Connectivity & Exotic Pair Risks
- Exotic Forex pairs (e.g., `USDTRY`, `USDZAR`, `EURTRY`) exhibit wide spreads, thin liquidity, and heightened gap risk compared to Major pairs.
- Hardware failures, Windows MT5 bridge disconnects, internet outages, or software bugs can delay stop updates or order cancellations. Maintain direct emergency access to your broker's native terminal at all times.

"""Strategy registry containing all 8 core trading strategies and multi-strategy coordinator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from shared.constants.markets import ALL_CANONICAL_FOREX_PAIRS
from shared.models.trading import OHLCVBar, TradeSignal
from trading.strategies.base import BaseStrategy
from trading.strategies.breakout import BreakoutStrategy
from trading.strategies.ema_scalping import EMAScalpingStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy
from trading.strategies.macd_momentum import MACDMomentumStrategy
from trading.strategies.mean_reversion import MeanReversionStrategy
from trading.strategies.news_fundamental import NewsFundamentalCatalystStrategy
from trading.strategies.smc_orderblocks import SmartMoneyOrderBlockLiquidityStrategy
from trading.strategies.smc_structure import SmartMoneyStructureStrategy


class MultiPairTrendFollowingStrategy(EURUSDTrendFollowingStrategy):
    """Multi-pair extension of the validated M15/H4 Trend Following strategy across global FX pairs."""

    strategy_id = "multi_pair_trend_following"
    version = "2.0.0"
    supported_symbols: tuple[str, ...] = ALL_CANONICAL_FOREX_PAIRS


@dataclass
class StrategyRegistration:
    strategy: BaseStrategy
    display_name: str = ""
    category: str = "trend"
    enabled: bool = True
    description: str = ""
    status: str = "active"  # "active" | "paused" | "planned"
    autonomous_authorized: bool = False


class StrategyRegistry:
    """Central registry of all 8 core versioned strategy families in CYRVANTA."""

    def __init__(self) -> None:
        self._strategies: dict[str, StrategyRegistration] = {}
        # 1. Trend Following (Milestone 1 EUR/USD + Multi-Pair V2)
        self.register(
            EURUSDTrendFollowingStrategy(),
            display_name="Trend Following (EUR/USD Core)",
            category="trend",
            enabled=True,
            description="Flagship EUR/USD M15 entry + H4 EMA20/50 & ADX trend-following pullback engine.",
            status="active",
        )
        self.register(
            MultiPairTrendFollowingStrategy(),
            display_name="Multi-Pair Trend Following",
            category="trend",
            enabled=True,
            description=(
                "Multi-pair Forex M15/H4 trend-following strategy across all 43 Majors, Minors & Exotics."
            ),
            status="active",
        )
        # 2. Mean Reversion
        self.register(
            MeanReversionStrategy(),
            display_name="Bollinger + RSI Mean Reversion",
            category="mean_reversion",
            enabled=True,
            description=(
                "Bollinger Z-score stretch + RSI exhaustion reversal restricted to ranging H4 regimes."
            ),
            status="active",
        )
        # 3. Volatility Breakout
        self.register(
            BreakoutStrategy(),
            display_name="Donchian Volatility Breakout",
            category="breakout",
            enabled=True,
            description="20-bar Donchian channel breakout confirmed by ATR body expansion & H4 alignment.",
            status="active",
        )
        # 4. MACD Momentum
        self.register(
            MACDMomentumStrategy(),
            display_name="MACD + EMA50 Momentum",
            category="momentum",
            enabled=True,
            description=(
                "MACD(12,26,9) histogram momentum flip aligned with EMA50 structure & H4 directional filter."
            ),
            status="active",
        )
        # 5. Intraday EMA Ribbon Scalping
        self.register(
            EMAScalpingStrategy(),
            display_name="EMA 5/13/34 Ribbon Scalping",
            category="scalping",
            enabled=True,
            description=(
                "Tight-spread intraday EMA ribbon pullback rejection scalp for active liquidity sessions."
            ),
            status="active",
        )
        # 6. Smart-Money Market Structure (BOS + Fib Retracement)
        self.register(
            SmartMoneyStructureStrategy(),
            display_name="Smart-Money Structure (BOS + Fib)",
            category="structure",
            enabled=True,
            description=(
                "Swing Break-of-Structure followed by 35%–70% discount/premium retracement rejection."
            ),
            status="active",
        )
        # 7. Smart-Money Order Blocks, Liquidity Sweeps & PDH/PDL (Additive)
        self.register(
            SmartMoneyOrderBlockLiquidityStrategy(),
            display_name="Smart-Money Order Blocks & Liquidity Sweeps",
            category="smart_money",
            enabled=True,
            description=(
                "Institutional Order Blocks, buy/sell-side Liquidity Sweeps & Previous-Day High/Low "
                "(PDH/PDL) reclaims across all global instruments."
            ),
            status="active",
        )
        # 8. News & Fundamental Catalyst Drift (Additive)
        self.register(
            NewsFundamentalCatalystStrategy(),
            display_name="News & Fundamental Catalyst Drift",
            category="fundamental",
            enabled=True,
            description=(
                "Post-event macro drift aligned with H4 regime & ATR expansion while enforcing "
                "pre-event high-impact news blackouts."
            ),
            status="active",
        )

    def register(
        self,
        strategy: BaseStrategy,
        *,
        display_name: str = "",
        category: str = "trend",
        enabled: bool = True,
        description: str = "",
        status: str = "active",
        autonomous_authorized: bool = False,
    ) -> None:
        self._strategies[strategy.strategy_id] = StrategyRegistration(
            strategy=strategy,
            display_name=display_name or strategy.strategy_id,
            category=category,
            enabled=enabled,
            description=description,
            status=status,
            autonomous_authorized=autonomous_authorized,
        )

    def get(self, strategy_id: str) -> BaseStrategy:
        if strategy_id not in self._strategies:
            raise KeyError(f"Unknown strategy_id: {strategy_id}")
        return self._strategies[strategy_id].strategy

    def get_registration(self, strategy_id: str) -> StrategyRegistration:
        if strategy_id not in self._strategies:
            raise KeyError(f"Unknown strategy_id: {strategy_id}")
        return self._strategies[strategy_id]

    def set_enabled(self, strategy_id: str, enabled: bool) -> StrategyRegistration:
        reg = self.get_registration(strategy_id)
        reg.enabled = enabled
        reg.status = "active" if enabled else "paused"
        return reg

    def list_all(self) -> list[dict[str, Any]]:
        result = []
        for reg in self._strategies.values():
            s = reg.strategy
            result.append(
                {
                    "strategy_id": s.strategy_id,
                    "display_name": reg.display_name,
                    "category": reg.category,
                    "version": s.version,
                    "supported_symbols": list(s.supported_symbols),
                    "entry_timeframe": s.entry_timeframe.value,
                    "context_timeframe": s.context_timeframe.value,
                    "enabled": reg.enabled,
                    "status": reg.status,
                    "autonomous_authorized": reg.autonomous_authorized,
                    "description": reg.description,
                    "parameters": s.parameters,
                }
            )
        return result

    def enabled_ids(self) -> set[str]:
        return {sid for sid, reg in self._strategies.items() if reg.enabled}

    def core_six_competitors(self) -> list[BaseStrategy]:
        """Return the 6 distinct core strategy families for Strategy Competition Arena."""
        ids = (
            "eurusd_trend_following",
            "mean_reversion",
            "breakout_strategy",
            "macd_momentum",
            "ema_scalping",
            "smc_structure_pullback",
        )
        return [self._strategies[sid].strategy for sid in ids if sid in self._strategies]


class StrategyCoordinator:
    """Evaluates active strategies for a symbol and resolves conflicting signals conservatively."""

    def __init__(self, registry: StrategyRegistry) -> None:
        self._registry = registry

    def collect_signals(
        self,
        symbol: str,
        m15_bars: list[OHLCVBar],
        h4_bars: list[OHLCVBar],
        *,
        strategy_ids: list[str] | None = None,
    ) -> list[TradeSignal]:
        signals: list[TradeSignal] = []
        sym = symbol.upper().replace("/", "")
        allowed = set(strategy_ids) if strategy_ids else None
        for sid, reg in self._registry._strategies.items():
            if not reg.enabled:
                continue
            if allowed is not None and sid not in allowed:
                continue
            if sym not in reg.strategy.supported_symbols:
                continue
            sig = reg.strategy.evaluate(sym, m15_bars, h4_bars)
            if sig is not None:
                signals.append(sig)

        # Conservative conflict resolution: conflicting directional signals cancel out
        if len(signals) > 1:
            sides = {s.side for s in signals}
            if len(sides) > 1:
                return []
            signals.sort(key=lambda s: s.confidence, reverse=True)
            return [signals[0]]
        return signals

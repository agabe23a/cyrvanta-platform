"""Strategies package exports."""

from trading.strategies.base import BaseStrategy
from trading.strategies.breakout import BreakoutStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy
from trading.strategies.mean_reversion import MeanReversionStrategy
from trading.strategies.registry import (
    MultiPairTrendFollowingStrategy,
    StrategyCoordinator,
    StrategyRegistration,
    StrategyRegistry,
)

__all__ = [
    "BaseStrategy",
    "BreakoutStrategy",
    "EURUSDTrendFollowingStrategy",
    "MeanReversionStrategy",
    "MultiPairTrendFollowingStrategy",
    "StrategyCoordinator",
    "StrategyRegistration",
    "StrategyRegistry",
]

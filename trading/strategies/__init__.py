"""Strategies package exports."""

from trading.strategies.base import BaseStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy
from trading.strategies.registry import StrategyCoordinator, StrategyRegistration, StrategyRegistry

__all__ = [
    "BaseStrategy",
    "EURUSDTrendFollowingStrategy",
    "StrategyCoordinator",
    "StrategyRegistration",
    "StrategyRegistry",
]

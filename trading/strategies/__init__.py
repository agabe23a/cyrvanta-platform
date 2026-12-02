"""Strategies package exports."""

from trading.strategies.base import BaseStrategy
from trading.strategies.breakout import BreakoutStrategy
from trading.strategies.ema_scalping import EMAScalpingStrategy
from trading.strategies.eurusd_trend_following import EURUSDTrendFollowingStrategy
from trading.strategies.macd_momentum import MACDMomentumStrategy
from trading.strategies.mean_reversion import MeanReversionStrategy
from trading.strategies.registry import (
    MultiPairTrendFollowingStrategy,
    StrategyCoordinator,
    StrategyRegistration,
    StrategyRegistry,
)
from trading.strategies.smc_structure import SmartMoneyStructureStrategy

__all__ = [
    "BaseStrategy",
    "BreakoutStrategy",
    "EMAScalpingStrategy",
    "EURUSDTrendFollowingStrategy",
    "MACDMomentumStrategy",
    "MeanReversionStrategy",
    "MultiPairTrendFollowingStrategy",
    "SmartMoneyStructureStrategy",
    "StrategyCoordinator",
    "StrategyRegistration",
    "StrategyRegistry",
]

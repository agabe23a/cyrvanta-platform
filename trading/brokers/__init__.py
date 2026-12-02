"""Broker adapters package."""

from trading.brokers.base import BrokerAdapter
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter

__all__ = [
    "BrokerAdapter",
    "MT5BridgeClient",
    "SimulatedDemoBrokerAdapter",
]

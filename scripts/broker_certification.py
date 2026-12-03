"""CYRVANTA Broker & MT5 Forward Demo Certification Harness CLI.

Tests any configured broker adapter (simulated_demo, mt5_bridge, oanda_demo, ctrader_demo, ibkr_paper)
for Demo-only enforcement, connectivity latency, symbol availability, tick freshness & reconciliation.
"""

from __future__ import annotations

import argparse
import json
import sys

from backend.config import get_settings
from trading.brokers.base import BrokerAdapter
from trading.brokers.certification import run_broker_certification
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.multi_broker import (
    CTraderOpenApiAdapter,
    InteractiveBrokersClientPortalAdapter,
    OandaV20DemoAdapter,
)
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter

run_certification = run_broker_certification


def main() -> int:
    parser = argparse.ArgumentParser(description="CYRVANTA Broker Demo Certification Harness")
    parser.add_argument(
        "--adapter",
        choices=["simulated_demo", "mt5_bridge", "oanda_demo", "ctrader_demo", "ibkr_paper"],
        default="simulated_demo",
    )
    parser.add_argument("--symbol", default="EURUSD")
    args = parser.parse_args()
    cfg = get_settings()

    adapter: BrokerAdapter
    if args.adapter == "simulated_demo":
        adapter = SimulatedDemoBrokerAdapter()
    elif args.adapter == "mt5_bridge":
        adapter = MT5BridgeClient(
            base_url=cfg.mt5_bridge_url,
            api_key=cfg.mt5_bridge_api_key,
            demo_only_enforced=True,
        )
    elif args.adapter == "oanda_demo":
        adapter = OandaV20DemoAdapter(account_id="", access_token="")
    elif args.adapter == "ctrader_demo":
        adapter = CTraderOpenApiAdapter()
    else:
        adapter = InteractiveBrokersClientPortalAdapter()

    report = run_certification(adapter, symbol=args.symbol)
    print(json.dumps(report, indent=2))
    return 0 if report["certified"] else 1


if __name__ == "__main__":
    sys.exit(main())

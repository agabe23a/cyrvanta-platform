"""CYRVANTA Broker & MT5 Forward Demo Certification Harness CLI.

Tests any configured broker adapter (simulated_demo, mt5_bridge, oanda_demo, ctrader_demo, ibkr_paper)
for Demo-only enforcement, connectivity latency, symbol availability, tick freshness & reconciliation.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from backend.config import get_settings
from shared.constants.markets import TradingEnvironment
from trading.brokers.base import BrokerAdapter
from trading.brokers.certification import run_broker_certification
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.mt5.cloud_mt5_adapter import CloudMT5BridgeAdapter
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
        choices=[
            "simulated_demo",
            "mt5_bridge",
            "cloud_mt5_demo",
            "oanda_demo",
            "ctrader_demo",
            "ibkr_paper",
        ],
        default="simulated_demo",
    )
    parser.add_argument("--symbol", default="EURUSD")
    parser.add_argument("--account-id", default=os.getenv("CYRVANTA_BROKER_ACCOUNT_ID", ""))
    parser.add_argument("--token", default=os.getenv("CYRVANTA_BROKER_TOKEN", ""))
    parser.add_argument("--live", action="store_true", help="Test live endpoint if explicitly opted in.")
    args = parser.parse_args()
    cfg = get_settings()
    env = TradingEnvironment.LIVE if args.live else TradingEnvironment.DEMO

    adapter: BrokerAdapter
    if args.adapter == "simulated_demo":
        adapter = SimulatedDemoBrokerAdapter()
    elif args.adapter == "mt5_bridge":
        adapter = MT5BridgeClient(
            base_url=cfg.mt5_bridge_url,
            api_key=args.token or cfg.mt5_bridge_api_key,
            demo_only_enforced=not args.live,
            environment=env,
        )
    elif args.adapter == "cloud_mt5_demo":
        adapter = CloudMT5BridgeAdapter(
            gateway_url=cfg.cloud_mt5_gateway_url,
            account_id=args.account_id or cfg.cloud_mt5_account_id,
            auth_token=args.token or cfg.cloud_mt5_auth_token,
            demo_only_enforced=not args.live,
            environment=env,
        )
    elif args.adapter == "oanda_demo":
        adapter = OandaV20DemoAdapter(
            account_id=args.account_id,
            access_token=args.token,
            demo_only_enforced=not args.live,
            environment=env,
        )
    elif args.adapter == "ctrader_demo":
        adapter = CTraderOpenApiAdapter(access_token=args.token)
    else:
        adapter = InteractiveBrokersClientPortalAdapter()

    report = run_certification(adapter, symbol=args.symbol)
    print(json.dumps(report, indent=2))
    return 0 if report["certified"] else 1


if __name__ == "__main__":
    sys.exit(main())

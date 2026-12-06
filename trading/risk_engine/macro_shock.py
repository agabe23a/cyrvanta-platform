"""Portfolio Macro-Factor Shock Sandbox for real-time open-book stress testing."""

from __future__ import annotations

from typing import Any

from shared.constants.markets import AssetClass, OrderSide, get_instrument_spec
from shared.models.trading import AccountSnapshot, Position
from trading.risk_engine.limits import RiskLimits

DEFAULT_SHOCK_SCENARIOS: dict[str, dict[str, Any]] = {
    "usd_surge": {
        "scenario_id": "usd_surge",
        "name": "USD Broad +1.5% Rally (Hawkish Fed Surprise)",
        "description": "Broad USD appreciation (+1.5%), Gold -2.2%, Equities -1.8%, spread widens 1.8x.",
        "shocks": {
            "usd_pct": 1.5,
            "jpy_pct": -0.5,
            "eur_pct": -0.8,
            "gold_pct": -2.2,
            "equities_pct": -1.8,
            "oil_pct": -1.2,
            "crypto_pct": -2.5,
            "spread_multiplier": 1.8,
        },
    },
    "usd_selloff": {
        "scenario_id": "usd_selloff",
        "name": "USD Broad -1.5% Drop (Dovish Pivot)",
        "description": "Broad USD weakness (-1.5%), Gold +2.4%, Equities +1.6%, Oil +1.5%.",
        "shocks": {
            "usd_pct": -1.5,
            "jpy_pct": 0.6,
            "eur_pct": 0.9,
            "gold_pct": 2.4,
            "equities_pct": 1.6,
            "oil_pct": 1.5,
            "crypto_pct": 3.0,
            "spread_multiplier": 1.5,
        },
    },
    "gold_spike": {
        "scenario_id": "gold_spike",
        "name": "Geopolitical Safe-Haven (+2.5% Gold / -2.5% Equities)",
        "description": "Flight-to-safety: Gold +2.5%, JPY +1.2%, Equities -2.5%, Oil +2.0%, spread 2.2x.",
        "shocks": {
            "usd_pct": 0.5,
            "jpy_pct": 1.2,
            "eur_pct": -0.4,
            "gold_pct": 2.5,
            "equities_pct": -2.5,
            "oil_pct": 2.0,
            "crypto_pct": -2.0,
            "spread_multiplier": 2.2,
        },
    },
    "risk_off_crash": {
        "scenario_id": "risk_off_crash",
        "name": "Global Risk-Off Crash (Equities -3.5% / JPY +2.0%)",
        "description": "Severe de-risking event with 2.8x liquidity spread widening.",
        "shocks": {
            "usd_pct": 1.0,
            "jpy_pct": 2.0,
            "eur_pct": -1.0,
            "gold_pct": 2.0,
            "equities_pct": -3.5,
            "oil_pct": -3.0,
            "crypto_pct": -5.5,
            "spread_multiplier": 2.8,
        },
    },
    "spread_flash_widen": {
        "scenario_id": "spread_flash_widen",
        "name": "Rollover / News Liquidity Drought (2.5x Spread Shock)",
        "description": "Pure execution-cost shock testing tight scalps under 2.5x spread widening.",
        "shocks": {
            "usd_pct": 0.0,
            "jpy_pct": 0.0,
            "eur_pct": 0.0,
            "gold_pct": 0.0,
            "equities_pct": 0.0,
            "oil_pct": 0.0,
            "crypto_pct": 0.0,
            "spread_multiplier": 2.5,
        },
    },
}


class MacroShockSimulator:
    """Projects instantaneous mark-to-market P&L and margin survival under macro factor shocks."""

    def list_scenarios(self) -> list[dict[str, Any]]:
        return list(DEFAULT_SHOCK_SCENARIOS.values())

    @staticmethod
    def _currency_beta(ccy: str, shocks: dict[str, float]) -> float:
        mapping = {
            "USD": float(shocks.get("usd_pct", 0.0)),
            "JPY": float(shocks.get("jpy_pct", 0.0)),
            "EUR": float(shocks.get("eur_pct", 0.0)),
        }
        return mapping.get(ccy.upper(), 0.0)

    def _implied_price_move_pct(self, symbol: str, shocks: dict[str, float]) -> float:
        spec = get_instrument_spec(symbol)
        sym = spec.symbol.upper()
        if spec.asset_class == AssetClass.COMMODITIES:
            if "XAU" in sym or "XAG" in sym or "XPT" in sym or "XPD" in sym:
                return float(shocks.get("gold_pct", 0.0)) - (float(shocks.get("usd_pct", 0.0)) * 0.25)
            return float(shocks.get("oil_pct", 0.0))
        if spec.asset_class == AssetClass.INDICES:
            return float(shocks.get("equities_pct", 0.0))
        if spec.asset_class == AssetClass.DIGITAL_ASSETS:
            return float(shocks.get("crypto_pct", 0.0))
        base_move = self._currency_beta(spec.base_currency, shocks)
        quote_move = self._currency_beta(spec.quote_currency, shocks)
        return base_move - quote_move

    def simulate(
        self,
        *,
        account: AccountSnapshot,
        open_positions: list[Position],
        scenario_id: str | None = None,
        custom_shocks: dict[str, float] | None = None,
        limits: RiskLimits | None = None,
    ) -> dict[str, Any]:
        preset = (
            DEFAULT_SHOCK_SCENARIOS.get(scenario_id or "usd_surge")
            or DEFAULT_SHOCK_SCENARIOS["usd_surge"]
        )
        shocks: dict[str, float] = {k: float(v) for k, v in preset["shocks"].items()}
        if custom_shocks:
            for k, v in custom_shocks.items():
                if v is not None:
                    shocks[k] = float(v)

        spread_mult = max(1.0, float(shocks.get("spread_multiplier", 1.0)))
        impacts: list[dict[str, Any]] = []
        total_price_pnl = 0.0
        total_spread_drag = 0.0

        for pos in open_positions:
            spec = get_instrument_spec(pos.symbol)
            px = pos.current_price if pos.current_price > 0 else pos.entry_price
            move_pct = self._implied_price_move_pct(pos.symbol, shocks)
            signed_dir = 1.0 if pos.side == OrderSide.BUY else -1.0
            delta_price = px * (move_pct / 100.0)
            pips_move = (delta_price * signed_dir) / spec.pip_size
            pip_val = spec.pip_value_per_standard_lot(px)
            price_pnl = round(pips_move * pip_val * pos.volume_lots, 2)
            extra_spread_pips = spec.default_max_spread_pips * 0.25 * max(0.0, spread_mult - 1.0)
            spread_drag = round(extra_spread_pips * pip_val * pos.volume_lots, 2)
            net_impact = round(price_pnl - spread_drag, 2)
            total_price_pnl += price_pnl
            total_spread_drag += spread_drag
            impacts.append(
                {
                    "position_id": pos.position_id,
                    "symbol": pos.symbol,
                    "side": pos.side.value,
                    "volume_lots": pos.volume_lots,
                    "implied_move_pct": round(move_pct, 2),
                    "price_pnl_usd": price_pnl,
                    "spread_shock_cost_usd": spread_drag,
                    "net_impact_usd": net_impact,
                }
            )

        total_shock_pnl = round(total_price_pnl - total_spread_drag, 2)
        projected_equity = round(max(0.0, account.equity_usd + total_shock_pnl), 2)
        hwm = max(account.high_water_mark_equity_usd, account.equity_usd, 1.0)
        projected_dd_pct = round(max(0.0, ((hwm - projected_equity) / hwm) * 100.0), 2)
        sod = max(account.start_of_day_equity_usd, 1.0)
        projected_daily_pnl = account.daily_pnl_usd + total_shock_pnl
        projected_daily_loss_pct = round(max(0.0, (-projected_daily_pnl / sod) * 100.0), 2)
        margin_level_pct = (
            round((projected_equity / account.margin_used_usd) * 100.0, 1)
            if account.margin_used_usd > 0
            else 9999.0
        )

        max_dd_cap = limits.max_drawdown_pct if limits else 10.0
        max_daily_cap = limits.max_daily_loss_pct if limits else 3.0
        breaches_drawdown = projected_dd_pct >= max_dd_cap
        breaches_daily_loss = projected_daily_loss_pct >= max_daily_cap
        margin_call_risk = account.margin_used_usd > 0 and margin_level_pct < 120.0

        # Reference stress on 0.05 lot EURUSD + 0.02 lot XAUUSD so operators see factor sensitivity even flat
        ref_sensitivity = {
            "eurusd_long_0_05_lot_usd": round(
                ((self._implied_price_move_pct("EURUSD", shocks) / 100.0) * 1.0875 / 0.0001)
                * get_instrument_spec("EURUSD").pip_value_per_standard_lot(1.0875)
                * 0.05,
                2,
            ),
            "xauusd_long_0_02_lot_usd": round(
                ((self._implied_price_move_pct("XAUUSD", shocks) / 100.0) * 2650.0 / 0.1)
                * get_instrument_spec("XAUUSD").pip_value_per_standard_lot(2650.0)
                * 0.02,
                2,
            ),
        }

        return {
            "scenario_id": preset["scenario_id"] if not custom_shocks else "custom_shock",
            "scenario_name": preset["name"] if not custom_shocks else "Custom Multi-Factor Shock",
            "shocks": shocks,
            "current_equity_usd": account.equity_usd,
            "open_positions_count": len(open_positions),
            "projected_shock_pnl_usd": total_shock_pnl,
            "projected_spread_drag_usd": round(total_spread_drag, 2),
            "projected_equity_usd": projected_equity,
            "projected_drawdown_pct": projected_dd_pct,
            "projected_daily_loss_pct": projected_daily_loss_pct,
            "projected_margin_level_pct": margin_level_pct,
            "breaches_drawdown_limit": breaches_drawdown,
            "breaches_daily_loss_limit": breaches_daily_loss,
            "margin_call_risk": margin_call_risk,
            "verdict": (
                "MARGIN_OR_LIMIT_BREACH"
                if (breaches_drawdown or breaches_daily_loss or margin_call_risk)
                else ("STRESSED" if total_shock_pnl < 0 else "RESILIENT")
            ),
            "per_position_impacts": impacts,
            "reference_sensitivity": ref_sensitivity,
        }

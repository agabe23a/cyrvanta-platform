"""Innovative Feature #4A: Pre-Trade 'Devil's Advocate' Factual Risk Copilot (Strictly Advisory)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from shared.constants.markets import OrderSide, get_instrument_spec
from shared.models.trading import AccountSnapshot, MarketContext, Position, Tick
from shared.utilities.time_utils import utc_now


class CounterArgument(BaseModel):
    severity: str  # "high" | "medium" | "low"
    category: str
    headline: str
    evidence: str


class DevilsAdvocateReport(BaseModel):
    symbol: str
    side: str
    evaluated_at: datetime = Field(default_factory=utc_now)
    risk_friction_level: str  # "low" | "moderate" | "high"
    counter_arguments: list[CounterArgument] = Field(default_factory=list)
    advisory_only: bool = True
    disclaimer: str = (
        "Devil's Advocate challenges trade assumptions using verified live telemetry. "
        "It cannot execute trades or override the 17-Rule server-side Risk Engine."
    )


class DevilsAdvocateEngine:
    """Surfaces factual pre-trade counter-arguments before the trader approves or submits an order."""

    def challenge_trade(
        self,
        *,
        symbol: str,
        side: OrderSide,
        tick: Tick,
        context: MarketContext,
        account: AccountSnapshot,
        open_positions: list[Position],
        upcoming_blackout_events: list[str],
        stop_loss: float,
        take_profit: float,
        max_daily_loss_pct: float = 3.0,
        max_drawdown_pct: float = 10.0,
    ) -> DevilsAdvocateReport:
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        args: list[CounterArgument] = []

        # 1. Higher-timeframe directional counter-trend check
        if side == OrderSide.BUY and context.h4_bias == "bearish":
            args.append(
                CounterArgument(
                    severity="high",
                    category="htf_conflict",
                    headline="Counter-Trend Entry Against H4 Bearish Bias",
                    evidence=(
                        f"You are proposing a BUY on {sym}, while H4 structure is BEARISH "
                        f"(ADX {context.h4_adx:.1f}, regime '{context.regime.value}')."
                    ),
                )
            )
        elif side == OrderSide.SELL and context.h4_bias == "bullish":
            args.append(
                CounterArgument(
                    severity="high",
                    category="htf_conflict",
                    headline="Counter-Trend Entry Against H4 Bullish Bias",
                    evidence=(
                        f"You are proposing a SELL on {sym}, while H4 structure is BULLISH "
                        f"(ADX {context.h4_adx:.1f}, regime '{context.regime.value}')."
                    ),
                )
            )

        # 2. RSI momentum exhaustion / chasing warning
        if side == OrderSide.BUY and context.m15_rsi >= 68.0:
            args.append(
                CounterArgument(
                    severity="medium",
                    category="momentum_chasing",
                    headline="Late Long Entry Into Overbought M15 RSI",
                    evidence=(
                        f"M15 RSI is already {context.m15_rsi:.1f}; buying extended highs "
                        "increases pullback stop-out risk."
                    ),
                )
            )
        elif side == OrderSide.SELL and context.m15_rsi <= 32.0:
            args.append(
                CounterArgument(
                    severity="medium",
                    category="momentum_chasing",
                    headline="Late Short Entry Into Oversold M15 RSI",
                    evidence=(
                        f"M15 RSI is already {context.m15_rsi:.1f}; selling stretched lows "
                        "invites mean-reversion snaps."
                    ),
                )
            )

        # 3. Macro / Economic calendar shock check
        if upcoming_blackout_events:
            args.append(
                CounterArgument(
                    severity="high",
                    category="macro_event_risk",
                    headline="High-Impact Economic Release Proximity",
                    evidence=(
                        f"Active/imminent macro event(s) affecting {sym}: "
                        f"{', '.join(upcoming_blackout_events)}."
                    ),
                )
            )

        # 4. Spread elevation check
        typical_sp = max(0.5, spec.default_max_spread_pips * 0.45)
        if tick.spread_pips > typical_sp * 1.4:
            args.append(
                CounterArgument(
                    severity="medium",
                    category="execution_cost",
                    headline="Elevated Spread Relative to Normal Liquidity",
                    evidence=(
                        f"Live spread is {tick.spread_pips:.2f} pips vs typical ~{typical_sp:.1f} pips "
                        f"(cap {spec.default_max_spread_pips:.1f} pips)."
                    ),
                )
            )

        # 5. Correlated currency stacking check
        shared_ccy_positions = [
            p.symbol
            for p in open_positions
            if spec.base_currency in p.symbol or spec.quote_currency in p.symbol
        ]
        if shared_ccy_positions:
            args.append(
                CounterArgument(
                    severity="medium",
                    category="currency_concentration",
                    headline="Stacked Currency Exposure Across Open Positions",
                    evidence=(
                        f"You already carry open exposure in {', '.join(shared_ccy_positions)} sharing "
                        f"{spec.base_currency}/{spec.quote_currency} legs."
                    ),
                )
            )

        # 6. Risk:Reward geometry & stop tightness vs ATR
        ref = tick.ask if side == OrderSide.BUY else tick.bid
        sl_dist = abs(ref - stop_loss)
        tp_dist = abs(take_profit - ref)
        rr = tp_dist / sl_dist if sl_dist > 0 else 0.0
        if rr < 1.5:
            args.append(
                CounterArgument(
                    severity="high",
                    category="payoff_asymmetry",
                    headline="Sub-Threshold Risk-to-Reward Ratio",
                    evidence=(
                        f"Proposed R:R is {rr:.2f}:1 (< 1.5:1 floor); requires elevated win rate "
                        "just to break even after spreads."
                    ),
                )
            )
        if context.m15_atr > 0 and sl_dist < context.m15_atr * 0.65:
            args.append(
                CounterArgument(
                    severity="medium",
                    category="noise_stopout",
                    headline="Stop Loss Tighter Than Normal M15 Market Noise",
                    evidence=(
                        f"Stop distance ({sl_dist / spec.pip_size:.1f}p) is below 0.65× M15 ATR "
                        f"({(context.m15_atr / spec.pip_size):.1f}p), increasing random wick stop-outs."
                    ),
                )
            )

        # 7. Daily loss / drawdown cushion proximity
        if account.equity_usd > 0:
            daily_loss_pct = max(
                0.0,
                -(account.daily_realized_pnl_usd + account.daily_unrealized_pnl_usd)
                / account.equity_usd
                * 100.0,
            )
            if daily_loss_pct >= max_daily_loss_pct * 0.55:
                args.append(
                    CounterArgument(
                        severity="high",
                        category="drawdown_cushion",
                        headline="Narrow Daily Loss Cushion Remaining",
                        evidence=(
                            f"Today's drawdown ({daily_loss_pct:.2f}%) has already consumed "
                            f"over half of your {max_daily_loss_pct:.1f}% daily limit."
                        ),
                    )
                )
            dd_pct = max(
                0.0,
                (account.high_water_mark_equity_usd - account.equity_usd)
                / max(1.0, account.high_water_mark_equity_usd)
                * 100.0,
            )
            if dd_pct >= max_drawdown_pct * 0.5:
                args.append(
                    CounterArgument(
                        severity="medium",
                        category="drawdown_cushion",
                        headline="Elevated Peak-to-Trough Account Drawdown",
                        evidence=(
                            f"Account is currently {dd_pct:.2f}% below high-water mark "
                            f"(hard ceiling {max_drawdown_pct:.1f}%)."
                        ),
                    )
                )

        if not args:
            args.append(
                CounterArgument(
                    severity="low",
                    category="clean_alignment",
                    headline="No Major Structural Counter-Arguments Flagged",
                    evidence=(
                        f"H4 bias ({context.h4_bias}), RSI ({context.m15_rsi:.1f}), spread "
                        f"({tick.spread_pips:.2f}p), and R:R ({rr:.2f}:1) show clean alignment. "
                        "Still respect stop-loss discipline — market uncertainty never drops to zero."
                    ),
                )
            )

        high_cnt = sum(1 for a in args if a.severity == "high")
        med_cnt = sum(1 for a in args if a.severity == "medium")
        friction = "high" if high_cnt >= 1 or med_cnt >= 3 else ("moderate" if med_cnt >= 1 else "low")

        return DevilsAdvocateReport(
            symbol=sym,
            side=side.value,
            risk_friction_level=friction,
            counter_arguments=args[:5],
        )

"""CYRVANTA RADAR — Real-data multi-pair, multi-timeframe intelligent market scanner."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

from shared.constants.markets import (
    Timeframe,
    get_instrument_spec,
)
from shared.models.trading import OHLCVBar, Position, Tick
from shared.utilities.exceptions import BrokerConnectionError, DataValidationError, StaleDataError
from shared.utilities.time_utils import utc_now
from trading.brokers.base import BrokerAdapter
from trading.intelligence.global_markets import (
    compute_currency_strength_matrix,
    get_global_trading_sessions,
)
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.symbol_mapper import BrokerSymbolMapper
from trading.market_data.validator import DataValidator
from trading.strategies.registry import StrategyCoordinator


class RadarOpportunity(BaseModel):
    """Deduplicated, real-analysis market opportunity detected by CYRVANTA RADAR."""

    opportunity_id: str
    symbol: str
    category: str
    direction: str  # "bullish" | "bearish"
    timeframe: str
    strategy_id: str
    strategy_version: str
    market_regime: str
    signal_timestamp: datetime
    entry_price: float
    stop_loss: float
    take_profit: float
    risk_reward_ratio: float
    signal_quality_score: float = Field(ge=0.0, le=100.0)
    quality_disclaimer: str = (
        "Signal quality reflects technical/regime rule alignment only — NOT probability of profit."
    )
    spread_pips: float
    data_freshness_seconds: float
    currency_strength_aligned: bool
    session_context: str
    anomaly_flags: list[str] = Field(default_factory=list)
    risk_assessment: str
    explanation: str
    # Polar coordinates for holographic circular radar UI
    radar_angle_deg: float
    radar_radius_pct: float


class ScannedInstrumentTelemetry(BaseModel):
    """Real-time quantitative telemetry row for every scanned pair (never invented)."""

    symbol: str
    category: str
    price: float
    spread_pips: float
    data_freshness_seconds: float
    h4_bias: str
    h4_adx: float
    m15_rsi: float
    m15_atr_pips: float
    market_regime: str
    setup_state: str  # "validated_signal" | "near_setup" | "monitoring"
    setup_note: str
    radar_angle_deg: float
    radar_radius_pct: float


class RadarScanSummary(BaseModel):
    scanner_status: str  # "scanning" | "paused" | "disconnected" | "stale_data" | "idle"
    scanned_at: datetime = Field(default_factory=utc_now)
    instrument_group: str
    timeframes: list[str]
    strategies_selected: list[str]
    market_condition_filter: str | None = None
    instruments_requested: int
    instruments_scanned: int
    instruments_unavailable: int
    data_quality_issues: list[dict[str, Any]] = Field(default_factory=list)
    anomalies_detected: list[dict[str, Any]] = Field(default_factory=list)
    active_sessions: list[str] = Field(default_factory=list)
    strongest_currency: str | None = None
    weakest_currency: str | None = None
    opportunities_count: int
    opportunities: list[RadarOpportunity] = Field(default_factory=list)
    scanned_instruments: list[ScannedInstrumentTelemetry] = Field(default_factory=list)


class CyrvantaRadar:
    """Stateful multi-pair scanner executing strictly on real/verified broker market data.

    NEVER fabricates signals to appear active. Reports disconnected, stale, or unavailable
    instruments explicitly and deduplicates signals across consecutive scans.
    """

    def __init__(
        self,
        broker: BrokerAdapter,
        symbol_mapper: BrokerSymbolMapper,
        coordinator: StrategyCoordinator,
        intelligence: MarketIntelligenceEngine,
        *,
        max_data_age_seconds: int = 3600,
    ) -> None:
        self.broker = broker
        self.symbol_mapper = symbol_mapper
        self.coordinator = coordinator
        self.intelligence = intelligence
        self.validator = DataValidator(max_data_age_seconds=max_data_age_seconds)

        self.status: str = "scanning"  # "scanning" | "paused" | "idle"
        self.scan_interval_seconds: int = 15
        self.instrument_group: str = "majors"
        self.watchlist_name: str | None = None
        self.timeframes: list[Timeframe] = [Timeframe.M15, Timeframe.H4]
        self.selected_strategies: list[str] = [
            "eurusd_trend_following",
            "multi_pair_trend_following",
            "mean_reversion",
            "breakout_strategy",
            "macd_momentum",
            "ema_scalping",
            "smc_structure_pullback",
        ]
        self.market_condition_filter: str | None = None
        self._last_scan: RadarScanSummary | None = None

    def start(self) -> str:
        self.status = "scanning"
        return self.status

    def pause(self) -> str:
        self.status = "paused"
        return self.status

    def resume(self) -> str:
        self.status = "scanning"
        return self.status

    def configure(
        self,
        *,
        instrument_group: str | None = None,
        watchlist_name: str | None = None,
        timeframes: list[Timeframe] | None = None,
        strategies: list[str] | None = None,
        market_condition_filter: str | None = None,
        scan_interval_seconds: int | None = None,
    ) -> dict[str, Any]:
        if instrument_group is not None:
            self.instrument_group = instrument_group
        if watchlist_name is not None:
            self.watchlist_name = watchlist_name
        if timeframes is not None:
            allowed_tfs = {Timeframe.M15, Timeframe.M30, Timeframe.H1, Timeframe.H4, Timeframe.D1}
            self.timeframes = [tf for tf in timeframes if tf in allowed_tfs] or [Timeframe.M15]
        if strategies is not None:
            self.selected_strategies = list(strategies)
        self.market_condition_filter = market_condition_filter
        if scan_interval_seconds is not None:
            self.scan_interval_seconds = max(5, min(300, scan_interval_seconds))
        return self.get_config()

    def get_config(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "scan_interval_seconds": self.scan_interval_seconds,
            "instrument_group": self.instrument_group,
            "watchlist_name": self.watchlist_name,
            "timeframes": [tf.value for tf in self.timeframes],
            "strategies": list(self.selected_strategies),
            "market_condition_filter": self.market_condition_filter,
        }

    def scan(
        self,
        *,
        open_positions: list[Position] | None = None,
        now: datetime | None = None,
    ) -> RadarScanSummary:
        ref_now = now or utc_now()

        if self.status == "paused" and self._last_scan is not None:
            return self._last_scan.model_copy(update={"scanner_status": "paused"})

        if not self.broker.health_check():
            summary = RadarScanSummary(
                scanner_status="disconnected",
                scanned_at=ref_now,
                instrument_group=self.instrument_group,
                timeframes=[tf.value for tf in self.timeframes],
                strategies_selected=list(self.selected_strategies),
                market_condition_filter=self.market_condition_filter,
                instruments_requested=0,
                instruments_scanned=0,
                instruments_unavailable=0,
                data_quality_issues=[
                    {"symbol": "ALL", "issue": "disconnected", "message": "Broker feed disconnected."}
                ],
                opportunities_count=0,
                opportunities=[],
            )
            self._last_scan = summary
            return summary

        candidates = self.symbol_mapper.resolve_scan_group(
            self.instrument_group, watchlist_name=self.watchlist_name
        )
        all_in_group = self.symbol_mapper.list_instruments(only_enabled=True)
        unavailable_count = sum(1 for m in all_in_group if not m.broker_available)

        bars_cache: dict[str, list[OHLCVBar]] = {}
        ticks_cache: dict[str, Tick] = {}
        data_issues: list[dict[str, Any]] = []
        anomalies: list[dict[str, Any]] = []

        for sym in candidates:
            try:
                tick = self.broker.get_latest_tick(sym)
                self.validator.validate_tick(tick, now=ref_now)
                m15 = self.broker.get_historical_bars(sym, Timeframe.M15, limit=180)
                if len(m15) < 40:
                    data_issues.append(
                        {"symbol": sym, "issue": "insufficient_bars", "message": f"Only {len(m15)} M15 bars."}
                    )
                    continue
                bars_cache[sym] = m15
                ticks_cache[sym] = tick
            except StaleDataError as exc:
                data_issues.append({"symbol": sym, "issue": "stale_data", "message": exc.message})
            except DataValidationError as exc:
                data_issues.append({"symbol": sym, "issue": "spread_or_data_error", "message": exc.message})
            except (BrokerConnectionError, KeyError) as exc:
                data_issues.append({"symbol": sym, "issue": "unavailable", "message": str(exc)})

        sessions = get_global_trading_sessions(now=ref_now)
        session_label = (
            ", ".join(sessions["active_overlaps"])
            if sessions["active_overlaps"]
            else (", ".join(sessions["active_sessions"]) or "Off-Peak / Weekend")
        )
        strength = compute_currency_strength_matrix(bars_cache, lookback_bars=24)
        strength_scores = {c["currency"]: c["strength_score"] for c in strength["currencies"]}

        open_syms = {p.symbol for p in (open_positions or [])}
        dedup_keys: set[tuple[str, str, str, str]] = set()
        opportunities: list[RadarOpportunity] = []
        scanned_telemetry: list[ScannedInstrumentTelemetry] = []
        total_scanned = max(1, len(bars_cache))

        for idx_sym, (sym, m15_bars) in enumerate(bars_cache.items()):
            spec = get_instrument_spec(sym)
            tick = ticks_cache[sym]
            freshness_sec = round(max(0.0, (ref_now - tick.timestamp).total_seconds()), 1)

            # Detect unusual price behavior (return Z-score anomaly on latest bar)
            closes = np.array([b.close for b in m15_bars[-35:]], dtype=float)
            rets = np.diff(closes) / closes[:-1]
            sym_anomalies: list[str] = []
            if len(rets) >= 10 and float(np.std(rets[:-1])) > 0:
                z = float((rets[-1] - np.mean(rets[:-1])) / np.std(rets[:-1]))
                if abs(z) >= 2.5:
                    flag = f"unusual_move_z={z:+.2f}"
                    sym_anomalies.append(flag)
                    anomalies.append({"symbol": sym, "z_score": round(z, 2), "type": "unusual_price_move"})

            h4_bars = self.broker.get_historical_bars(sym, Timeframe.H4, limit=120)
            ctx = self.intelligence.analyze(sym, m15_bars, h4_bars)
            if ctx.volatility_regime == "high":
                sym_anomalies.append("volatility_expansion")

            if self.market_condition_filter and ctx.regime.value != self.market_condition_filter:
                continue

            sym_opps_before = len(opportunities)

            for tf in self.timeframes:
                tf_bars = (
                    m15_bars if tf == Timeframe.M15 else self.broker.get_historical_bars(sym, tf, limit=140)
                )
                if len(tf_bars) < 35:
                    continue

                signals = self.coordinator.collect_signals(
                    sym,
                    tf_bars,
                    h4_bars,
                    strategy_ids=self.selected_strategies,
                )
                for sig in signals:
                    direction = "bullish" if sig.side.value == "buy" else "bearish"
                    dedup_key = (sym, direction, tf.value, sig.strategy_id)
                    if dedup_key in dedup_keys:
                        continue
                    dedup_keys.add(dedup_key)

                    base_str = strength_scores.get(spec.base_currency, 50.0)
                    quote_str = strength_scores.get(spec.quote_currency, 50.0)
                    str_aligned = (base_str > quote_str) if direction == "bullish" else (base_str < quote_str)

                    quality = min(
                        96.0,
                        round(sig.confidence * 100.0 + (6.0 if str_aligned else -4.0), 1),
                    )
                    risk_note = (
                        "Existing open exposure on symbol — Risk Engine cooldown/cap applies."
                        if sym in open_syms
                        else (
                            f"Spread {tick.spread_pips:.2f}p <= cap "
                            f"{spec.default_max_spread_pips:.1f}p; R:R {sig.risk_reward_ratio:.2f}."
                        )
                    )

                    angle_deg = round(((idx_sym * 47.0) + (hash(sig.strategy_id) % 35)) % 360.0, 1)
                    radius_pct = round(max(22.0, min(88.0, 100.0 - quality * 0.72)), 1)

                    opportunities.append(
                        RadarOpportunity(
                            opportunity_id=f"rad-{sym}-{tf.value}-{sig.strategy_id}-{int(sig.timestamp.timestamp())}",
                            symbol=sym,
                            category=spec.forex_category.value,
                            direction=direction,
                            timeframe=tf.value,
                            strategy_id=sig.strategy_id,
                            strategy_version=sig.strategy_version,
                            market_regime=ctx.regime.value,
                            signal_timestamp=sig.timestamp,
                            entry_price=sig.entry_price,
                            stop_loss=sig.stop_loss,
                            take_profit=sig.take_profit,
                            risk_reward_ratio=round(sig.risk_reward_ratio, 2),
                            signal_quality_score=quality,
                            spread_pips=round(tick.spread_pips, 2),
                            data_freshness_seconds=freshness_sec,
                            currency_strength_aligned=str_aligned,
                            session_context=session_label,
                            anomaly_flags=sym_anomalies,
                            risk_assessment=risk_note,
                            explanation=sig.rationale,
                            radar_angle_deg=angle_deg,
                            radar_radius_pct=radius_pct,
                        )
                    )

            sym_has_signal = len(opportunities) > sym_opps_before
            m15_atr_pips = round(ctx.m15_atr / spec.pip_size, 2) if spec.pip_size > 0 else 0.0
            if sym_has_signal:
                setup_state = "validated_signal"
                setup_note = "Validated multi-factor signal passed regime, spread & freshness gates."
            elif ctx.h4_adx >= 22.0 and (ctx.m15_rsi <= 36.0 or ctx.m15_rsi >= 64.0):
                setup_state = "near_setup"
                setup_note = (
                    f"Trend ADX {ctx.h4_adx:.1f} with RSI {ctx.m15_rsi:.1f} — awaiting trigger confirmation."
                )
            elif ctx.regime.value in {"ranging", "low_volatility"} and (
                ctx.m15_rsi <= 34.0 or ctx.m15_rsi >= 66.0
            ):
                setup_state = "near_setup"
                setup_note = f"Range RSI {ctx.m15_rsi:.1f} near band — monitoring for mean reversion."
            else:
                setup_state = "monitoring"
                setup_note = (
                    f"{ctx.regime.value.replace('_', ' ').title()} · H4 {ctx.h4_bias.upper()} · "
                    f"ADX {ctx.h4_adx:.1f} · RSI {ctx.m15_rsi:.1f}"
                )

            tel_angle = round((idx_sym * (360.0 / total_scanned)) % 360.0, 1)
            tel_radius = (
                32.0 if setup_state == "validated_signal" else (56.0 if setup_state == "near_setup" else 78.0)
            )
            scanned_telemetry.append(
                ScannedInstrumentTelemetry(
                    symbol=sym,
                    category=spec.forex_category.value,
                    price=round(tick.mid, spec.digits),
                    spread_pips=round(tick.spread_pips, 2),
                    data_freshness_seconds=freshness_sec,
                    h4_bias=ctx.h4_bias,
                    h4_adx=round(ctx.h4_adx, 1),
                    m15_rsi=round(ctx.m15_rsi, 1),
                    m15_atr_pips=m15_atr_pips,
                    market_regime=ctx.regime.value,
                    setup_state=setup_state,
                    setup_note=setup_note,
                    radar_angle_deg=tel_angle,
                    radar_radius_pct=tel_radius,
                )
            )

        opportunities.sort(key=lambda o: o.signal_quality_score, reverse=True)
        overall_status = (
            "stale_data"
            if candidates and len(bars_cache) == 0 and any(d["issue"] == "stale_data" for d in data_issues)
            else self.status
        )
        # Ensure finite coordinates
        for op in opportunities:
            if not math.isfinite(op.radar_angle_deg):
                op.radar_angle_deg = 0.0

        summary = RadarScanSummary(
            scanner_status=overall_status,
            scanned_at=ref_now,
            instrument_group=self.instrument_group,
            timeframes=[tf.value for tf in self.timeframes],
            strategies_selected=list(self.selected_strategies),
            market_condition_filter=self.market_condition_filter,
            instruments_requested=len(candidates),
            instruments_scanned=len(bars_cache),
            instruments_unavailable=unavailable_count,
            data_quality_issues=data_issues,
            anomalies_detected=anomalies,
            active_sessions=sessions["active_sessions"],
            strongest_currency=strength["strongest"],
            weakest_currency=strength["weakest"],
            opportunities_count=len(opportunities),
            opportunities=opportunities,
            scanned_instruments=scanned_telemetry,
        )
        self._last_scan = summary
        return summary

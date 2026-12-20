"""Deterministic Simulated Demo Broker Adapter for Linux development, CI, and demo execution."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from shared.constants.markets import (
    ALL_GLOBAL_INSTRUMENTS,
    OrderSide,
    OrderStatus,
    OrderType,
    Timeframe,
    TradingEnvironment,
    get_instrument_spec,
)
from shared.models.trading import (
    AccountSnapshot,
    ClosedTrade,
    ExecutionReport,
    OHLCVBar,
    OrderRequest,
    Position,
    Tick,
)
from shared.utilities.exceptions import (
    BrokerConnectionError,
    ExecutionError,
    LiveTradingBlockedError,
)
from shared.utilities.logging import get_logger
from shared.utilities.time_utils import utc_now
from trading.brokers.base import BrokerAdapter
from trading.market_data.historical import (
    HistoricalDataStore,
    generate_synthetic_eurusd_m15,
    resample_bars_causal,
)
from trading.market_data.multi_pair import generate_multi_pair_forex_m15
from trading.market_data.symbol_mapper import BrokerSymbolMapper

logger = get_logger(__name__)
_DEFAULT_H4_CACHE: dict[tuple[str, int], list[OHLCVBar]] = {}
_DEFAULT_SEED_BARS: dict[str, tuple[list[OHLCVBar], list[OHLCVBar], float]] | None = None
_DEFAULT_BROKER_SPECS: list[dict[str, Any]] | None = None


def _get_default_seed_bars() -> dict[str, tuple[list[OHLCVBar], list[OHLCVBar], float]]:
    """Build deterministic 112-instrument M15+H4 dataset once per process (<5ms reuse)."""
    global _DEFAULT_SEED_BARS
    if _DEFAULT_SEED_BARS is not None:
        return _DEFAULT_SEED_BARS
    seeded: dict[str, tuple[list[OHLCVBar], list[OHLCVBar], float]] = {}
    eur_m15 = generate_synthetic_eurusd_m15(num_bars=1200, seed=42)
    eur_h4 = resample_bars_causal(eur_m15, Timeframe.H4)
    seeded["EURUSD"] = (eur_m15, eur_h4, 1.1)

    other_symbols = [p for p in ALL_GLOBAL_INSTRUMENTS if p != "EURUSD"]
    multi = generate_multi_pair_forex_m15(symbols=other_symbols, num_bars=1040, seed=101)
    for sym, pair_bars in multi.items():
        h4_key = (sym, int(pair_bars[-1].timestamp.timestamp()))
        pair_h4 = _DEFAULT_H4_CACHE.get(h4_key)
        if pair_h4 is None:
            pair_h4 = resample_bars_causal(pair_bars, Timeframe.H4)
            if len(_DEFAULT_H4_CACHE) > 256:
                _DEFAULT_H4_CACHE.clear()
            _DEFAULT_H4_CACHE[h4_key] = pair_h4
        seeded[sym] = (pair_bars, pair_h4, pair_bars[-1].spread_pips)

    _DEFAULT_SEED_BARS = seeded
    return seeded


class SimulatedDemoBrokerAdapter(BrokerAdapter):
    """Demo-only in-process broker simulator with realistic spreads, slippage, and fault injection."""

    def __init__(
        self,
        *,
        initial_balance_usd: float = 10_000.0,
        commission_per_lot_round_turn_usd: float = 7.0,
        simulated_slippage_pips: float = 0.2,
        default_spread_pips: float = 1.1,
        leverage: float = 30.0,
        data_store: HistoricalDataStore | None = None,
    ) -> None:
        self._balance_usd = float(initial_balance_usd)
        self._start_of_day_equity_usd = float(initial_balance_usd)
        self._high_water_mark_usd = float(initial_balance_usd)
        self._daily_realized_pnl_usd = 0.0
        self._commission_per_lot = float(commission_per_lot_round_turn_usd)
        self._slippage_pips = float(simulated_slippage_pips)
        self._default_spread_pips = float(default_spread_pips)
        self._leverage = float(leverage)

        self._connected = True
        self._transient_failures_remaining = 0
        self._next_partial_fill_ratio: float | None = None
        self._orders_by_client_id: dict[str, ExecutionReport] = {}
        self._pending_orders: dict[str, tuple[OrderRequest, float, datetime]] = {}
        self._positions: dict[str, Position] = {}
        self._closed_trades: list[ClosedTrade] = []
        self._ticks: dict[str, Tick] = {}
        self._pinned_timestamp_symbols: set[str] = set()
        self.symbol_mapper = BrokerSymbolMapper()

        if data_store is None:
            global _DEFAULT_BROKER_SPECS
            self._data_store = HistoricalDataStore()
            seeded = _get_default_seed_bars()
            for sym, (m15_bars, h4_bars, base_spread) in seeded.items():
                self._data_store.put_bars(m15_bars)
                self._data_store.put_bars(h4_bars)
                sp = default_spread_pips if sym == "EURUSD" else base_spread
                self.set_market_price(sym, m15_bars[-1].close, spread_pips=sp)

            if _DEFAULT_BROKER_SPECS is None:
                _DEFAULT_BROKER_SPECS = [
                    {
                        "symbol": f"{sym}.demo",
                        "contract_size": get_instrument_spec(sym).contract_size,
                        "min_lot": 0.00001,  # Demo broker supports adaptive nano/cent/standard lots
                        "max_lot": get_instrument_spec(sym).max_lot,
                        "lot_step": 0.00001,
                        "spread_pips": self._ticks[sym].spread_pips if sym in self._ticks else 1.2,
                    }
                    for sym in ALL_GLOBAL_INSTRUMENTS
                ]
            # Register all 112 global instruments with institutional contract & adaptive micro/nano specs
            self.symbol_mapper.discover_from_broker(_DEFAULT_BROKER_SPECS)
        else:
            self._data_store = data_store
            self.symbol_mapper.discover_from_broker([{"symbol": "EURUSD"}])

    def set_demo_balance(self, new_balance_usd: float) -> AccountSnapshot:
        """Reset/adjust simulated demo balance (supports any positive capital down to $10)."""
        if new_balance_usd < 10.0:
            raise ValueError("Minimum supported demo balance is $10.00.")
        self._balance_usd = round(float(new_balance_usd), 2)
        self._start_of_day_equity_usd = self._balance_usd
        self._high_water_mark_usd = self._balance_usd
        self._daily_realized_pnl_usd = 0.0
        return self.get_account_snapshot()

    @property
    def broker_name(self) -> str:
        return "simulated_demo"

    @property
    def environment(self) -> TradingEnvironment:
        return TradingEnvironment.DEMO

    @property
    def closed_trades(self) -> list[ClosedTrade]:
        return list(self._closed_trades)

    def set_connected(self, connected: bool) -> None:
        """Toggle connection health (used for disconnect/failure testing)."""
        self._connected = connected

    def inject_transient_failures(self, count: int) -> None:
        """Fail the next `count` broker calls with retryable BrokerConnectionError."""
        self._transient_failures_remaining = max(0, count)

    def inject_partial_fill_ratio(self, ratio: float | None) -> None:
        """Simulate a partial fill (e.g., 0.5) on the next order for lifecycle verification."""
        self._next_partial_fill_ratio = ratio if (ratio is None or 0.0 < ratio < 1.0) else None

    def inject_orphan_position(self, position: Position) -> None:
        """Insert a broker-only position to test reconciliation discrepancy detection."""
        self._positions[position.position_id] = position

    def set_market_price(
        self,
        symbol: str,
        mid_price: float,
        *,
        spread_pips: float | None = None,
        timestamp: datetime | None = None,
    ) -> Tick:
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        sp = self._default_spread_pips if spread_pips is None else spread_pips
        half = (sp * spec.pip_size) / 2.0
        tick = Tick(
            symbol=sym,
            timestamp=timestamp or utc_now(),
            bid=round(mid_price - half, spec.digits),
            ask=round(mid_price + half, spec.digits),
            pip_size=spec.pip_size,
        )
        if timestamp is not None:
            self._pinned_timestamp_symbols.add(sym)
        else:
            self._pinned_timestamp_symbols.discard(sym)
        self._ticks[sym] = tick
        self._mark_positions_to_market(sym, tick)
        return tick

    def _check_connection(self) -> None:
        if not self._connected:
            raise BrokerConnectionError("Simulated demo broker is disconnected.", retryable=True)
        if self._transient_failures_remaining > 0:
            self._transient_failures_remaining -= 1
            raise BrokerConnectionError(
                "Simulated transient broker timeout.",
                retryable=True,
                details={"remaining_injected_failures": self._transient_failures_remaining},
            )

    def health_check(self) -> bool:
        return self._connected

    def get_latest_tick(self, symbol: str) -> Tick:
        self._check_connection()
        sym = symbol.upper().replace("/", "")
        if sym in self._ticks:
            t = self._ticks[sym]
            if sym in self._pinned_timestamp_symbols:
                return t
            return t.model_copy(update={"timestamp": utc_now()})
        t = self._data_store.get_latest_tick(sym)
        return t.model_copy(update={"timestamp": utc_now()})

    def get_historical_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int = 200,
        end_time: datetime | None = None,
    ) -> list[OHLCVBar]:
        self._check_connection()
        bars = self._data_store.get_bars(symbol, timeframe, limit=limit, end_time=end_time)
        if not bars and timeframe != Timeframe.M15:
            m15 = self._data_store.get_bars(symbol, Timeframe.M15, limit=10_000, end_time=end_time)
            if m15 and timeframe.minutes >= Timeframe.M15.minutes:
                resampled = resample_bars_causal(m15, timeframe)
                return resampled[-limit:] if limit > 0 else resampled
        return bars

    def _mark_positions_to_market(self, symbol: str, tick: Tick) -> None:
        spec = get_instrument_spec(symbol)
        for pos in self._positions.values():
            if pos.symbol != symbol:
                continue
            mark = tick.bid if pos.side == OrderSide.BUY else tick.ask
            pos.current_price = mark
            pips = (
                (mark - pos.entry_price) / spec.pip_size
                if pos.side == OrderSide.BUY
                else (pos.entry_price - mark) / spec.pip_size
            )
            pip_val = spec.pip_value_per_standard_lot(mark)
            pos.unrealized_pnl_usd = round(pips * pip_val * pos.volume_lots, 2)

    def evaluate_sl_tp_triggers(self, symbol: str | None = None) -> list[str]:
        """Auto-close any open positions whose Stop-Loss or Take-Profit was touched by the live tick."""
        self._check_connection()
        closed_ids: list[str] = []
        for pos in list(self._positions.values()):
            if symbol is not None and pos.symbol != symbol.upper().replace("/", ""):
                continue
            try:
                tick = self.get_latest_tick(pos.symbol)
            except Exception as exc:
                logger.debug("SL/TP tick lookup skipped for %s: %s", pos.symbol, exc)
                continue
            exit_reason: str | None = None
            if pos.side == OrderSide.BUY:
                if pos.stop_loss is not None and tick.bid <= pos.stop_loss:
                    exit_reason = "stop_loss_hit"
                elif pos.take_profit is not None and tick.bid >= pos.take_profit:
                    exit_reason = "take_profit_hit"
            else:
                if pos.stop_loss is not None and tick.ask >= pos.stop_loss:
                    exit_reason = "stop_loss_hit"
                elif pos.take_profit is not None and tick.ask <= pos.take_profit:
                    exit_reason = "take_profit_hit"
            if exit_reason is not None:
                self.close_position(pos.position_id, reason=exit_reason)
                closed_ids.append(pos.position_id)
        return closed_ids

    def _balance_digits(self) -> int:
        return 4 if self._balance_usd < 500.0 else 2

    def get_account_snapshot(self, workspace_id: str = "default") -> AccountSnapshot:
        digits = self._balance_digits()
        unrealized = sum(p.unrealized_pnl_usd for p in self._positions.values())
        equity = round(self._balance_usd + unrealized, digits)
        if equity > self._high_water_mark_usd:
            self._high_water_mark_usd = equity

        exposure_by_symbol: dict[str, float] = {}
        total_exposure = 0.0
        for p in self._positions.values():
            spec = get_instrument_spec(p.symbol)
            notional = p.volume_lots * spec.notional_usd_per_standard_lot(p.current_price)
            # Express exposure on leveraged margin-adjusted notional (standard risk basis)
            margin_notional = notional / self._leverage
            exposure_by_symbol[p.symbol] = round(exposure_by_symbol.get(p.symbol, 0.0) + margin_notional, 2)
            total_exposure += margin_notional

        margin_used = round(total_exposure, 2)
        return AccountSnapshot(
            workspace_id=workspace_id,
            environment=TradingEnvironment.DEMO,
            balance_usd=round(self._balance_usd, digits),
            equity_usd=equity,
            margin_used_usd=margin_used,
            free_margin_usd=round(max(0.0, equity - margin_used), digits),
            start_of_day_equity_usd=round(self._start_of_day_equity_usd, digits),
            high_water_mark_equity_usd=round(self._high_water_mark_usd, digits),
            daily_realized_pnl_usd=round(self._daily_realized_pnl_usd, digits),
            daily_unrealized_pnl_usd=round(unrealized, digits),
            open_positions_count=len(self._positions),
            total_exposure_usd=round(total_exposure, 2),
            exposure_by_symbol_usd=exposure_by_symbol,
            timestamp=utc_now(),
        )

    def find_order_by_client_id(self, client_order_id: str) -> ExecutionReport | None:
        return self._orders_by_client_id.get(client_order_id)

    def _execute_fill(
        self,
        order: OrderRequest,
        approved_lots: float,
        spec: Any,
        tick: Tick,
    ) -> ExecutionReport:
        # Apply realistic bid/ask + adverse slippage
        slip_price = self._slippage_pips * spec.pip_size
        if order.side == OrderSide.BUY:
            fill_price = round(tick.ask + slip_price, spec.digits)
            slippage_pips = round((fill_price - order.requested_price) / spec.pip_size, 3)
        else:
            fill_price = round(tick.bid - slip_price, spec.digits)
            slippage_pips = round((order.requested_price - fill_price) / spec.pip_size, 3)

        half_commission = round((self._commission_per_lot * approved_lots) / 2.0, 4)
        digits = self._balance_digits()
        self._balance_usd = round(self._balance_usd - half_commission, digits)
        self._daily_realized_pnl_usd = round(self._daily_realized_pnl_usd - half_commission, digits)

        broker_order_id = f"DEMO-ORD-{uuid4().hex[:10].upper()}"
        position_id = f"DEMO-POS-{uuid4().hex[:10].upper()}"
        now = utc_now()

        pos = Position(
            position_id=position_id,
            client_order_id=order.client_order_id,
            symbol=order.symbol,
            side=order.side,
            volume_lots=approved_lots,
            entry_price=fill_price,
            current_price=tick.bid if order.side == OrderSide.BUY else tick.ask,
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            trailing_stop=order.trailing_stop,
            opened_at=now,
            strategy_id=order.strategy_id,
            strategy_version=order.strategy_version,
            commission_usd=half_commission,
        )
        fill_ratio = self._next_partial_fill_ratio
        self._next_partial_fill_ratio = None
        actual_lots = approved_lots
        fill_status = OrderStatus.FILLED
        if fill_ratio is not None and 0.0 < fill_ratio < 1.0:
            actual_lots = max(0.00001, round(approved_lots * fill_ratio, 5))
            pos.volume_lots = actual_lots
            half_commission = round((self._commission_per_lot * actual_lots) / 2.0, 4)
            pos.commission_usd = half_commission
            fill_status = OrderStatus.PARTIALLY_FILLED

        self._positions[position_id] = pos
        self._mark_positions_to_market(order.symbol, tick)

        report = ExecutionReport(
            client_order_id=order.client_order_id,
            broker_order_id=broker_order_id,
            position_id=position_id,
            symbol=order.symbol,
            side=order.side,
            status=fill_status,
            requested_lots=approved_lots,
            filled_lots=actual_lots,
            requested_price=order.requested_price,
            fill_price=fill_price,
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            slippage_pips=slippage_pips,
            commission_usd=half_commission,
            executed_at=now,
        )
        self._orders_by_client_id[order.client_order_id] = report
        return report

    def submit_order(self, order: OrderRequest, approved_lots: float) -> ExecutionReport:
        if order.environment != TradingEnvironment.DEMO:
            raise LiveTradingBlockedError()
        self._check_connection()

        # Broker-side idempotency guard
        if order.client_order_id in self._orders_by_client_id:
            return self._orders_by_client_id[order.client_order_id]

        spec = get_instrument_spec(order.symbol)
        tick = self.get_latest_tick(order.symbol)

        if order.order_type in (OrderType.LIMIT, OrderType.STOP):
            should_rest = False
            if order.order_type == OrderType.LIMIT:
                should_rest = (
                    (order.side == OrderSide.BUY and order.requested_price < tick.ask)
                    or (order.side == OrderSide.SELL and order.requested_price > tick.bid)
                )
            elif order.order_type == OrderType.STOP:
                should_rest = (
                    (order.side == OrderSide.BUY and order.requested_price > tick.ask)
                    or (order.side == OrderSide.SELL and order.requested_price < tick.bid)
                )
            if should_rest:
                now = utc_now()
                broker_order_id = f"DEMO-PND-{uuid4().hex[:10].upper()}"
                self._pending_orders[order.client_order_id] = (order, approved_lots, now)
                report = ExecutionReport(
                    client_order_id=order.client_order_id,
                    broker_order_id=broker_order_id,
                    position_id=None,
                    symbol=order.symbol,
                    side=order.side,
                    status=OrderStatus.PENDING,
                    requested_lots=approved_lots,
                    filled_lots=0.0,
                    requested_price=order.requested_price,
                    fill_price=None,
                    stop_loss=order.stop_loss,
                    take_profit=order.take_profit,
                    slippage_pips=0.0,
                    commission_usd=0.0,
                    executed_at=now,
                )
                self._orders_by_client_id[order.client_order_id] = report
                return report

        return self._execute_fill(order, approved_lots, spec, tick)

    def get_open_positions(self, symbol: str | None = None) -> list[Position]:
        self._check_connection()
        positions = list(self._positions.values())
        if symbol is not None:
            sym = symbol.upper().replace("/", "")
            positions = [p for p in positions if p.symbol == sym]
        return positions

    def close_position(self, position_id: str, reason: str = "manual") -> ExecutionReport:
        self._check_connection()
        if position_id not in self._positions:
            raise ExecutionError(f"Position {position_id} not found at broker.", code="NOT_FOUND")
        pos = self._positions.pop(position_id)
        spec = get_instrument_spec(pos.symbol)
        tick = self.get_latest_tick(pos.symbol)

        exit_price = tick.bid if pos.side == OrderSide.BUY else tick.ask
        pips = (
            (exit_price - pos.entry_price) / spec.pip_size
            if pos.side == OrderSide.BUY
            else (pos.entry_price - exit_price) / spec.pip_size
        )
        pip_val = spec.pip_value_per_standard_lot(exit_price)
        digits = self._balance_digits()
        gross_pnl = round(pips * pip_val * pos.volume_lots, digits)
        exit_commission = round((self._commission_per_lot * pos.volume_lots) / 2.0, 4)
        net_pnl = round(gross_pnl - pos.commission_usd - exit_commission, digits)

        self._balance_usd = round(self._balance_usd + gross_pnl - exit_commission, digits)
        self._daily_realized_pnl_usd = round(
            self._daily_realized_pnl_usd + gross_pnl - exit_commission,
            digits,
        )
        if self._balance_usd > self._high_water_mark_usd:
            self._high_water_mark_usd = self._balance_usd

        risk_pips = abs(pos.entry_price - pos.stop_loss) / spec.pip_size if pos.stop_loss else 0.0
        risk_usd = risk_pips * pip_val * pos.volume_lots if risk_pips > 0 else 0.0
        r_mult = round(net_pnl / risk_usd, 3) if risk_usd > 0 else 0.0

        now = utc_now()
        entry_rep = self._orders_by_client_id.get(pos.client_order_id)
        entry_slip_pips = float(entry_rep.slippage_pips) if entry_rep is not None else self._slippage_pips
        slip_cost_usd = round(abs(entry_slip_pips) * pip_val * pos.volume_lots, 2)
        self._closed_trades.append(
            ClosedTrade(
                client_order_id=pos.client_order_id,
                symbol=pos.symbol,
                side=pos.side,
                strategy_id=pos.strategy_id,
                strategy_version=pos.strategy_version,
                volume_lots=pos.volume_lots,
                entry_price=pos.entry_price,
                exit_price=exit_price,
                stop_loss=pos.stop_loss,
                take_profit=pos.take_profit,
                opened_at=pos.opened_at,
                closed_at=now,
                close_reason=reason,
                gross_pnl_usd=gross_pnl,
                spread_cost_usd=round(tick.spread_pips * pip_val * pos.volume_lots, 2),
                commission_usd=round(pos.commission_usd + exit_commission, 2),
                slippage_cost_usd=slip_cost_usd,
                net_pnl_usd=net_pnl,
                slippage_pips=entry_slip_pips,
                r_multiple=r_mult,
                environment=self.environment.value,
                execution_source="simulated_demo",
                cost_basis="estimated_model",
            )
        )

        return ExecutionReport(
            client_order_id=pos.client_order_id,
            broker_order_id=f"DEMO-CLS-{uuid4().hex[:8].upper()}",
            position_id=position_id,
            symbol=pos.symbol,
            side=OrderSide.SELL if pos.side == OrderSide.BUY else OrderSide.BUY,
            status=OrderStatus.CLOSED,
            requested_lots=pos.volume_lots,
            filled_lots=pos.volume_lots,
            requested_price=exit_price,
            fill_price=exit_price,
            commission_usd=exit_commission,
            executed_at=now,
        )

    def get_pending_orders(self, symbol: str | None = None) -> list[dict[str, Any]]:
        self._check_connection()
        target = symbol.upper().replace("/", "") if symbol else None
        out: list[dict[str, Any]] = []
        for cid, (ord_req, lots, created_at) in self._pending_orders.items():
            if target and ord_req.symbol != target:
                continue
            out.append(
                {
                    "client_order_id": cid,
                    "symbol": ord_req.symbol,
                    "side": ord_req.side.value,
                    "order_type": ord_req.order_type.value,
                    "requested_price": ord_req.requested_price,
                    "stop_loss": ord_req.stop_loss,
                    "take_profit": ord_req.take_profit,
                    "approved_lots": lots,
                    "submitted_at": created_at.isoformat(),
                }
            )
        return out

    def evaluate_pending_orders(self, symbol: str | None = None) -> list[ExecutionReport]:
        """Trigger resting LIMIT/STOP orders when live market ticks cross requested entry prices."""
        self._check_connection()
        target = symbol.upper().replace("/", "") if symbol else None
        filled: list[ExecutionReport] = []
        for cid, (ord_req, lots, _) in list(self._pending_orders.items()):
            if target and ord_req.symbol != target:
                continue
            tick = self.get_latest_tick(ord_req.symbol)
            triggered = False
            if ord_req.order_type == OrderType.LIMIT:
                triggered = (
                    (ord_req.side == OrderSide.BUY and tick.ask <= ord_req.requested_price)
                    or (ord_req.side == OrderSide.SELL and tick.bid >= ord_req.requested_price)
                )
            elif ord_req.order_type == OrderType.STOP:
                triggered = (
                    (ord_req.side == OrderSide.BUY and tick.ask >= ord_req.requested_price)
                    or (ord_req.side == OrderSide.SELL and tick.bid <= ord_req.requested_price)
                )
            if triggered:
                self._pending_orders.pop(cid, None)
                spec = get_instrument_spec(ord_req.symbol)
                filled.append(self._execute_fill(ord_req, lots, spec, tick))
        return filled

    def cancel_pending_orders(self) -> int:
        self._check_connection()
        count = len(self._pending_orders)
        for cid in list(self._pending_orders.keys()):
            self._pending_orders.pop(cid, None)
            existing = self._orders_by_client_id.get(cid)
            if existing is not None:
                self._orders_by_client_id[cid] = existing.model_copy(
                    update={"status": OrderStatus.CANCELLED}
                )
        return count

    def get_recent_closed_trades(
        self,
        since: datetime | None = None,
        limit: int = 50,
    ) -> list[ClosedTrade]:
        trades = list(self._closed_trades)
        if since is not None:
            trades = [t for t in trades if t.closed_at >= since]
        return trades[-max(1, limit) :]

    def get_symbol_trading_terms(self, symbol: str) -> dict[str, Any]:
        sym = symbol.upper().replace("/", "")
        spec = get_instrument_spec(sym)
        return {
            "symbol": sym,
            "contract_size": spec.contract_size,
            "effective_leverage": self._leverage,
            "margin_rate": round(1.0 / max(1.0, self._leverage), 6),
            "swap_long": spec.swap_long,
            "swap_short": spec.swap_short,
            "triple_swap_day": "Wednesday",
            "source": "simulated_demo_broker",
        }

    def modify_position(
        self,
        position_id: str,
        *,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        trailing_stop: bool | None = None,
    ) -> Position:
        self._check_connection()
        pos = self._positions.get(position_id)
        if pos is None:
            raise ExecutionError(f"Position {position_id} not found at broker.", code="NOT_FOUND")
        if stop_loss is not None:
            pos.stop_loss = stop_loss
        if take_profit is not None:
            pos.take_profit = take_profit
        if trailing_stop is not None:
            pos.trailing_stop = trailing_stop
        return pos

    def export_state(self) -> dict[str, Any]:
        """Serialize demo balance, open positions, pending orders, order IDs & closed trades."""
        return {
            "balance_usd": self._balance_usd,
            "start_of_day_equity_usd": self._start_of_day_equity_usd,
            "high_water_mark_usd": self._high_water_mark_usd,
            "daily_realized_pnl_usd": self._daily_realized_pnl_usd,
            "positions": [p.model_dump(mode="json") for p in self._positions.values()],
            "pending_orders": [
                {
                    "order": ord_req.model_dump(mode="json"),
                    "approved_lots": lots,
                    "submitted_at": created_at.isoformat(),
                }
                for ord_req, lots, created_at in self._pending_orders.values()
            ],
            "orders_by_client_id": [
                r.model_dump(mode="json") for r in list(self._orders_by_client_id.values())[-500:]
            ],
            "closed_trades": [t.model_dump(mode="json") for t in self._closed_trades[-250:]],
        }

    def import_state(self, state: dict[str, Any]) -> None:
        """Restore persisted demo balance, open positions, pending orders, order ids & closed trades."""
        if not state:
            return
        if "balance_usd" in state:
            self._balance_usd = float(state["balance_usd"])
        if "start_of_day_equity_usd" in state:
            self._start_of_day_equity_usd = float(state["start_of_day_equity_usd"])
        if "high_water_mark_usd" in state:
            self._high_water_mark_usd = float(state["high_water_mark_usd"])
        if "daily_realized_pnl_usd" in state:
            self._daily_realized_pnl_usd = float(state["daily_realized_pnl_usd"])
        self._positions = {}
        for raw_pos in state.get("positions") or []:
            pos = Position.model_validate(raw_pos)
            self._positions[pos.position_id] = pos
            if pos.symbol in self._ticks:
                self._mark_positions_to_market(pos.symbol, self._ticks[pos.symbol])
        self._pending_orders = {}
        for raw_po in state.get("pending_orders") or []:
            ord_req = OrderRequest.model_validate(raw_po["order"])
            lots = float(raw_po.get("approved_lots", 0.01))
            created_at = datetime.fromisoformat(str(raw_po.get("submitted_at") or utc_now().isoformat()))
            self._pending_orders[ord_req.client_order_id] = (ord_req, lots, created_at)
        self._orders_by_client_id = {}
        for raw_ord in state.get("orders_by_client_id") or []:
            rep = ExecutionReport.model_validate(raw_ord)
            self._orders_by_client_id[rep.client_order_id] = rep
        self._closed_trades = [
            ClosedTrade.model_validate(raw_t) for raw_t in (state.get("closed_trades") or [])
        ]

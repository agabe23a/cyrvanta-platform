"""24/7 Headless Background Execution, Tick Maintenance & Alert Daemon."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from shared.utilities.logging import get_logger
from shared.utilities.time_utils import utc_now
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter

logger = get_logger(__name__)


class BackgroundTradingDaemon:
    """Always-on asyncio worker managing open-position SL/TP ratchets, alerts & armed bot cycles.

    Runs independently of open browser tabs inside FastAPI's lifespan, recording real heartbeat
    telemetry into SystemObservatory and broadcasting live updates to connected WebSocket clients.
    """

    def __init__(self, app: Any, *, interval_seconds: int = 15) -> None:
        self._app = app
        self._interval = max(2, interval_seconds)
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self.cycles_executed: int = 0
        self.last_tick_utc: datetime | None = None
        self.last_error: str | None = None

    @property
    def is_running(self) -> bool:
        return self._running and self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.is_running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="cyrvanta-bg-trading-daemon")
        logger.info("Started 24/7 background trading daemon (interval=%ss)", self._interval)

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Stopped 24/7 background trading daemon")

    async def run_once(self) -> dict[str, Any]:
        """Execute one headless pass across all active workspaces (single-leader safe)."""
        scaling = getattr(self._app.state, "scaling", None)
        if scaling is not None and not scaling.acquire_worker_leader_lock(
            ttl_seconds=max(15, self._interval * 2)
        ):
            return {
                "skipped": True,
                "reason": "standby_replica_not_leader",
                "timestamp": utc_now().isoformat(),
            }
        runtime_mgr = getattr(self._app.state, "runtime_manager", None)
        obs = getattr(self._app.state, "observatory", None)
        ws_hub = getattr(self._app.state, "ws_hub", None)
        workspaces_checked = 0
        alerts_triggered = 0
        bot_cycles = 0
        pos_adjustments = 0

        if runtime_mgr is not None:
            # Hydrate persisted workspaces with bots/positions (fixes standalone worker container)
            factory = getattr(self._app.state, "session_factory", None)
            if factory is not None and not runtime_mgr._runtimes:
                try:
                    from sqlalchemy import select as sa_select

                    from backend.database.models import WorkspaceModel

                    with factory() as init_db:
                        for ws_row in init_db.scalars(sa_select(WorkspaceModel).limit(100)).all():
                            runtime_mgr.get_or_create(ws_row, ws_row.risk_config, db=init_db)
                except Exception as exc:
                    logger.debug("Background daemon workspace bootstrap skipped: %s", exc)

            for ws_id, rt in list(runtime_mgr._runtimes.items()):
                workspaces_checked += 1
                try:
                    # 1. Evaluate armed price & spread alerts
                    alerts = rt.alert_engine.list_alerts(ws_id)
                    syms = {a.symbol for a in alerts if a.active and not a.triggered}
                    for sym in syms:
                        try:
                            tick = rt.broker.get_latest_tick(sym)
                            fired = rt.alert_engine.evaluate_tick(tick)
                            alerts_triggered += len(fired)
                            if fired and ws_hub is not None:
                                await ws_hub.broadcast(
                                    ws_id,
                                    {
                                        "type": "alert_triggered",
                                        "alerts": [f.model_dump(mode="json") for f in fired],
                                        "timestamp": utc_now().isoformat(),
                                    },
                                )
                        except Exception as exc:
                            logger.debug("Daemon alert tick error on %s: %s", sym, exc)

                    # 2. Run armed bot cycles OR stand-alone open-position BE/Trailing + SL/TP management
                    ws_dirty = False
                    cut_closed_ids: list[str] = []
                    auto_exec_events: list[tuple[Any, Any, Any, Any]] = []
                    with rt.lock:
                        if rt.bot_orchestrator.config.enabled:
                            rep = rt.bot_orchestrator.run_cycle()
                            bot_cycles += 1
                            pos_adjustments += rep.position_adjustments
                            cut_closed_ids.extend(rt.bot_orchestrator.drain_sl_tp_closed_ids())
                            auto_exec_events.extend(rt.bot_orchestrator.drain_executed_events())
                            if (
                                rep.autonomous_orders_submitted > 0
                                or rep.position_adjustments > 0
                                or rep.proposals_staged > 0
                                or cut_closed_ids
                                or auto_exec_events
                            ):
                                ws_dirty = True
                        else:
                            if rt.broker.health_check():
                                if hasattr(rt.broker, "evaluate_pending_orders"):
                                    try:
                                        filled_pnd = rt.broker.evaluate_pending_orders()
                                        if filled_pnd:
                                            pos_adjustments += len(filled_pnd)
                                            ws_dirty = True
                                    except Exception as exc:
                                        logger.debug("Daemon pending orders check skipped: %s", exc)
                                if hasattr(rt.broker, "evaluate_sl_tp_triggers"):
                                    try:
                                        hit_ids = rt.broker.evaluate_sl_tp_triggers()
                                        if hit_ids:
                                            pos_adjustments += len(hit_ids)
                                            cut_closed_ids.extend(hit_ids)
                                            ws_dirty = True
                                    except Exception as exc:
                                        logger.debug("Daemon SL/TP check skipped: %s", exc)
                                open_positions = rt.broker.get_open_positions()
                                for pos in open_positions:
                                    try:
                                        t = rt.broker.get_latest_tick(pos.symbol)
                                        evts = rt.position_manager.evaluate_position(pos, t)
                                        if evts:
                                            try:
                                                rt.execution_engine.modify_position(
                                                    pos.position_id,
                                                    stop_loss=pos.stop_loss,
                                                    take_profit=pos.take_profit,
                                                    trailing_stop=pos.trailing_stop,
                                                )
                                            except Exception as mod_exc:
                                                logger.debug(
                                                    "Daemon broker modify skipped for %s: %s",
                                                    pos.position_id,
                                                    mod_exc,
                                                )
                                            pos_adjustments += len(evts)
                                            ws_dirty = True
                                        cur_px = t.bid if pos.side.value == "buy" else t.ask
                                        rt.shadow_playbook.update_excursion(
                                            trade_id=pos.position_id,
                                            current_price=cur_px,
                                        )
                                    except Exception as exc:
                                        logger.debug(
                                            "Daemon position adjust error on %s: %s", pos.symbol, exc
                                        )

                        # ALWAYS enforce server-side Immediate Cut guard on active A+ 4-Leg Scalp Bursts
                        # (whether bot orchestrator is enabled or disabled)
                        if rt.broker.health_check():
                            try:
                                active_open = rt.broker.get_open_positions()
                                for burst in rt.scalp_burst.list_bursts(
                                    environment=rt.bot_orchestrator.environment
                                ):
                                    if burst.get("status") != "ACTIVE":
                                        continue
                                    try:
                                        bt = rt.broker.get_latest_tick(burst["symbol"])
                                        should_cut, cut_reason = rt.scalp_burst.check_immediate_cut(
                                            burst_id=burst["burst_id"],
                                            tick=bt,
                                            open_positions=active_open,
                                        )
                                        if should_cut and cut_reason:
                                            for pid in burst.get("position_ids", []):
                                                try:
                                                    rt.execution_engine.close_position(
                                                        pid, reason="scalp_immediate_cut"
                                                    )
                                                    pos_adjustments += 1
                                                    cut_closed_ids.append(pid)
                                                    ws_dirty = True
                                                except Exception as exc:
                                                    logger.debug("Scalp burst leg close skipped: %s", exc)
                                            rt.scalp_burst.mark_cut(burst["burst_id"], cut_reason)
                                            ws_dirty = True
                                    except Exception as exc:
                                        logger.debug("Daemon scalp burst cut check error: %s", exc)
                            except Exception as exc:
                                logger.debug("Daemon scalp burst scan skipped: %s", exc)

                        # Periodic automated broker/position reconciliation (every 4th daemon cycle)
                        if self.cycles_executed % 4 == 0 and rt.broker.health_check():
                            try:
                                rec_rep = rt.execution_engine.reconcile_positions(halt_on_mismatch=True)
                                if obs is not None:
                                    obs.record_job_run(
                                        "position_reconciliation",
                                        status="operational" if rec_rep.is_clean else "degraded",
                                    )
                            except Exception as exc:
                                logger.debug("Daemon periodic reconciliation skipped: %s", exc)

                    if ws_dirty:
                        factory = getattr(self._app.state, "session_factory", None)
                        if factory is not None:
                            from backend.database.models import WorkspaceModel

                            with factory() as db:
                                ws_row = db.get(WorkspaceModel, ws_id)
                                if ws_row is not None and auto_exec_events:
                                    for ord_req, app_res, exec_rep, audit_rec in auto_exec_events:
                                        runtime_mgr.record_order_outcome(
                                            db,
                                            rt,
                                            ws_row,
                                            order=ord_req,
                                            approval=app_res,
                                            report=exec_rep,
                                            audit=audit_rec,
                                            event_type="bot_autonomous_order",
                                            summary=f"Bot {ord_req.symbol} {ord_req.side.value.upper()}",
                                            position_id_hint=exec_rep.position_id,
                                        )
                                if ws_row is not None and cut_closed_ids:
                                    for pid in cut_closed_ids:
                                        runtime_mgr.record_close_outcome(
                                            db, rt, ws_row, position_id=pid
                                        )
                                runtime_mgr.persist_broker_state(db, rt)
                                runtime_mgr.persist_intelligence_state(db, rt)

                    if not isinstance(rt.broker, SimulatedDemoBrokerAdapter) and rt.broker.health_check():
                        factory = getattr(self._app.state, "session_factory", None)
                        if factory is not None:
                            from backend.database.models import WorkspaceModel

                            try:
                                with factory() as sync_db:
                                    ws_row = sync_db.get(WorkspaceModel, ws_id)
                                    if ws_row is not None:
                                        imported = runtime_mgr.sync_external_broker_trades(
                                            sync_db, rt, ws_row
                                        )
                                        if imported > 0:
                                            pos_adjustments += imported
                            except Exception as exc:
                                logger.debug("Daemon external trade sync skipped for %s: %s", ws_id, exc)

                    # 3. Broadcast live snapshot to any subscribed WebSocket dashboard clients
                    if ws_hub is not None and ws_hub.has_clients(ws_id):
                        try:
                            acct = rt.broker.get_account_snapshot(workspace_id=ws_id)
                            eur_tick = rt.broker.get_latest_tick("EURUSD")
                            open_pos = [
                                p.model_dump(mode="json") for p in rt.broker.get_open_positions()
                            ]
                            await ws_hub.broadcast(
                                ws_id,
                                {
                                    "type": "telemetry_tick",
                                    "workspace_id": ws_id,
                                    "timestamp": utc_now().isoformat(),
                                    "broker_healthy": True,
                                    "eurusd": eur_tick.model_dump(mode="json"),
                                    "equity_usd": acct.equity_usd,
                                    "open_positions": open_pos,
                                    "pending_proposals_count": len(
                                        rt.bot_orchestrator.list_proposals(only_pending=True)
                                    ),
                                },
                            )
                        except Exception as exc:
                            logger.debug("WS broadcast skipped for offline broker %s: %s", ws_id, exc)
                except Exception as exc:
                    self.last_error = str(exc)
                    logger.warning("Background daemon workspace %s error: %s", ws_id, exc)

        self.cycles_executed += 1
        self.last_tick_utc = utc_now()
        if obs is not None:
            obs.record_job_run("background_trading_daemon", status="operational")
        return {
            "cycles_executed": self.cycles_executed,
            "workspaces_checked": workspaces_checked,
            "alerts_triggered": alerts_triggered,
            "bot_cycles": bot_cycles,
            "position_adjustments": pos_adjustments,
            "last_tick_utc": self.last_tick_utc.isoformat(),
        }

    async def _loop(self) -> None:
        while self._running:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.last_error = str(exc)
                logger.warning("Background trading daemon tick failed: %s", exc)
            await asyncio.sleep(self._interval)

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "running": self.is_running,
            "interval_seconds": self._interval,
            "cycles_executed": self.cycles_executed,
            "last_tick_utc": self.last_tick_utc.isoformat() if self.last_tick_utc else None,
            "last_error": self.last_error,
        }

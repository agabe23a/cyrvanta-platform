"""Real-Time Authenticated WebSocket Telemetry & Live Tick Streaming Hub."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from backend.authentication.security import decode_jwt_token
from backend.database.models import UserModel, UserSessionModel, WorkspaceModel
from shared.constants.markets import ADMIN_ROLES
from shared.utilities.exceptions import BrokerConnectionError
from shared.utilities.logging import get_logger
from shared.utilities.time_utils import ensure_utc, utc_now

logger = get_logger(__name__)
router = APIRouter(tags=["WebSocket Streaming"])


class WorkspaceWebSocketHub:
    """Manages tenant-isolated WebSocket connections keyed by workspace_id."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}

    async def connect(self, workspace_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.setdefault(workspace_id, set()).add(ws)

    def disconnect(self, workspace_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(workspace_id)
        if conns:
            conns.discard(ws)
            if not conns:
                self._connections.pop(workspace_id, None)

    def has_clients(self, workspace_id: str) -> bool:
        return bool(self._connections.get(workspace_id))

    def total_connections(self) -> int:
        return sum(len(s) for s in self._connections.values())

    async def broadcast(self, workspace_id: str, payload: dict[str, Any]) -> None:
        conns = list(self._connections.get(workspace_id, set()))
        dead: list[WebSocket] = []
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(workspace_id, ws)


@router.websocket("/api/v1/ws/{workspace_id}")
async def workspace_live_stream(
    websocket: WebSocket,
    workspace_id: str,
    token: str = "",
    symbols: str = "EURUSD,GBPUSD,USDJPY,XAUUSD,US100,BTCUSD",
) -> None:
    """Authenticated multi-symbol WebSocket streaming live ticks, open positions & bot telemetry."""
    app = websocket.app
    settings = app.state.settings
    hub: WorkspaceWebSocketHub = app.state.ws_hub

    # Validate JWT & workspace authorization before accepting socket
    try:
        payload = decode_jwt_token(token, settings=settings, expected_type="access")
        user_id = str(payload.get("sub", ""))
        session_id = payload.get("jti") or payload.get("sid")
    except Exception:
        await websocket.close(code=4401, reason="Unauthorized token")
        return

    db: Session = app.state.session_factory()
    try:
        if session_id:
            user_session = db.get(UserSessionModel, str(session_id))
            if (
                user_session is None
                or user_session.user_id != user_id
                or user_session.revoked
                or ensure_utc(user_session.expires_at) <= utc_now()
            ):
                await websocket.close(code=4401, reason="Session revoked or expired")
                return
        user = db.get(UserModel, user_id)
        workspace = db.get(WorkspaceModel, workspace_id)
        if (
            user is None
            or not user.is_active
            or user.account_status != "active"
            or workspace is None
            or (workspace.owner_id != user.id and user.role not in ADMIN_ROLES)
        ):
            await websocket.close(code=4403, reason="Forbidden workspace")
            return
        if len(hub._connections.get(workspace_id, set())) >= 25:
            await websocket.close(code=4429, reason="Too many concurrent WebSocket connections")
            return
        rt = app.state.runtime_manager.get_or_create(workspace, workspace.risk_config, db=db)
    finally:
        db.close()

    watched: list[str] = [s.strip().upper().replace("/", "") for s in symbols.split(",") if s.strip()][
        :20
    ] or ["EURUSD"]

    def _build_frame(frame_type: str) -> dict[str, Any]:
        with rt.lock:
            broker_healthy = True
            broker_error: str | None = None
            equity_usd = 0.0
            open_positions_payload: list[dict[str, Any]] = []
            try:
                acct = rt.broker.get_account_snapshot(workspace_id=workspace_id)
                equity_usd = acct.equity_usd
            except BrokerConnectionError as exc:
                broker_healthy = False
                broker_error = str(exc)
            except Exception as exc:
                broker_healthy = False
                broker_error = str(exc)

            tick_map: dict[str, Any] = {}
            for sym in watched:
                try:
                    t = rt.broker.get_latest_tick(sym)
                    tick_map[sym] = {
                        **t.model_dump(mode="json"),
                        "mid": t.mid,
                        "spread_pips": round(t.spread_pips, 2),
                    }
                except Exception as exc:
                    logger.debug("WS tick lookup skipped for %s: %s", sym, exc)
            eur_tick = tick_map.get("EURUSD")
            if eur_tick is None:
                try:
                    t0 = rt.broker.get_latest_tick("EURUSD")
                    eur_tick = {
                        **t0.model_dump(mode="json"),
                        "mid": t0.mid,
                        "spread_pips": round(t0.spread_pips, 2),
                    }
                except Exception as exc:
                    broker_healthy = False
                    broker_error = broker_error or str(exc)

            try:
                open_positions_payload = [
                    p.model_dump(mode="json") for p in rt.broker.get_open_positions()
                ]
            except Exception as exc:
                broker_healthy = False
                broker_error = broker_error or str(exc)

            return {
                "type": frame_type,
                "workspace_id": workspace_id,
                "timestamp": utc_now().isoformat(),
                "broker_adapter": rt.broker.broker_name,
                "broker_healthy": broker_healthy,
                "broker_error": broker_error,
                "eurusd": eur_tick,
                "ticks": tick_map,
                "equity_usd": equity_usd,
                "open_positions": open_positions_payload,
                "pending_proposals_count": len(rt.bot_orchestrator.list_proposals(only_pending=True)),
            }

    await hub.connect(workspace_id, websocket)
    try:
        await websocket.send_json(_build_frame("connected"))

        while True:
            try:
                raw = await asyncio.wait_for(websocket.receive_text(), timeout=3.0)
                cleaned = raw.strip()
                if cleaned.lower() == "ping":
                    await websocket.send_json({"type": "pong", "timestamp": utc_now().isoformat()})
                elif cleaned.startswith("{"):
                    try:
                        cmd = json.loads(cleaned)
                        sub_list = cmd.get("subscribe")
                        if isinstance(sub_list, list) and sub_list:
                            watched = [
                                str(s).strip().upper().replace("/", "") for s in sub_list if str(s).strip()
                            ][:24]
                            await websocket.send_json(_build_frame("telemetry_tick"))
                    except Exception as exc:
                        logger.debug("Ignoring malformed WS client command: %s", exc)
            except TimeoutError:
                await websocket.send_json(_build_frame("telemetry_tick"))
    except WebSocketDisconnect:
        hub.disconnect(workspace_id, websocket)
    except Exception as exc:
        logger.debug("WebSocket disconnected for workspace %s: %s", workspace_id, exc)
        hub.disconnect(workspace_id, websocket)

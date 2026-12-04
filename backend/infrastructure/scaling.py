"""Production Readiness #5: Distributed Scaling Coordinator (Redis Pub/Sub & Single-Leader Lock).

Operates seamlessly in single-node development without Redis, and upgrades cleanly to
multi-replica distributed leader election + WebSocket Pub/Sub fan-out when
`CYRVANTA_ENABLE_REDIS_SCALING=true` and `CYRVANTA_REDIS_URL` is configured.
"""

from __future__ import annotations

import json
import os
import socket
from typing import Any

from shared.utilities.logging import get_logger

logger = get_logger(__name__)


class DistributedScalingCoordinator:
    """Provides optional Redis leader locking and cross-replica Pub/Sub broadcasting."""

    def __init__(self, *, redis_url: str, enabled: bool = False) -> None:
        self._redis_url = redis_url
        self._enabled = enabled
        self._node_id = f"{socket.gethostname()}:{os.getpid()}"
        self._client: Any = None
        self._redis_connected = False
        if enabled and redis_url:
            self._try_connect()

    def _try_connect(self) -> None:
        try:
            import redis  # type: ignore[import-not-found]

            client = redis.Redis.from_url(
                self._redis_url,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
                decode_responses=True,
            )
            client.ping()
            self._client = client
            self._redis_connected = True
            logger.info("Distributed Redis scaling active on node %s", self._node_id)
        except Exception as exc:
            self._client = None
            self._redis_connected = False
            logger.warning("Redis scaling fallback to single-node mode (%s)", exc)

    def acquire_worker_leader_lock(self, ttl_seconds: int = 30) -> bool:
        """Ensure only one worker container executes background trading ticks in multi-replica deployments."""
        if not self._enabled or not self._redis_connected or self._client is None:
            return True
        key = "cyrvanta:worker:leader_lock"
        try:
            acquired = bool(self._client.set(key, self._node_id, nx=True, ex=ttl_seconds))
            if acquired:
                return True
            current = self._client.get(key)
            if current == self._node_id:
                self._client.expire(key, ttl_seconds)
                return True
            return False
        except Exception:
            return True

    def publish_workspace_event(self, workspace_id: str, payload: dict[str, Any]) -> bool:
        """Publish workspace event to Redis Pub/Sub channel for multi-replica WebSocket fan-out."""
        if not self._enabled or not self._redis_connected or self._client is None:
            return False
        try:
            self._client.publish(f"cyrvanta:ws:{workspace_id}", json.dumps(payload, default=str))
            return True
        except Exception:
            return False

    def status(self) -> dict[str, Any]:
        return {
            "node_id": self._node_id,
            "redis_scaling_enabled": self._enabled,
            "redis_connected": self._redis_connected,
            "mode": "distributed_redis" if self._redis_connected else "single_node_local",
        }

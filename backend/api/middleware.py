"""HTTP security headers, Observatory latency telemetry, and sliding-window API rate limiting."""

from __future__ import annotations

import ipaddress
import logging
import time
from collections import deque
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

_TRUSTED_PROXY_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _is_trusted_proxy_peer(host: str | None) -> bool:
    if not host:
        return False
    if host == "testclient":
        return True
    try:
        ip = ipaddress.ip_address(host)
        return any(ip in net for net in _TRUSTED_PROXY_NETS)
    except ValueError:
        return False


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attaches strict defensive HTTP headers and records verified API latency in Observatory."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        raw_cid = request.headers.get("X-Correlation-ID", "")
        safe_cid = "".join(ch for ch in raw_cid if ch.isalnum() or ch in ("-", "_"))[:64]
        correlation_id = safe_cid or str(uuid4())
        t0 = time.perf_counter()
        response = await call_next(request)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        obs = getattr(request.app.state, "observatory", None)
        if obs is not None:
            obs.record_api_request(latency_ms, response.status_code)

        peer_host = request.client.host if request.client else None
        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        response.headers["Cache-Control"] = "no-store"
        if (
            _is_trusted_proxy_peer(peer_host)
            and request.headers.get("x-forwarded-proto", "").lower() == "https"
        ):
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response


class SlidingWindowRateLimiterMiddleware(BaseHTTPMiddleware):
    """Per-client sliding-window rate limiter with bounded stale-key eviction."""

    def __init__(self, app, *, max_requests: int = 120, window_seconds: int = 60) -> None:
        super().__init__(app)
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._last_gc: float = time.monotonic()

    def _evict_stale(self, now: float) -> None:
        """Periodically purge inactive client buckets to prevent unbounded memory growth."""
        if now - self._last_gc < max(30.0, float(self._window_seconds)):
            return
        cutoff = now - self._window_seconds
        stale_keys = [k for k, q in self._hits.items() if not q or q[-1] < cutoff]
        for k in stale_keys:
            self._hits.pop(k, None)
        self._last_gc = now

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Never rate-limit CORS preflights, liveness/readiness probes, or emergency stop calls
        if (
            request.method == "OPTIONS"
            or request.url.path in ("/health", "/health/live", "/health/ready")
            or request.url.path.endswith("/risk/emergency-stop")
        ):
            return await call_next(request)

        peer_host = request.client.host if request.client else None
        forwarded_for = ""
        if _is_trusted_proxy_peer(peer_host):
            # Take rightmost non-trusted-proxy IP in X-Forwarded-For to prevent client header spoofing
            hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
            for hop in reversed(hops):
                if not _is_trusted_proxy_peer(hop):
                    forwarded_for = hop
                    break
            if not forwarded_for and hops:
                forwarded_for = hops[-1]
        is_sensitive_auth = request.url.path in (
            "/api/v1/auth/login",
            "/api/v1/auth/register",
            "/api/v1/auth/password-reset/request",
            "/api/v1/auth/password-reset/confirm",
        )
        effective_limit = (
            min(self._max_requests, max(30, self._max_requests // 5))
            if is_sensitive_auth
            else self._max_requests
        )
        bucket_scope = "auth" if is_sensitive_auth else "api"
        client_key = f"{bucket_scope}:{forwarded_for or (peer_host or 'unknown')}"
        now = time.monotonic()
        scaling = getattr(request.app.state, "scaling", None)
        redis_client = getattr(scaling, "_client", None)
        if scaling is not None and getattr(scaling, "_redis_connected", False) and redis_client is not None:
            try:
                key = f"cyrvanta:ratelimit:{client_key}"
                now_ms = int(time.time() * 1000)
                win_ms = self._window_seconds * 1000
                cutoff_ms = now_ms - win_ms
                pipe = redis_client.pipeline()
                pipe.zremrangebyscore(key, 0, cutoff_ms)
                pipe.zcard(key)
                _, current_count = pipe.execute()
                if int(current_count or 0) >= self._max_requests:
                    return JSONResponse(
                        status_code=429,
                        headers={"Retry-After": str(max(1, self._window_seconds // 2))},
                        content={
                            "error": {
                                "code": "RATE_LIMIT_EXCEEDED",
                                "message": "Too many requests. Please slow down and retry shortly.",
                            }
                        },
                    )
                redis_client.zadd(key, {f"{now_ms}:{uuid4().hex[:6]}": now_ms})
                redis_client.expire(key, self._window_seconds + 5)
                return await call_next(request)
            except Exception as exc:
                # Fail gracefully back to bounded local sliding window if Redis glitches
                logging.getLogger(__name__).debug("Redis rate-limiter fallback: %s", exc)

        self._evict_stale(now)
        if len(self._hits) > 10_000:
            # Emergency bound against distributed IP-flood memory exhaustion
            for k in list(self._hits.keys())[:2000]:
                self._hits.pop(k, None)
        bucket = self._hits.setdefault(client_key, deque())
        cutoff = now - self._window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= effective_limit:
            retry_after = max(1, int(self._window_seconds - (now - bucket[0])) + 1)
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Too many requests. Please slow down and retry shortly.",
                    }
                },
            )
        bucket.append(now)
        return await call_next(request)

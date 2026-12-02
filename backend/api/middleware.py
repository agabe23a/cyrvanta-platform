"""HTTP security headers, Observatory latency telemetry, and sliding-window API rate limiting."""

from __future__ import annotations

import time
from collections import deque
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attaches strict defensive HTTP headers and records verified API latency in Observatory."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        correlation_id = request.headers.get("X-Correlation-ID", str(uuid4()))
        t0 = time.perf_counter()
        response = await call_next(request)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        obs = getattr(request.app.state, "observatory", None)
        if obs is not None:
            obs.record_api_request(latency_ms, response.status_code)

        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response


class SlidingWindowRateLimiterMiddleware(BaseHTTPMiddleware):
    """Per-client sliding-window rate limiter protecting auth and trading routes."""

    def __init__(self, app, *, max_requests: int = 120, window_seconds: int = 60) -> None:
        super().__init__(app)
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Never rate-limit liveness probes or emergency stop calls
        if request.url.path in ("/health", "/health/ready") or request.url.path.endswith(
            "/risk/emergency-stop"
        ):
            return await call_next(request)

        client_key = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = self._hits.setdefault(client_key, deque())
        cutoff = now - self._window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= self._max_requests:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Too many requests. Please slow down and retry shortly.",
                    }
                },
            )
        bucket.append(now)
        return await call_next(request)

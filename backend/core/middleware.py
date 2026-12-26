import time
import uuid
from collections import defaultdict, deque
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from core.config import Settings
from core.errors import error_response
from core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assigns a request ID, logs duration safely, and sets security headers."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            response.headers["X-Request-ID"] = req_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "no-referrer"
            logger.info(
                "HTTP request completed",
                extra={
                    "structured": {
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": response.status_code,
                        "duration_ms": duration_ms,
                    }
                },
            )
            return response
        finally:
            request_id_ctx.reset(token)


class SlidingWindowRateLimiter:
    """Simple per-key in-memory sliding-window rate limiter for single-worker deployments."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Protects expensive AI endpoints and general API traffic from bursts."""

    _EXPENSIVE_SUFFIXES = (
        "/transcribe",
        "/extract-memories",
        "/messages",
        "/companion",
        "/voices/create",
        "/test",
        "/narration",
    )

    def __init__(self, app, settings: Settings) -> None:
        super().__init__(app)
        self._general = SlidingWindowRateLimiter(settings.rate_limit_requests_per_minute)
        self._expensive = SlidingWindowRateLimiter(settings.expensive_rate_limit_per_minute)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path
        if path in ("/health", "/ready", "/docs", "/redoc", "/openapi.json"):
            return await call_next(request)

        client_host = request.client.host if request.client else "unknown"
        auth_prefix = (request.headers.get("Authorization") or "")[-16:]
        key = f"{client_host}:{auth_prefix}"

        is_expensive = request.method == "POST" and any(
            path.endswith(suffix) for suffix in self._EXPENSIVE_SUFFIXES
        )
        limiter = self._expensive if is_expensive else self._general
        if not limiter.allow(f"{'exp' if is_expensive else 'gen'}:{key}"):
            return error_response(
                code="RATE_LIMIT_EXCEEDED",
                message="Too many requests. Please slow down and try again.",
                status_code=429,
            )
        return await call_next(request)

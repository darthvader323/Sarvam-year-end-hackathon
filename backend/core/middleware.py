import threading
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
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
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
        # Reading a document is charged by the page.
        "/documents",
        "/read",
    )

    def __init__(self, app, settings: Settings) -> None:
        super().__init__(app)
        self._settings = settings
        self._general = SlidingWindowRateLimiter(settings.rate_limit_requests_per_minute)
        self._expensive = SlidingWindowRateLimiter(settings.expensive_rate_limit_per_minute)

    @staticmethod
    def _resolve_client_ip(request: Request, trusted_proxy_hops: int) -> str:
        fallback = request.client.host if request.client else "unknown"
        if trusted_proxy_hops <= 0:
            return fallback
        xff = request.headers.get("X-Forwarded-For")
        if not xff:
            return fallback
        hops = [part.strip() for part in xff.split(",") if part.strip()]
        if not hops:
            return fallback
        # Each trusted proxy appends the peer IP it received the request from.
        # Example (TRUSTED_PROXY_HOPS=2: API Gateway HTTP v2 -> ALB -> ECS):
        #   X-Forwarded-For: [spoofed_client,] real_client_ip, apigw_egress_ip
        # Selecting len(hops) - trusted_proxy_hops returns real_client_ip and
        # ignores any attacker-supplied left-most entries.
        # If fewer hops than trusted_proxy_hops are present, fall back to the
        # direct peer IP rather than trusting a potentially spoofed left-most value.
        if len(hops) < trusted_proxy_hops:
            return fallback
        return hops[len(hops) - trusted_proxy_hops]

    @staticmethod
    def _verified_user_key(request: Request) -> str | None:
        auth = request.headers.get("Authorization") or ""
        if not auth.lower().startswith("bearer "):
            return None
        token = auth[7:].strip()
        if not token:
            return None
        verifier = getattr(request.app.state, "jwt_verifier", None)
        if verifier is None:
            return None
        try:
            user = verifier.verify(token)
            return f"user:{user.user_id}"
        except Exception:
            return None

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path
        if path in ("/health", "/ready", "/docs", "/redoc", "/openapi.json"):
            return await call_next(request)

        # Authenticated requests key on verified JWT subject; invalid/missing tokens
        # fall back to the resolved client IP so rotating junk tokens cannot bypass limits.
        key = self._verified_user_key(request)
        if key is None:
            key = f"ip:{self._resolve_client_ip(request, self._settings.trusted_proxy_hops)}"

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

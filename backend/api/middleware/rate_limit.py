"""Rate limiting middleware for API endpoints.

Story 16.3: Security Hardening - API rate limiting (100 req/min)
"""

import logging

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.core.security import get_rate_limiter

logger = logging.getLogger(__name__)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware to enforce API rate limits."""

    async def dispatch(self, request: Request, call_next):
        # Skip rate limiting for WebSocket and health check
        if request.url.path in ("/health", "/ws") or request.url.path.startswith("/ws"):
            return await call_next(request)

        # Use client IP — only trust X-Forwarded-For from localhost (nginx proxy)
        client_ip = request.client.host if request.client else "unknown"
        if client_ip in ("127.0.0.1", "::1"):
            forwarded = request.headers.get("X-Forwarded-For")
            if forwarded:
                client_ip = forwarded.split(",")[0].strip()

        limiter = get_rate_limiter()
        if not limiter.is_allowed(client_ip):
            logger.warning("Rate limit exceeded for %s on %s", client_ip, request.url.path)
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Try again later."},
                headers={"Retry-After": "60"},
            )

        response = await call_next(request)
        remaining = limiter.get_remaining(client_ip)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Limit"] = str(limiter.max_requests)
        return response

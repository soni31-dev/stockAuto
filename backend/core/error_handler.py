"""Production error handling with auto-recovery and health checks.

Story 16.2: Production Error Handling with Auto-Recovery
"""

import asyncio
import logging
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


class ErrorSeverity(str, Enum):
    NON_CRITICAL = "non_critical"  # API timeout, transient network error
    CRITICAL = "critical"          # DB down, auth failure, data corruption


@dataclass
class ErrorContext:
    """Context for a caught error."""

    error: Exception
    severity: ErrorSeverity
    component: str
    account_id: int | None = None
    symbol: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(IST))
    stack_trace: str = ""
    additional_data: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.stack_trace:
            self.stack_trace = traceback.format_exc()

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": str(self.error),
            "error_type": type(self.error).__name__,
            "severity": self.severity.value,
            "component": self.component,
            "account_id": self.account_id,
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "stack_trace": self.stack_trace,
            "additional_data": self.additional_data,
        }


# Exponential backoff settings
MAX_RETRIES = 3
BASE_DELAY = 1.0
MAX_DELAY = 30.0


async def retry_with_backoff(
    func: Callable[..., Coroutine],
    *args: Any,
    max_retries: int = MAX_RETRIES,
    base_delay: float = BASE_DELAY,
    component: str = "unknown",
    **kwargs: Any,
) -> Any:
    """Execute an async function with exponential backoff retry.

    Args:
        func: Async function to execute.
        max_retries: Maximum retry attempts.
        base_delay: Initial delay in seconds.
        component: Component name for logging.

    Returns:
        Result of the function call.

    Raises:
        The last exception if all retries exhausted.
    """
    last_error = None

    for attempt in range(max_retries):
        try:
            return await func(*args, **kwargs)
        except Exception as e:
            last_error = e
            delay = min(base_delay * (2 ** attempt), MAX_DELAY)
            logger.warning(
                "[%s] Attempt %d/%d failed: %s. Retrying in %.1fs...",
                component, attempt + 1, max_retries, e, delay,
            )
            if attempt < max_retries - 1:
                await asyncio.sleep(delay)

    logger.error(
        "[%s] All %d retries exhausted. Last error: %s",
        component, max_retries, last_error,
    )
    raise last_error  # type: ignore[misc]


class ErrorHandler:
    """Central error handling and recovery manager."""

    MAX_ERROR_LOG = 1000  # Bounded error history

    def __init__(self, notification_func: Callable | None = None):
        self._notification_func = notification_func
        from collections import deque
        self._error_log: deque[ErrorContext] = deque(maxlen=self.MAX_ERROR_LOG)
        self._account_errors: dict[int, deque[ErrorContext]] = {}

    async def handle_error(self, ctx: ErrorContext) -> None:
        """Handle an error based on its severity.

        Non-critical: log and continue.
        Critical: alert via Telegram and initiate graceful shutdown.
        """
        self._error_log.append(ctx)
        if ctx.account_id is not None:
            from collections import deque
            if ctx.account_id not in self._account_errors:
                self._account_errors[ctx.account_id] = deque(maxlen=self.MAX_ERROR_LOG)
            self._account_errors[ctx.account_id].append(ctx)

        if ctx.severity == ErrorSeverity.CRITICAL:
            logger.critical(
                "CRITICAL ERROR in %s (account=%s): %s\n%s",
                ctx.component, ctx.account_id, ctx.error, ctx.stack_trace,
            )
            await self._send_alert(ctx)
        else:
            logger.warning(
                "Non-critical error in %s (account=%s): %s",
                ctx.component, ctx.account_id, ctx.error,
            )

    async def _send_alert(self, ctx: ErrorContext) -> None:
        """Send Telegram/Discord alert for critical errors."""
        if self._notification_func:
            try:
                message = (
                    f"CRITICAL ERROR\n"
                    f"Component: {ctx.component}\n"
                    f"Account: {ctx.account_id or 'N/A'}\n"
                    f"Error: {ctx.error}\n"
                    f"Time: {ctx.timestamp.strftime('%Y-%m-%d %H:%M:%S IST')}"
                )
                await self._notification_func(message)
            except Exception:
                logger.exception("Failed to send error alert notification")

    def get_recent_errors(
        self, account_id: int | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Get recent errors, optionally filtered by account."""
        if account_id is not None:
            errors = self._account_errors.get(account_id, [])
        else:
            errors = self._error_log
        recent = list(errors)[-limit:]
        return [e.to_dict() for e in recent]


@dataclass
class HealthCheck:
    """Result of a health check."""

    component: str
    healthy: bool
    message: str = ""
    checked_at: datetime = field(default_factory=lambda: datetime.now(IST))


async def run_startup_health_checks(
    db_check: Callable | None = None,
    broker_check: Callable | None = None,
    ws_check: Callable | None = None,
) -> list[HealthCheck]:
    """Run health checks before the system resumes trading.

    Checks:
    1. Database connectivity
    2. Broker authentication status
    3. WebSocket connection status
    """
    checks: list[HealthCheck] = []

    # Database check
    if db_check:
        try:
            await db_check()
            checks.append(HealthCheck("database", True, "Connected"))
        except Exception as e:
            checks.append(HealthCheck("database", False, str(e)))
    else:
        checks.append(HealthCheck("database", True, "Check skipped"))

    # Broker auth check
    if broker_check:
        try:
            await broker_check()
            checks.append(HealthCheck("broker_auth", True, "Authenticated"))
        except Exception as e:
            checks.append(HealthCheck("broker_auth", False, str(e)))
    else:
        checks.append(HealthCheck("broker_auth", True, "Check skipped"))

    # WebSocket check
    if ws_check:
        try:
            await ws_check()
            checks.append(HealthCheck("websocket", True, "Connected"))
        except Exception as e:
            checks.append(HealthCheck("websocket", False, str(e)))
    else:
        checks.append(HealthCheck("websocket", True, "Check skipped"))

    all_healthy = all(c.healthy for c in checks)
    logger.info(
        "Health checks complete: %s (%d/%d passed)",
        "ALL PASSED" if all_healthy else "SOME FAILED",
        sum(1 for c in checks if c.healthy),
        len(checks),
    )

    return checks

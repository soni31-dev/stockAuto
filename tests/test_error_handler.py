"""Tests for production error handling and auto-recovery.

Story 16.2: Production Error Handling with Auto-Recovery
"""

from unittest.mock import AsyncMock

import pytest

from backend.core.error_handler import (
    ErrorContext,
    ErrorHandler,
    ErrorSeverity,
    HealthCheck,
    retry_with_backoff,
    run_startup_health_checks,
)


class TestRetryWithBackoff:
    @pytest.mark.asyncio
    async def test_succeeds_first_try(self):
        func = AsyncMock(return_value="ok")
        result = await retry_with_backoff(func, base_delay=0.01)
        assert result == "ok"
        func.assert_called_once()

    @pytest.mark.asyncio
    async def test_succeeds_after_retry(self):
        func = AsyncMock(side_effect=[ConnectionError("fail"), "ok"])
        result = await retry_with_backoff(func, base_delay=0.01)
        assert result == "ok"
        assert func.call_count == 2

    @pytest.mark.asyncio
    async def test_all_retries_exhausted(self):
        func = AsyncMock(side_effect=ConnectionError("always fails"))
        with pytest.raises(ConnectionError):
            await retry_with_backoff(func, max_retries=3, base_delay=0.01)
        assert func.call_count == 3


class TestErrorHandler:
    @pytest.mark.asyncio
    async def test_non_critical_logged(self):
        handler = ErrorHandler()
        ctx = ErrorContext(
            error=TimeoutError("API timeout"),
            severity=ErrorSeverity.NON_CRITICAL,
            component="fyers_api",
            account_id=1,
        )
        await handler.handle_error(ctx)
        errors = handler.get_recent_errors()
        assert len(errors) == 1
        assert errors[0]["severity"] == "non_critical"

    @pytest.mark.asyncio
    async def test_critical_sends_alert(self):
        notifier = AsyncMock()
        handler = ErrorHandler(notification_func=notifier)
        ctx = ErrorContext(
            error=RuntimeError("Database down"),
            severity=ErrorSeverity.CRITICAL,
            component="database",
        )
        await handler.handle_error(ctx)
        notifier.assert_called_once()

    @pytest.mark.asyncio
    async def test_per_account_errors(self):
        handler = ErrorHandler()
        ctx1 = ErrorContext(
            error=Exception("e1"),
            severity=ErrorSeverity.NON_CRITICAL,
            component="test",
            account_id=1,
        )
        ctx2 = ErrorContext(
            error=Exception("e2"),
            severity=ErrorSeverity.NON_CRITICAL,
            component="test",
            account_id=2,
        )
        await handler.handle_error(ctx1)
        await handler.handle_error(ctx2)

        assert len(handler.get_recent_errors(account_id=1)) == 1
        assert len(handler.get_recent_errors(account_id=2)) == 1
        assert len(handler.get_recent_errors()) == 2


class TestHealthChecks:
    @pytest.mark.asyncio
    async def test_all_pass(self):
        checks = await run_startup_health_checks(
            db_check=AsyncMock(),
            broker_check=AsyncMock(),
            ws_check=AsyncMock(),
        )
        assert all(c.healthy for c in checks)
        assert len(checks) == 3

    @pytest.mark.asyncio
    async def test_db_failure(self):
        checks = await run_startup_health_checks(
            db_check=AsyncMock(side_effect=ConnectionError("DB down")),
        )
        db_check = next(c for c in checks if c.component == "database")
        assert not db_check.healthy
        assert "DB down" in db_check.message

    @pytest.mark.asyncio
    async def test_no_checks_provided(self):
        checks = await run_startup_health_checks()
        assert all(c.healthy for c in checks)


class TestErrorContext:
    def test_to_dict(self):
        ctx = ErrorContext(
            error=ValueError("bad input"),
            severity=ErrorSeverity.NON_CRITICAL,
            component="validator",
            symbol="NSE:TEST-EQ",
        )
        d = ctx.to_dict()
        assert d["error_type"] == "ValueError"
        assert d["component"] == "validator"
        assert d["symbol"] == "NSE:TEST-EQ"

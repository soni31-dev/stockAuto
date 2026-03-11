"""Tests for Story 4.7: Time-Based Exit and Auto Square-Off.

Covers:
- TimeBasedExitResult frozen dataclass
- RiskConfig market session fields
- evaluate_time_based_exit() method on RiskManager
- Per-account market session config overrides
- FYERS exit_positions() method
- FYERS cancel_order() method
- Position model exit fields
- Time-based exit audit logging
"""

import pytest
from datetime import datetime
from dataclasses import FrozenInstanceError
from unittest.mock import patch, AsyncMock, MagicMock

from backend.core.risk_manager import (
    RiskConfig,
    RiskManager,
    TimeBasedExitResult,
    DEFAULT_NEW_TRADE_CUTOFF_TIME,
    DEFAULT_AUTO_SQUAREOFF_TIME,
    DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES,
    audit_time_based_exit_event,
)
from backend.services.broker_api import OrderResponse


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_datetime(hour: int, minute: int) -> datetime:
    """Create a datetime with specific time (date doesn't matter for eval)."""
    return datetime(2026, 3, 11, hour, minute, 0)


# ---------------------------------------------------------------------------
# Task 7.1: TestTimeBasedExitResult — frozen dataclass
# ---------------------------------------------------------------------------

class TestTimeBasedExitResult:
    def test_default_values(self):
        """All fields have sensible defaults."""
        result = TimeBasedExitResult()
        assert result.current_time_ist == ""
        assert result.cutoff_time == ""
        assert result.squareoff_time == ""
        assert result.warning_minutes == DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES
        assert result.should_block_new_trades is False
        assert result.should_warn is False
        assert result.should_squareoff is False
        assert result.block_reason == ""
        assert result.minutes_to_squareoff == 0

    def test_frozen(self):
        """Dataclass is immutable."""
        result = TimeBasedExitResult()
        with pytest.raises((AttributeError, FrozenInstanceError)):
            result.should_squareoff = True  # type: ignore[misc]

    def test_custom_values(self):
        """Can create with custom field values."""
        result = TimeBasedExitResult(
            current_time_ist="14:50",
            cutoff_time="15:00",
            squareoff_time="15:20",
            warning_minutes=10,
            should_block_new_trades=True,
            should_warn=False,
            should_squareoff=False,
            block_reason="NEW_TRADE_CUTOFF",
            minutes_to_squareoff=30,
        )
        assert result.current_time_ist == "14:50"
        assert result.cutoff_time == "15:00"
        assert result.squareoff_time == "15:20"
        assert result.warning_minutes == 10
        assert result.should_block_new_trades is True
        assert result.should_warn is False
        assert result.should_squareoff is False
        assert result.block_reason == "NEW_TRADE_CUTOFF"
        assert result.minutes_to_squareoff == 30


# ---------------------------------------------------------------------------
# Task 7.2: TestRiskConfigMarketSession
# ---------------------------------------------------------------------------

class TestRiskConfigMarketSession:
    def test_default_fields(self):
        """Market session fields have correct defaults."""
        config = RiskConfig()
        assert config.new_trade_cutoff_time == "15:00"
        assert config.auto_squareoff_time == "15:20"
        assert config.auto_squareoff_warning_minutes == 10

    def test_custom_values(self):
        """Market session fields can be overridden."""
        config = RiskConfig(
            new_trade_cutoff_time="14:30",
            auto_squareoff_time="15:10",
            auto_squareoff_warning_minutes=5,
        )
        assert config.new_trade_cutoff_time == "14:30"
        assert config.auto_squareoff_time == "15:10"
        assert config.auto_squareoff_warning_minutes == 5

    def test_from_dict_string_time_fields(self):
        """from_dict() stores time strings as-is (no float conversion)."""
        params = {
            "new_trade_cutoff_time": "14:45",
            "auto_squareoff_time": "15:15",
        }
        config = RiskConfig.from_dict(params)
        assert config.new_trade_cutoff_time == "14:45"
        assert config.auto_squareoff_time == "15:15"

    def test_from_dict_warning_minutes_int(self):
        """from_dict() converts warning_minutes to int."""
        params = {
            "auto_squareoff_warning_minutes": "15",
        }
        config = RiskConfig.from_dict(params)
        assert config.auto_squareoff_warning_minutes == 15
        assert isinstance(config.auto_squareoff_warning_minutes, int)

    def test_from_dict_invalid_time_string_uses_default(self):
        """from_dict() falls back to default for invalid values."""
        params = {
            "auto_squareoff_warning_minutes": "not_a_number",
        }
        config = RiskConfig.from_dict(params)
        assert config.auto_squareoff_warning_minutes == DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES

    def test_constants_match_defaults(self):
        """Module-level defaults match RiskConfig field defaults."""
        assert DEFAULT_NEW_TRADE_CUTOFF_TIME == "15:00"
        assert DEFAULT_AUTO_SQUAREOFF_TIME == "15:20"
        assert DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES == 10


# ---------------------------------------------------------------------------
# Task 7.3: TestEvaluateTimeBasedExit
# ---------------------------------------------------------------------------

class TestEvaluateTimeBasedExit:
    def setup_method(self):
        self.rm = RiskManager()

    def test_before_cutoff_all_false(self):
        """Before cutoff time, all flags are False."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(14, 30))
        assert result.should_block_new_trades is False
        assert result.should_warn is False
        assert result.should_squareoff is False
        assert result.block_reason == ""

    def test_at_cutoff_block_only(self):
        """At exactly cutoff time, block new trades but no warn/squareoff."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 0))
        assert result.should_block_new_trades is True
        assert result.should_warn is False
        assert result.should_squareoff is False
        assert result.block_reason == "NEW_TRADE_CUTOFF"

    def test_after_cutoff_before_warning(self):
        """After cutoff but before warning time: block only."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 5))
        assert result.should_block_new_trades is True
        assert result.should_warn is False
        assert result.should_squareoff is False

    def test_at_warning_time(self):
        """At warning time (squareoff - warning_minutes): block + warn."""
        # Default: squareoff=15:20, warning=10min → warn at 15:10
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 10))
        assert result.should_block_new_trades is True
        assert result.should_warn is True
        assert result.should_squareoff is False

    def test_at_squareoff_time(self):
        """At squareoff time: block + warn + squareoff."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 20))
        assert result.should_block_new_trades is True
        assert result.should_warn is True
        assert result.should_squareoff is True

    def test_after_squareoff_time(self):
        """After squareoff time: all flags True."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 30))
        assert result.should_block_new_trades is True
        assert result.should_warn is True
        assert result.should_squareoff is True

    def test_minutes_to_squareoff_before(self):
        """minutes_to_squareoff is positive before squareoff time."""
        # 15:00 → 20 minutes before default 15:20
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 0))
        assert result.minutes_to_squareoff == 20

    def test_minutes_to_squareoff_at_squareoff(self):
        """minutes_to_squareoff is 0 at squareoff time."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 20))
        assert result.minutes_to_squareoff == 0

    def test_minutes_to_squareoff_after(self):
        """minutes_to_squareoff is 0 after squareoff time."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(15, 30))
        assert result.minutes_to_squareoff == 0

    def test_minutes_to_squareoff_well_before(self):
        """minutes_to_squareoff is large well before squareoff."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(10, 0))
        assert result.minutes_to_squareoff == 320  # 5h20m = 320 min

    def test_invalid_cutoff_time_failsafe(self):
        """Invalid cutoff time string → fail-safe: block trades."""
        config = RiskConfig(new_trade_cutoff_time="INVALID")
        result = self.rm.evaluate_time_based_exit(
            _make_datetime(14, 0), config=config
        )
        assert result.should_block_new_trades is True
        assert result.block_reason == "CONFIG_ERROR"

    def test_invalid_squareoff_time_failsafe(self):
        """Invalid squareoff time string → fail-safe: block trades."""
        config = RiskConfig(auto_squareoff_time="BAD")
        result = self.rm.evaluate_time_based_exit(
            _make_datetime(14, 0), config=config
        )
        assert result.should_block_new_trades is True
        assert result.block_reason == "CONFIG_ERROR"

    def test_result_contains_config_times(self):
        """Result includes cutoff_time and squareoff_time from config."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(14, 0))
        assert result.cutoff_time == "15:00"
        assert result.squareoff_time == "15:20"
        assert result.warning_minutes == 10

    def test_result_contains_current_time(self):
        """Result includes current_time_ist as formatted string."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(14, 30))
        assert result.current_time_ist == "14:30"

    def test_morning_time_all_clear(self):
        """Early morning time: everything clear."""
        result = self.rm.evaluate_time_based_exit(_make_datetime(9, 15))
        assert result.should_block_new_trades is False
        assert result.should_warn is False
        assert result.should_squareoff is False
        assert result.minutes_to_squareoff == 365  # 9:15 → 15:20 = 365 min


# ---------------------------------------------------------------------------
# Task 7.4: TestEvaluateTimeBasedExitPerAccount
# ---------------------------------------------------------------------------

class TestEvaluateTimeBasedExitPerAccount:
    def setup_method(self):
        self.rm = RiskManager()

    def test_config_override_different_times(self):
        """Per-account config with earlier cutoff/squareoff."""
        config = RiskConfig(
            new_trade_cutoff_time="14:30",
            auto_squareoff_time="14:50",
            auto_squareoff_warning_minutes=5,
        )
        # 14:30 is at cutoff for this config
        result = self.rm.evaluate_time_based_exit(
            _make_datetime(14, 30), config=config
        )
        assert result.should_block_new_trades is True
        assert result.should_warn is False  # warning at 14:45
        assert result.should_squareoff is False

        # 14:45 is at warning
        result = self.rm.evaluate_time_based_exit(
            _make_datetime(14, 45), config=config
        )
        assert result.should_warn is True
        assert result.should_squareoff is False

        # 14:50 is at squareoff
        result = self.rm.evaluate_time_based_exit(
            _make_datetime(14, 50), config=config
        )
        assert result.should_squareoff is True

    def test_none_config_uses_default(self):
        """None config falls back to self.config (default times)."""
        result = self.rm.evaluate_time_based_exit(
            _make_datetime(15, 0), config=None
        )
        assert result.should_block_new_trades is True
        assert result.cutoff_time == "15:00"


# ---------------------------------------------------------------------------
# Task 7.5: TestFyersExitPositions
# ---------------------------------------------------------------------------

class TestFyersExitPositions:
    @pytest.fixture
    def fyers(self):
        from backend.services.fyers_client import FyersAuthManager
        mgr = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        mgr._fyers_model = MagicMock()
        return mgr

    @pytest.mark.asyncio
    async def test_exit_positions_success(self, fyers):
        """Successful exit_positions returns OrderResponse with success=True."""
        fyers._fyers_model.exit_positions.return_value = {
            "s": "ok",
            "message": "All positions closed",
        }
        result = await fyers.exit_positions()
        assert result.success is True
        assert result.status == "ok"
        fyers._fyers_model.exit_positions.assert_called_once()

    @pytest.mark.asyncio
    async def test_exit_positions_failure(self, fyers):
        """Failed exit_positions returns OrderResponse with success=False, no retry."""
        fyers._fyers_model.exit_positions.return_value = {
            "s": "error",
            "message": "No open positions",
        }
        result = await fyers.exit_positions()
        assert result.success is False
        assert result.status == "error"
        assert "No open positions" in result.message
        # API error must NOT retry (only exceptions trigger retry)
        assert fyers._fyers_model.exit_positions.call_count == 1

    @pytest.mark.asyncio
    async def test_exit_positions_not_authenticated(self):
        """Raises AuthenticationError when _fyers_model is None."""
        from backend.services.fyers_client import FyersAuthManager
        from backend.services.broker_api import AuthenticationError
        mgr = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        # _fyers_model is None by default
        with pytest.raises(AuthenticationError):
            await mgr.exit_positions()

    @pytest.mark.asyncio
    async def test_exit_positions_retry_on_exception(self, fyers):
        """Retries up to 5 times on exception, returns failure."""
        fyers._fyers_model.exit_positions.side_effect = Exception("Network error")
        result = await fyers.exit_positions()
        assert result.success is False
        assert "Network error" in result.message
        assert fyers._fyers_model.exit_positions.call_count == 5

    @pytest.mark.asyncio
    async def test_exit_positions_retry_succeeds_on_third(self, fyers):
        """Retry succeeds on third attempt."""
        fyers._fyers_model.exit_positions.side_effect = [
            Exception("Timeout"),
            Exception("Timeout"),
            {"s": "ok", "message": "Closed"},
        ]
        result = await fyers.exit_positions()
        assert result.success is True
        assert fyers._fyers_model.exit_positions.call_count == 3


# ---------------------------------------------------------------------------
# Task 7.6: TestFyersCancelOrder
# ---------------------------------------------------------------------------

class TestFyersCancelOrder:
    @pytest.fixture
    def fyers(self):
        from backend.services.fyers_client import FyersAuthManager
        mgr = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        mgr._fyers_model = MagicMock()
        return mgr

    @pytest.mark.asyncio
    async def test_cancel_order_success(self, fyers):
        """Successful cancel_order returns OrderResponse with success=True."""
        fyers._fyers_model.cancel_order.return_value = {
            "s": "ok",
            "message": "Order cancelled",
        }
        result = await fyers.cancel_order("ORDER123")
        assert result.success is True
        assert result.status == "ok"
        assert result.order_id == "ORDER123"
        fyers._fyers_model.cancel_order.assert_called_once_with(
            data={"id": "ORDER123"}
        )

    @pytest.mark.asyncio
    async def test_cancel_order_failure(self, fyers):
        """Failed cancel_order returns OrderResponse with success=False."""
        fyers._fyers_model.cancel_order.return_value = {
            "s": "error",
            "message": "Order already filled",
        }
        result = await fyers.cancel_order("ORDER456")
        assert result.success is False
        assert "Order already filled" in result.message

    @pytest.mark.asyncio
    async def test_cancel_order_not_authenticated(self):
        """Raises AuthenticationError when _fyers_model is None."""
        from backend.services.fyers_client import FyersAuthManager
        from backend.services.broker_api import AuthenticationError
        mgr = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        with pytest.raises(AuthenticationError):
            await mgr.cancel_order("ORDER789")

    @pytest.mark.asyncio
    async def test_cancel_order_no_retry_on_exception(self, fyers):
        """cancel_order does NOT retry — single attempt only."""
        fyers._fyers_model.cancel_order.side_effect = Exception("Network error")
        result = await fyers.cancel_order("ORDER999")
        assert result.success is False
        assert fyers._fyers_model.cancel_order.call_count == 1


# ---------------------------------------------------------------------------
# Task 7.7: TestPositionModelExitFields
# ---------------------------------------------------------------------------

class TestPositionModelExitFields:
    def test_exit_columns_exist(self):
        """Position model has exit_price and exit_reason columns."""
        from backend.models.position import Position
        table = Position.__table__
        column_names = {col.name for col in table.columns}
        assert "exit_price" in column_names
        assert "exit_reason" in column_names

    def test_exit_columns_nullable(self):
        """exit_price and exit_reason columns are nullable."""
        from backend.models.position import Position
        table = Position.__table__
        exit_price_col = table.c.exit_price
        exit_reason_col = table.c.exit_reason
        assert exit_price_col.nullable is True
        assert exit_reason_col.nullable is True


# ---------------------------------------------------------------------------
# Task 7.8: TestAuditTimeBasedExitEvent
# ---------------------------------------------------------------------------

class TestAuditTimeBasedExitEvent:
    @pytest.mark.asyncio
    async def test_time_based_exit_logged(self):
        """TIME_BASED_EXIT is logged for successful exit."""
        exit_result = TimeBasedExitResult(should_squareoff=True)
        order_resp = OrderResponse(
            order_id="", status="ok", message="Closed", success=True,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_time_based_exit_event(
                exit_result, order_resp, symbol="ALL", account_id="acc-1"
            )
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args
            assert call_kwargs.kwargs["event_type"] == "TIME_BASED_EXIT"
            assert "acc-1" in call_kwargs.kwargs["event_description"]

    @pytest.mark.asyncio
    async def test_time_based_exit_failed_logged(self):
        """TIME_BASED_EXIT_FAILED is logged for failed exit."""
        exit_result = TimeBasedExitResult(should_squareoff=True)
        order_resp = OrderResponse(
            order_id="", status="error", message="API error", success=False,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_time_based_exit_event(
                exit_result, order_resp, symbol="ALL", account_id="acc-1"
            )
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args
            assert call_kwargs.kwargs["event_type"] == "TIME_BASED_EXIT_FAILED"

    @pytest.mark.asyncio
    async def test_new_trade_blocked_logged(self):
        """NEW_TRADE_BLOCKED_EOD is logged for blocked trade."""
        exit_result = TimeBasedExitResult(
            should_block_new_trades=True,
            block_reason="NEW_TRADE_CUTOFF",
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_time_based_exit_event(
                exit_result, order_response=None, symbol="RELIANCE",
                account_id="acc-2", is_trade_block=True,
            )
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args
            assert call_kwargs.kwargs["event_type"] == "NEW_TRADE_BLOCKED_EOD"

    @pytest.mark.asyncio
    async def test_no_event_when_no_action(self):
        """No audit event when no action taken (before cutoff)."""
        exit_result = TimeBasedExitResult(
            should_block_new_trades=False,
            should_squareoff=False,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_time_based_exit_event(
                exit_result, order_response=None, symbol="SBIN", account_id="acc-1"
            )
            mock_audit.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_crash_on_failure(self):
        """Audit failure doesn't crash the system."""
        exit_result = TimeBasedExitResult(should_squareoff=True)
        order_resp = OrderResponse(
            order_id="", status="ok", message="OK", success=True,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
            side_effect=Exception("DB down"),
        ):
            # Should not raise
            await audit_time_based_exit_event(
                exit_result, order_resp, symbol="ALL", account_id="acc-1"
            )


# ---------------------------------------------------------------------------
# Task 7.9: Regression — existing tests verified separately via pytest
# ---------------------------------------------------------------------------

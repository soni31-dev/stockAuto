"""Tests for EventAdjustmentService - event-based confidence threshold adjustments.

Story 5.2: Event-Based Confidence Threshold Increase
Story 5.3: Event-Based Position Size Reduction
Story 5.4: US Fed Decision Trading Block (First 30 Minutes)
TDD tests for EventAdjustment dataclass and EventAdjustmentService.
"""

from datetime import date, datetime, time
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.event_adjustment_service import (
    EventAdjustment,
    EventAdjustmentService,
    FedBlockResult,
    FED_BLOCK_START_TIME,
    FED_BLOCK_DURATION_MINUTES,
)


# --- Helpers ---


def _mock_event(
    event_type: str = "FO_EXPIRY",
    event_date: date = date(2026, 3, 26),
    confidence_adjustment: int = 10,
    trading_enabled: bool = True,
    symbol: str | None = None,
    is_deleted: bool = False,
    position_size_multiplier: Decimal = Decimal("0.70"),
):
    """Create a mock EventCalendar ORM instance."""
    mock = MagicMock()
    mock.event_type = event_type
    mock.event_date = event_date
    mock.confidence_adjustment = confidence_adjustment
    mock.trading_enabled = trading_enabled
    mock.symbol = symbol
    mock.is_deleted = is_deleted
    mock.position_size_multiplier = position_size_multiplier
    mock.risk_level = "HIGH"
    return mock


# ============================================================================
# EventAdjustment Dataclass Tests
# ============================================================================


class TestEventAdjustment:
    """Test EventAdjustment frozen dataclass."""

    def test_no_events_adjustment(self):
        """Default adjustment with no events has zero adjustment and trading enabled."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=(),
            details=(),
        )
        assert adj.total_confidence_adjustment == 0
        assert adj.trading_enabled is True
        assert adj.active_events == ()
        assert adj.details == ()

    def test_single_event_adjustment(self):
        """Single event creates correct adjustment."""
        adj = EventAdjustment(
            total_confidence_adjustment=15,
            trading_enabled=True,
            active_events=("RBI_POLICY",),
            details=(("RBI_POLICY", 15),),
        )
        assert adj.total_confidence_adjustment == 15
        assert adj.active_events == ("RBI_POLICY",)

    def test_trading_disabled(self):
        """trading_enabled=False blocks all trading."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=False,
            active_events=("UNION_BUDGET",),
            details=(("UNION_BUDGET", 0),),
        )
        assert adj.trading_enabled is False

    def test_frozen_immutability(self):
        """EventAdjustment is immutable."""
        adj = EventAdjustment(
            total_confidence_adjustment=10,
            trading_enabled=True,
            active_events=("FO_EXPIRY",),
            details=(("FO_EXPIRY", 10),),
        )
        with pytest.raises(AttributeError):
            adj.total_confidence_adjustment = 20


# ============================================================================
# EventAdjustmentService Tests
# ============================================================================


class TestEventAdjustmentService:
    """Test EventAdjustmentService query and calculation logic."""

    def setup_method(self):
        self.service = EventAdjustmentService()

    # --- get_today_adjustments ---

    @pytest.mark.asyncio
    async def test_no_events_today(self):
        """No events for today returns zero adjustment with trading enabled."""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 3, 15))
        assert adj.total_confidence_adjustment == 0
        assert adj.trading_enabled is True
        assert adj.active_events == ()
        assert adj.details == ()

    @pytest.mark.asyncio
    async def test_single_event_rbi_policy(self):
        """RBI_POLICY event returns +15 adjustment."""
        mock_db = AsyncMock()
        event = _mock_event(event_type="RBI_POLICY", confidence_adjustment=15)
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 4, 8))
        assert adj.total_confidence_adjustment == 15
        assert adj.trading_enabled is True
        assert "RBI_POLICY" in adj.active_events

    @pytest.mark.asyncio
    async def test_multiple_events_cumulative(self):
        """Multiple events produce cumulative adjustment (AC #2)."""
        mock_db = AsyncMock()
        events = [
            _mock_event(event_type="RBI_POLICY", confidence_adjustment=15),
            _mock_event(event_type="FO_EXPIRY", confidence_adjustment=10),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 4, 8))
        assert adj.total_confidence_adjustment == 25
        assert "RBI_POLICY" in adj.active_events
        assert "FO_EXPIRY" in adj.active_events

    @pytest.mark.asyncio
    async def test_trading_disabled_event(self):
        """Event with trading_enabled=FALSE sets trading_enabled=False (AC #4)."""
        mock_db = AsyncMock()
        event = _mock_event(
            event_type="UNION_BUDGET",
            confidence_adjustment=0,
            trading_enabled=False,
        )
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 2, 1))
        assert adj.trading_enabled is False

    @pytest.mark.asyncio
    async def test_mixed_events_one_disables_trading(self):
        """If ANY event disables trading, result is trading_enabled=False."""
        mock_db = AsyncMock()
        events = [
            _mock_event(event_type="FO_EXPIRY", confidence_adjustment=10, trading_enabled=True),
            _mock_event(event_type="UNION_BUDGET", confidence_adjustment=0, trading_enabled=False),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 2, 1))
        assert adj.trading_enabled is False
        assert adj.total_confidence_adjustment == 10  # Still calculated

    @pytest.mark.asyncio
    async def test_symbol_specific_event(self):
        """Symbol-specific events are included when querying for that symbol (AC #8)."""
        mock_db = AsyncMock()
        events = [
            _mock_event(event_type="FO_EXPIRY", confidence_adjustment=10, symbol=None),
            _mock_event(event_type="QUARTERLY_RESULTS", confidence_adjustment=5, symbol="RELIANCE"),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(
            mock_db, symbol="RELIANCE", today=date(2026, 4, 8),
        )
        assert adj.total_confidence_adjustment == 15  # 10 + 5
        assert "FO_EXPIRY" in adj.active_events
        assert "QUARTERLY_RESULTS" in adj.active_events

    @pytest.mark.asyncio
    async def test_details_contains_per_event_breakdown(self):
        """Details tuple contains (event_type, adjustment) pairs."""
        mock_db = AsyncMock()
        events = [
            _mock_event(event_type="RBI_POLICY", confidence_adjustment=15),
            _mock_event(event_type="FO_EXPIRY", confidence_adjustment=10),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 4, 8))
        assert ("RBI_POLICY", 15) in adj.details
        assert ("FO_EXPIRY", 10) in adj.details

    # --- calculate_adjusted_threshold ---

    def test_calculate_threshold_no_adjustment(self):
        """Zero adjustment returns base threshold."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=(),
            details=(),
        )
        assert self.service.calculate_adjusted_threshold(50, adj) == 50

    def test_calculate_threshold_with_adjustment(self):
        """Adjustment is added to base threshold."""
        adj = EventAdjustment(
            total_confidence_adjustment=15,
            trading_enabled=True,
            active_events=("RBI_POLICY",),
            details=(("RBI_POLICY", 15),),
        )
        assert self.service.calculate_adjusted_threshold(50, adj) == 65

    def test_calculate_threshold_clamped_to_100(self):
        """Threshold is clamped to max 100 (AC #3)."""
        adj = EventAdjustment(
            total_confidence_adjustment=60,
            trading_enabled=True,
            active_events=("RBI_POLICY", "FO_EXPIRY", "US_FED_DECISION"),
            details=(("RBI_POLICY", 15), ("FO_EXPIRY", 10), ("US_FED_DECISION", 35)),
        )
        assert self.service.calculate_adjusted_threshold(50, adj) == 100

    def test_calculate_threshold_clamped_logs_warning(self, caplog):
        """Warning is logged when threshold clamped to 100 (AC #3)."""
        import logging

        adj = EventAdjustment(
            total_confidence_adjustment=60,
            trading_enabled=True,
            active_events=("RBI_POLICY",),
            details=(("RBI_POLICY", 60),),
        )
        with caplog.at_level(logging.WARNING, logger="backend.services.event_adjustment_service"):
            self.service.calculate_adjusted_threshold(50, adj)
        assert any("clamped to 100" in r.message for r in caplog.records)

    def test_calculate_threshold_floor_clamped_to_0(self):
        """Negative adjustment doesn't produce negative threshold."""
        adj = EventAdjustment(
            total_confidence_adjustment=-60,
            trading_enabled=True,
            active_events=("BENIGN_EVENT",),
            details=(("BENIGN_EVENT", -60),),
        )
        assert self.service.calculate_adjusted_threshold(50, adj) == 0

    def test_calculate_threshold_trading_disabled(self):
        """Trading disabled returns 100 (effectively blocks everything)."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=False,
            active_events=("UNION_BUDGET",),
            details=(("UNION_BUDGET", 0),),
        )
        assert self.service.calculate_adjusted_threshold(50, adj) == 100

    # --- is_trading_enabled ---

    def test_is_trading_enabled_true(self):
        """Returns True when adjustment has trading enabled."""
        adj = EventAdjustment(
            total_confidence_adjustment=10,
            trading_enabled=True,
            active_events=("FO_EXPIRY",),
            details=(("FO_EXPIRY", 10),),
        )
        assert self.service.is_trading_enabled(adj) is True

    def test_is_trading_enabled_false(self):
        """Returns False when any event disables trading."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=False,
            active_events=("UNION_BUDGET",),
            details=(("UNION_BUDGET", 0),),
        )
        assert self.service.is_trading_enabled(adj) is False

    @pytest.mark.asyncio
    async def test_default_today_uses_date_today(self):
        """When today is not provided, uses date.today()."""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db)
        assert adj.total_confidence_adjustment == 0
        # Verify execute was called (query was issued)
        mock_db.execute.assert_called_once()


# ============================================================================
# Audit Trail Logging Tests (AC #6)
# ============================================================================


class TestEventAdjustmentAudit:
    """Test audit trail logging for event adjustments."""

    def setup_method(self):
        self.service = EventAdjustmentService()

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_logs_threshold_adjustment(self, mock_audit):
        """Logs threshold adjustment with event details (AC #6)."""
        mock_audit.return_value = None
        adj = EventAdjustment(
            total_confidence_adjustment=15,
            trading_enabled=True,
            active_events=("RBI_POLICY",),
            details=(("RBI_POLICY", 15),),
        )
        await self.service.log_adjustment_to_audit(adj, base_threshold=50, adjusted_threshold=65)
        mock_audit.assert_called_once()
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["event_type"] == "EVENT_THRESHOLD_ADJUSTMENT"
        assert "50" in call_kwargs["event_description"]
        assert "65" in call_kwargs["event_description"]
        assert "RBI_POLICY" in call_kwargs["event_description"]

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_logs_trading_disabled(self, mock_audit):
        """Logs trading disabled event to audit trail."""
        mock_audit.return_value = None
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=False,
            active_events=("UNION_BUDGET",),
            details=(("UNION_BUDGET", 0),),
        )
        await self.service.log_adjustment_to_audit(adj, base_threshold=50, adjusted_threshold=100)
        mock_audit.assert_called_once()
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["event_type"] == "EVENT_TRADING_DISABLED"
        assert "UNION_BUDGET" in call_kwargs["event_description"]

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_skips_when_no_events(self, mock_audit):
        """Does not log to audit when no events are active."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=(),
            details=(),
        )
        await self.service.log_adjustment_to_audit(adj, base_threshold=50, adjusted_threshold=50)
        mock_audit.assert_not_called()

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_includes_symbol(self, mock_audit):
        """Audit log includes symbol when provided."""
        mock_audit.return_value = None
        adj = EventAdjustment(
            total_confidence_adjustment=5,
            trading_enabled=True,
            active_events=("QUARTERLY_RESULTS",),
            details=(("QUARTERLY_RESULTS", 5),),
        )
        await self.service.log_adjustment_to_audit(
            adj, base_threshold=50, adjusted_threshold=55, symbol="RELIANCE",
        )
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["symbol"] == "RELIANCE"


# ============================================================================
# Story 5.3: Position Size Multiplier Tests
# ============================================================================


class TestEventAdjustmentPositionSizeMultiplier:
    """Test position_size_multiplier field on EventAdjustment dataclass."""

    def test_default_multiplier_is_1(self):
        """Default position_size_multiplier is 1.0 (no reduction)."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=(),
            details=(),
        )
        assert adj.position_size_multiplier == 1.0

    def test_explicit_multiplier(self):
        """Explicit position_size_multiplier is preserved."""
        adj = EventAdjustment(
            total_confidence_adjustment=15,
            trading_enabled=True,
            active_events=("RBI_POLICY",),
            details=(("RBI_POLICY", 15),),
            position_size_multiplier=0.50,
        )
        assert adj.position_size_multiplier == 0.50

    def test_zero_multiplier(self):
        """Zero multiplier (blocks trading entirely)."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=("CUSTOM_EVENT",),
            details=(("CUSTOM_EVENT", 0),),
            position_size_multiplier=0.0,
        )
        assert adj.position_size_multiplier == 0.0

    def test_frozen_multiplier(self):
        """position_size_multiplier is immutable."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=(),
            details=(),
            position_size_multiplier=0.70,
        )
        with pytest.raises(AttributeError):
            adj.position_size_multiplier = 0.50


class TestGetTodayAdjustmentsPositionSize:
    """Test get_today_adjustments() returns correct position_size_multiplier."""

    def setup_method(self):
        self.service = EventAdjustmentService()

    @pytest.mark.asyncio
    async def test_no_events_returns_default_multiplier(self):
        """No events returns position_size_multiplier=1.0."""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 3, 15))
        assert adj.position_size_multiplier == 1.0

    @pytest.mark.asyncio
    async def test_single_event_returns_its_multiplier(self):
        """Single event returns that event's position_size_multiplier."""
        mock_db = AsyncMock()
        event = _mock_event(
            event_type="RBI_POLICY",
            position_size_multiplier=Decimal("0.50"),
        )
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 4, 8))
        assert adj.position_size_multiplier == 0.50

    @pytest.mark.asyncio
    async def test_multiple_events_returns_minimum_multiplier(self):
        """Multiple events return MIN multiplier (strictest rule)."""
        mock_db = AsyncMock()
        events = [
            _mock_event(event_type="RBI_POLICY", position_size_multiplier=Decimal("0.50")),
            _mock_event(event_type="FO_EXPIRY", position_size_multiplier=Decimal("0.70")),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 4, 8))
        assert adj.position_size_multiplier == 0.50

    @pytest.mark.asyncio
    async def test_zero_multiplier_event(self):
        """Event with 0.0 multiplier returns 0.0."""
        mock_db = AsyncMock()
        event = _mock_event(
            event_type="CUSTOM_EVENT",
            position_size_multiplier=Decimal("0.00"),
        )
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [event]
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 4, 8))
        assert adj.position_size_multiplier == 0.0

    @pytest.mark.asyncio
    async def test_all_events_multiplier_1_returns_1(self):
        """Events all with multiplier=1.0 returns 1.0 (no reduction)."""
        mock_db = AsyncMock()
        events = [
            _mock_event(event_type="FO_EXPIRY", position_size_multiplier=Decimal("1.00")),
            _mock_event(event_type="US_FED_DECISION", position_size_multiplier=Decimal("1.00")),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(mock_db, today=date(2026, 4, 8))
        assert adj.position_size_multiplier == 1.0

    @pytest.mark.asyncio
    async def test_symbol_specific_events_use_min_across_all(self):
        """Global + symbol-specific events use MIN multiplier across all."""
        mock_db = AsyncMock()
        events = [
            _mock_event(event_type="FO_EXPIRY", position_size_multiplier=Decimal("0.70"), symbol=None),
            _mock_event(event_type="QUARTERLY_RESULTS", position_size_multiplier=Decimal("0.50"), symbol="RELIANCE"),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_db.execute = AsyncMock(return_value=mock_result)

        adj = await self.service.get_today_adjustments(
            mock_db, symbol="RELIANCE", today=date(2026, 4, 8),
        )
        assert adj.position_size_multiplier == 0.50


class TestPositionSizeReductionAudit:
    """Test audit trail logging for position size reduction (Story 5.3 AC #5)."""

    def setup_method(self):
        self.service = EventAdjustmentService()

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_logs_size_reduction(self, mock_audit):
        """Logs position size reduction with event details."""
        mock_audit.return_value = None
        adj = EventAdjustment(
            total_confidence_adjustment=15,
            trading_enabled=True,
            active_events=("RBI_POLICY",),
            details=(("RBI_POLICY", 15),),
            position_size_multiplier=0.50,
        )
        await self.service.log_position_size_reduction(
            adj, original_quantity=500, reduced_quantity=250,
        )
        mock_audit.assert_called_once()
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["event_type"] == "EVENT_SIZE_REDUCTION"
        assert "500" in call_kwargs["event_description"]
        assert "250" in call_kwargs["event_description"]
        assert "0.5" in call_kwargs["event_description"]
        assert "RBI_POLICY" in call_kwargs["event_description"]

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_skips_when_no_reduction(self, mock_audit):
        """Does not log when multiplier is 1.0 (no reduction)."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=("FO_EXPIRY",),
            details=(("FO_EXPIRY", 0),),
            position_size_multiplier=1.0,
        )
        await self.service.log_position_size_reduction(
            adj, original_quantity=500, reduced_quantity=500,
        )
        mock_audit.assert_not_called()

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_includes_symbol(self, mock_audit):
        """Position size reduction audit includes symbol."""
        mock_audit.return_value = None
        adj = EventAdjustment(
            total_confidence_adjustment=5,
            trading_enabled=True,
            active_events=("QUARTERLY_RESULTS",),
            details=(("QUARTERLY_RESULTS", 5),),
            position_size_multiplier=0.50,
        )
        await self.service.log_position_size_reduction(
            adj, original_quantity=500, reduced_quantity=250, symbol="RELIANCE",
        )
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["symbol"] == "RELIANCE"

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_skips_when_zero_multiplier(self, mock_audit):
        """Does not log reduction when multiplier is 0.0 (trade blocked, not reduced)."""
        adj = EventAdjustment(
            total_confidence_adjustment=0,
            trading_enabled=True,
            active_events=("CUSTOM_EVENT",),
            details=(("CUSTOM_EVENT", 0),),
            position_size_multiplier=0.0,
        )
        await self.service.log_position_size_reduction(
            adj, original_quantity=500, reduced_quantity=0,
        )
        mock_audit.assert_not_called()


# ============================================================================
# Story 5.4: US Fed Decision Trading Block Tests
# ============================================================================


class TestFedBlockResult:
    """Test FedBlockResult frozen dataclass."""

    def test_default_values(self):
        """Default FedBlockResult is not blocked."""
        result = FedBlockResult()
        assert result.is_blocked is False
        assert result.block_reason == ""
        assert result.block_end_time == ""
        assert result.fed_event_found is False
        assert result.event_details == ""

    def test_blocked_state(self):
        """FedBlockResult with block active."""
        result = FedBlockResult(
            is_blocked=True,
            block_reason="FED_DECISION_BLOCK",
            block_end_time="09:45",
            fed_event_found=True,
            event_details="US_FED_DECISION on 2026-03-18",
        )
        assert result.is_blocked is True
        assert result.block_reason == "FED_DECISION_BLOCK"
        assert result.block_end_time == "09:45"

    def test_frozen_immutability(self):
        """FedBlockResult is immutable."""
        result = FedBlockResult()
        with pytest.raises(AttributeError):
            result.is_blocked = True

    def test_fed_event_found_not_blocked(self):
        """Fed event found but outside block window."""
        result = FedBlockResult(
            fed_event_found=True,
            event_details="US_FED_DECISION on 2026-03-18 (outside block window)",
        )
        assert result.is_blocked is False
        assert result.fed_event_found is True


class TestFedBlockConstants:
    """Test module-level Fed block constants."""

    def test_block_start_time(self):
        """FED_BLOCK_START_TIME is 09:15."""
        assert FED_BLOCK_START_TIME == "09:15"

    def test_block_duration_minutes(self):
        """FED_BLOCK_DURATION_MINUTES is 30."""
        assert FED_BLOCK_DURATION_MINUTES == 30


class TestCheckFedBlock:
    """Test check_fed_block() method."""

    def setup_method(self):
        self.service = EventAdjustmentService()

    def _mock_db_with_events(self, events):
        """Create mock DB returning given events.

        Supports both .all() and .first() access patterns.
        """
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = events
        mock_result.scalars.return_value.first.return_value = events[0] if events else None
        mock_db.execute = AsyncMock(return_value=mock_result)
        return mock_db

    @pytest.mark.asyncio
    async def test_no_fed_event_today(self):
        """No US_FED_DECISION event returns not blocked."""
        mock_db = self._mock_db_with_events([])
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 15, 9, 30), today=date(2026, 3, 15),
        )
        assert result.is_blocked is False
        assert result.fed_event_found is False

    @pytest.mark.asyncio
    async def test_within_block_window_blocked(self):
        """Within block window (09:30) returns blocked."""
        event = _mock_event(event_type="US_FED_DECISION")
        mock_db = self._mock_db_with_events([event])
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 18, 9, 30), today=date(2026, 3, 18),
        )
        assert result.is_blocked is True
        assert result.block_reason == "FED_DECISION_BLOCK"
        assert result.block_end_time == "09:45"
        assert result.fed_event_found is True

    @pytest.mark.asyncio
    async def test_exactly_at_block_start_blocked(self):
        """Exactly at 09:15 is blocked (inclusive start)."""
        event = _mock_event(event_type="US_FED_DECISION")
        mock_db = self._mock_db_with_events([event])
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 18, 9, 15), today=date(2026, 3, 18),
        )
        assert result.is_blocked is True

    @pytest.mark.asyncio
    async def test_exactly_at_block_end_not_blocked(self):
        """Exactly at 09:45 is NOT blocked (exclusive end)."""
        event = _mock_event(event_type="US_FED_DECISION")
        mock_db = self._mock_db_with_events([event])
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 18, 9, 45), today=date(2026, 3, 18),
        )
        assert result.is_blocked is False
        assert result.fed_event_found is True

    @pytest.mark.asyncio
    async def test_before_block_window_not_blocked(self):
        """Before 09:15 is not blocked."""
        event = _mock_event(event_type="US_FED_DECISION")
        mock_db = self._mock_db_with_events([event])
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 18, 9, 10), today=date(2026, 3, 18),
        )
        assert result.is_blocked is False
        assert result.fed_event_found is True

    @pytest.mark.asyncio
    async def test_after_block_window_not_blocked(self):
        """After 09:45 is not blocked."""
        event = _mock_event(event_type="US_FED_DECISION")
        mock_db = self._mock_db_with_events([event])
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 18, 10, 0), today=date(2026, 3, 18),
        )
        assert result.is_blocked is False
        assert result.fed_event_found is True

    @pytest.mark.asyncio
    async def test_block_window_event_details(self):
        """Blocked result includes event details."""
        event = _mock_event(event_type="US_FED_DECISION")
        mock_db = self._mock_db_with_events([event])
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 18, 9, 20), today=date(2026, 3, 18),
        )
        assert "US_FED_DECISION" in result.event_details
        assert "2026-03-18" in result.event_details

    @pytest.mark.asyncio
    async def test_fed_block_independent_of_other_events(self):
        """Fed block query filters to US_FED_DECISION only, ignoring other event types (AC #8).

        The check_fed_block() query includes .where(event_type == 'US_FED_DECISION'),
        so other events on the same day (e.g. FO_EXPIRY) are excluded at the DB level.
        This test verifies the method works when the DB returns only the Fed event.
        """
        events = [_mock_event(event_type="US_FED_DECISION")]
        mock_db = self._mock_db_with_events(events)
        result = await self.service.check_fed_block(
            mock_db, current_time_ist=datetime(2026, 3, 18, 9, 30), today=date(2026, 3, 18),
        )
        assert result.is_blocked is True
        # Verify the query was issued (DB-level filtering for US_FED_DECISION)
        mock_db.execute.assert_called_once()


class TestFedBlockAudit:
    """Test audit trail logging for Fed block (AC #6)."""

    def setup_method(self):
        self.service = EventAdjustmentService()

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_logs_when_blocked(self, mock_audit):
        """Logs Fed block to audit trail with block_start, block_end, reason (AC #6)."""
        mock_audit.return_value = None
        result = FedBlockResult(
            is_blocked=True,
            block_reason="FED_DECISION_BLOCK",
            block_end_time="09:45",
            fed_event_found=True,
            event_details="US_FED_DECISION on 2026-03-18",
        )
        await self.service.log_fed_block(result)
        mock_audit.assert_called_once()
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["event_type"] == "FED_DECISION_BLOCK_ACTIVE"
        assert "09:15" in call_kwargs["event_description"]  # block_start
        assert "09:45" in call_kwargs["event_description"]  # block_end

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_audit_skips_when_not_blocked(self, mock_audit):
        """Does not log when not blocked."""
        result = FedBlockResult()
        await self.service.log_fed_block(result)
        mock_audit.assert_not_called()


class TestFedBlockNotification:
    """Test Telegram notifications for Fed block (AC #3, #4)."""

    def setup_method(self):
        self.service = EventAdjustmentService()

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.EventAdjustmentService._send_telegram_alert")
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_notify_block_start(self, mock_audit, mock_telegram):
        """Logs block start to audit and sends Telegram alert (AC #3)."""
        mock_audit.return_value = None
        mock_telegram.return_value = None
        result = FedBlockResult(
            is_blocked=True,
            block_reason="FED_DECISION_BLOCK",
            block_end_time="09:45",
            fed_event_found=True,
            event_details="US_FED_DECISION on 2026-03-18",
        )
        await self.service.notify_fed_block_start(result)
        mock_audit.assert_called_once()
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["event_type"] == "FED_BLOCK_STARTED"
        assert "09:45" in call_kwargs["event_description"]
        mock_telegram.assert_called_once()
        assert "09:45" in mock_telegram.call_args[0][0]

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.EventAdjustmentService._send_telegram_alert")
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_notify_block_start_skips_when_not_blocked(self, mock_audit, mock_telegram):
        """Does not notify when not blocked."""
        result = FedBlockResult()
        await self.service.notify_fed_block_start(result)
        mock_audit.assert_not_called()
        mock_telegram.assert_not_called()

    @pytest.mark.asyncio
    @patch("backend.services.event_adjustment_service.EventAdjustmentService._send_telegram_alert")
    @patch("backend.services.event_adjustment_service.audit_trade_decision")
    async def test_notify_block_end(self, mock_audit, mock_telegram):
        """Logs block end to audit and sends Telegram alert (AC #4)."""
        mock_audit.return_value = None
        mock_telegram.return_value = None
        await self.service.notify_fed_block_end()
        mock_audit.assert_called_once()
        call_kwargs = mock_audit.call_args[1]
        assert call_kwargs["event_type"] == "FED_BLOCK_ENDED"
        mock_telegram.assert_called_once()
        assert "resumed" in mock_telegram.call_args[0][0]

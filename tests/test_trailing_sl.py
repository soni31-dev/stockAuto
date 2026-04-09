"""Tests for Story 4.6: Trailing Stop-Loss at 80% of Peak Profit.

Covers:
- TrailingStopResult frozen dataclass
- RiskConfig trailing SL fields
- evaluate_trailing_sl() method on RiskManager
- Per-account trailing SL config overrides
- FYERS modify_order() method
- Position model trailing SL columns
- Trailing SL audit logging
"""

import pytest
from decimal import Decimal
from dataclasses import FrozenInstanceError
from unittest.mock import patch, AsyncMock, MagicMock

from backend.core.risk_manager import (
    RiskConfig,
    RiskManager,
    TrailingStopResult,
    DEFAULT_TRAILING_SL_ACTIVATION_R,
    DEFAULT_TRAILING_SL_LOCK_PCT,
    DEFAULT_TRAILING_SL_MODIFICATION_THRESHOLD_PCT,
    DEFAULT_TRAILING_SL_TIGHTEN_R,
    DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT,
    audit_trailing_sl_event,
)
from backend.services.broker_api import OrderResponse


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_risk_config(**overrides) -> RiskConfig:
    """Build RiskConfig with optional overrides."""
    defaults = {
        "trailing_sl_activation_r": 1.0,
        "trailing_sl_lock_pct": 0.80,
        "trailing_sl_modification_threshold_pct": 0.003,
        "trailing_sl_tighten_r": 2.0,
        "trailing_sl_tighten_lock_pct": 0.90,
    }
    defaults.update(overrides)
    return RiskConfig(**defaults)


# ---------------------------------------------------------------------------
# Task 6.1: TestTrailingStopResult — frozen dataclass
# ---------------------------------------------------------------------------

class TestTrailingStopResult:
    def test_default_values(self):
        """All fields have sensible defaults."""
        result = TrailingStopResult()
        assert result.symbol == ""
        assert result.account_id == ""
        assert result.entry_price == Decimal("0")
        assert result.current_price == Decimal("0")
        assert result.direction == ""
        assert result.current_sl == Decimal("0")
        assert result.new_sl == Decimal("0")
        assert result.peak_profit == Decimal("0")
        assert result.unrealized_pnl == Decimal("0")
        assert result.r_multiple == Decimal("0")
        assert result.activation_r == 1.0
        assert result.lock_pct == 0.80
        assert result.should_update is False
        assert result.update_reason == ""

    def test_frozen(self):
        """Dataclass is immutable."""
        result = TrailingStopResult()
        with pytest.raises((AttributeError, FrozenInstanceError)):
            result.should_update = True  # type: ignore[misc]

    def test_custom_values(self):
        """Can create with custom field values."""
        result = TrailingStopResult(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            current_price=Decimal("520"),
            direction="LONG",
            current_sl=Decimal("490"),
            new_sl=Decimal("516"),
            peak_profit=Decimal("20"),
            unrealized_pnl=Decimal("20"),
            r_multiple=Decimal("2"),
            activation_r=1.0,
            lock_pct=0.80,
            should_update=True,
            update_reason="",
        )
        assert result.symbol == "SBIN"
        assert result.new_sl == Decimal("516")
        assert result.should_update is True


# ---------------------------------------------------------------------------
# Task 6.2: TestRiskConfigTrailingSL
# ---------------------------------------------------------------------------

class TestRiskConfigTrailingSL:
    def test_default_trailing_sl_fields(self):
        """RiskConfig has trailing SL defaults."""
        cfg = RiskConfig()
        assert cfg.trailing_sl_activation_r == 1.0
        assert cfg.trailing_sl_lock_pct == 0.80
        assert cfg.trailing_sl_modification_threshold_pct == 0.003

    def test_custom_trailing_sl_fields(self):
        """Can override trailing SL fields."""
        cfg = RiskConfig(
            trailing_sl_activation_r=1.5,
            trailing_sl_lock_pct=0.90,
            trailing_sl_modification_threshold_pct=0.005,
        )
        assert cfg.trailing_sl_activation_r == 1.5
        assert cfg.trailing_sl_lock_pct == 0.90
        assert cfg.trailing_sl_modification_threshold_pct == 0.005

    def test_from_dict_loads_trailing_sl(self):
        """from_dict loads trailing SL params (not percentage-divided)."""
        params = {
            "trailing_sl_activation_r": "1.5",
            "trailing_sl_lock_pct": "0.90",
            "trailing_sl_modification_threshold_pct": "0.005",
        }
        cfg = RiskConfig.from_dict(params)
        assert cfg.trailing_sl_activation_r == 1.5
        assert cfg.trailing_sl_lock_pct == 0.90
        assert cfg.trailing_sl_modification_threshold_pct == 0.005

    def test_default_constants(self):
        """Module-level defaults match expected values."""
        assert DEFAULT_TRAILING_SL_ACTIVATION_R == 1.0
        assert DEFAULT_TRAILING_SL_LOCK_PCT == 0.80
        assert DEFAULT_TRAILING_SL_MODIFICATION_THRESHOLD_PCT == 0.003


# ---------------------------------------------------------------------------
# Task 6.3: TestEvaluateTrailingSL
# ---------------------------------------------------------------------------

class TestEvaluateTrailingSL:
    def setup_method(self):
        self.rm = RiskManager()

    def test_not_activated_profit_below_1r(self):
        """When profit < 1R, trailing SL is not activated."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("105"),  # 5 profit
            direction="LONG",
            sl_distance=Decimal("10"),  # 1R = 10
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is False
        assert result.update_reason == "NOT_ACTIVATED"
        assert result.r_multiple < Decimal("1")

    def test_activated_profit_equals_1r(self):
        """When profit == 1R, trailing SL activates at breakeven."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),  # 10 profit = 1R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert result.peak_profit == Decimal("10")
        # At 1R: breakeven = entry_price = 100
        assert result.new_sl == Decimal("100")

    def test_activated_profit_above_1r(self):
        """When profit > 1R (but < tighten_r), trailing SL moves to breakeven."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 15 profit = 1.5R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert result.peak_profit == Decimal("15")
        # At 1R-2R range: breakeven = entry_price = 100
        assert result.new_sl == Decimal("100")
        assert result.r_multiple == Decimal("1.5")

    def test_peak_profit_updated_to_max(self):
        """Peak profit is max(provided peak, unrealized_pnl)."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # unrealized = 15
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("20"),  # previous peak higher
            current_sl=Decimal("90"),
        )
        # Peak stays at 20 (previous was higher)
        assert result.peak_profit == Decimal("20")

    def test_peak_profit_increases(self):
        """Peak profit increases when unrealized exceeds previous peak."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("125"),  # unrealized = 25
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("20"),  # previous peak lower
            current_sl=Decimal("90"),
        )
        assert result.peak_profit == Decimal("25")

    def test_direction_guard_long_no_backward(self):
        """LONG: new SL must be > current SL, otherwise NO_IMPROVEMENT."""
        # current_sl is already at 110, new_sl would be 108 → no improvement
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("10"),
            current_sl=Decimal("110"),  # already higher than new SL of 108
        )
        assert result.should_update is False
        assert result.update_reason == "NO_IMPROVEMENT"

    def test_direction_guard_short_no_backward(self):
        """SHORT: new SL must be < current SL, otherwise NO_IMPROVEMENT."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("80"),  # unrealized = 20
            direction="SHORT",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("20"),
            current_sl=Decimal("80"),  # already lower than new_sl = 100 - 16 = 84
        )
        assert result.should_update is False
        assert result.update_reason == "NO_IMPROVEMENT"

    def test_modification_threshold_below(self):
        """Don't update if change < 0.3% of entry price."""
        # With breakeven logic: at 2R+, use percentage fallback.
        # entry=1000, sl_dist=10, current_price=1020 (2R), peak=20
        # new_sl (tightened 90%) = 1000 + (20 * 0.90) = 1018
        # current_sl=1016, diff=2 < threshold=3 → BELOW_THRESHOLD
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("1000"),
            current_price=Decimal("1020"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("20"),
            current_sl=Decimal("1016"),
        )
        assert result.should_update is False
        assert result.update_reason == "BELOW_THRESHOLD"

    def test_modification_threshold_above(self):
        """Update when change > 0.3% of entry price."""
        # At 2R+, percentage fallback: entry=1000, sl_dist=10,
        # current_price=1020 (2R), peak=20, tightened lock=90%
        # new_sl = 1000 + (20*0.90) = 1018
        # current_sl=1010, diff=8 > threshold=3
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("1000"),
            current_price=Decimal("1020"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("20"),
            current_sl=Decimal("1010"),
        )
        assert result.should_update is True
        assert result.new_sl == Decimal("1018")

    def test_short_direction_basic(self):
        """SHORT trailing SL moves to breakeven (below tighten threshold)."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("85"),  # unrealized = 15, 1.5R
            direction="SHORT",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("110"),
        )
        assert result.should_update is True
        # At 1R-2R range: breakeven = entry_price = 100
        assert result.new_sl == Decimal("100")
        assert result.unrealized_pnl == Decimal("15")

    def test_short_direction_sl_moves_down(self):
        """SHORT: new SL (100 breakeven) < current SL (110) → update allowed."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("85"),  # 1.5R
            direction="SHORT",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("15"),
            current_sl=Decimal("110"),
        )
        assert result.should_update is True
        # At 1R-2R range: breakeven = entry_price = 100
        assert result.new_sl == Decimal("100")

    def test_invalid_input_entry_price_zero(self):
        """entry_price <= 0 → INVALID_INPUT."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("0"),
            current_price=Decimal("100"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is False
        assert result.update_reason == "INVALID_INPUT"

    def test_invalid_input_sl_distance_zero(self):
        """sl_distance <= 0 → INVALID_INPUT."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),
            direction="LONG",
            sl_distance=Decimal("0"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is False
        assert result.update_reason == "INVALID_INPUT"

    def test_negative_peak_profit_clamped(self):
        """Negative peak_profit is clamped to 0."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("-5"),  # negative → clamped to 0
            current_sl=Decimal("90"),
        )
        # After clamping: peak_profit=0, unrealized=10, new_peak=max(0,10)=10
        assert result.peak_profit == Decimal("10")
        assert result.should_update is True

    def test_safety_check_sl_against_direction_long(self):
        """Safety: if computed SL somehow moves below entry for LONG in a bug scenario, clamp."""
        # This is a safety net — normally shouldn't happen with correct formulas
        # Simulate by using a config with lock_pct > 1.0 (shouldn't happen but defensive)
        cfg = _make_risk_config(trailing_sl_lock_pct=0.80)
        # With normal inputs this won't trigger — we test it with the normal path
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("10"),
            current_sl=Decimal("90"),
            config=cfg,
        )
        # Normal case: new_sl=108 > current_sl=90, should update
        assert result.should_update is True
        assert result.new_sl >= result.current_sl

    def test_invalid_direction(self):
        """Invalid direction → INVALID_INPUT."""
        for bad_dir in ("", "UP", "BUY", "invalid"):
            result = self.rm.evaluate_trailing_sl(
                entry_price=Decimal("100"),
                current_price=Decimal("110"),
                direction=bad_dir,
                sl_distance=Decimal("10"),
                peak_profit=Decimal("0"),
                current_sl=Decimal("90"),
            )
            assert result.should_update is False
            assert result.update_reason == "INVALID_INPUT"

    def test_all_checks_pass_returns_empty_reason(self):
        """When all checks pass (below tighten), update_reason is empty string."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 1.5R — below tighten threshold
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert result.update_reason == ""

    def test_result_contains_all_fields(self):
        """Result includes all input fields for audit."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 1.5R — below tighten threshold
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            symbol="SBIN",
            account_id="acc-1",
        )
        assert result.symbol == "SBIN"
        assert result.account_id == "acc-1"
        assert result.entry_price == Decimal("100")
        assert result.current_price == Decimal("115")
        assert result.direction == "LONG"
        assert result.activation_r == 1.0
        assert result.lock_pct == 0.80


# ---------------------------------------------------------------------------
# Task 6.4: TestEvaluateTrailingSLPerAccount
# ---------------------------------------------------------------------------

class TestEvaluateTrailingSLPerAccount:
    def setup_method(self):
        self.rm = RiskManager()

    def test_config_override_lock_pct(self):
        """Per-account config changes lock_pct; below tighten_r uses breakeven."""
        cfg = _make_risk_config(trailing_sl_lock_pct=0.90)
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 1.5R — below tighten_r
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            config=cfg,
        )
        assert result.should_update is True
        # At 1R-2R range: breakeven = entry_price = 100
        assert result.new_sl == Decimal("100")
        assert result.lock_pct == 0.90

    def test_config_override_activation_r(self):
        """Per-account config with higher activation_r."""
        cfg = _make_risk_config(trailing_sl_activation_r=2.0)
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 1.5R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            config=cfg,
        )
        # 1.5R < 2.0R activation → not activated
        assert result.should_update is False
        assert result.update_reason == "NOT_ACTIVATED"
        assert result.activation_r == 2.0

    def test_none_config_uses_defaults(self):
        """None config falls back to self.config (defaults)."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            config=None,
        )
        assert result.activation_r == 1.0
        assert result.lock_pct == 0.80


# ---------------------------------------------------------------------------
# Task 6.5: TestFyersModifyOrder
# ---------------------------------------------------------------------------

class TestFyersModifyOrder:
    def setup_method(self):
        from backend.services.fyers_client import FyersAuthManager

        self.manager = FyersAuthManager(
            app_id="test-app", secret_key="test-secret"
        )

    @pytest.mark.asyncio
    async def test_modify_order_success(self):
        """Successful modify_order returns OrderResponse(success=True)."""
        mock_model = MagicMock()
        mock_model.update_order.return_value = {
            "s": "ok",
            "id": "ORD-123",
            "message": "Order modified",
        }
        self.manager._fyers_model = mock_model

        result = await self.manager.modify_order(
            {"id": "ORD-123", "type": 3, "stopPrice": 108.0}
        )
        assert result.success is True
        assert result.order_id == "ORD-123"
        mock_model.update_order.assert_called_once()

    @pytest.mark.asyncio
    async def test_modify_order_failure(self):
        """Failed modify_order returns OrderResponse(success=False)."""
        mock_model = MagicMock()
        mock_model.update_order.return_value = {
            "s": "error",
            "message": "Invalid order",
        }
        self.manager._fyers_model = mock_model

        result = await self.manager.modify_order(
            {"id": "ORD-123", "type": 3, "stopPrice": 108.0}
        )
        assert result.success is False
        assert "Invalid order" in result.message

    @pytest.mark.asyncio
    async def test_modify_order_not_authenticated(self):
        """modify_order raises AuthenticationError when not authenticated."""
        from backend.services.broker_api import AuthenticationError

        with pytest.raises(AuthenticationError):
            await self.manager.modify_order(
                {"id": "ORD-123", "type": 3, "stopPrice": 108.0}
            )

    @pytest.mark.asyncio
    async def test_modify_order_retry_on_failure(self):
        """modify_order retries 2 times on exception before returning failure."""
        mock_model = MagicMock()
        mock_model.update_order.side_effect = [
            Exception("Network error"),
            Exception("Network error"),
            Exception("Network error"),
        ]
        self.manager._fyers_model = mock_model

        result = await self.manager.modify_order(
            {"id": "ORD-123", "type": 3, "stopPrice": 108.0}
        )
        assert result.success is False
        assert mock_model.update_order.call_count == 3  # 1 + 2 retries

    @pytest.mark.asyncio
    async def test_modify_order_retry_succeeds_on_second(self):
        """modify_order succeeds after first failure."""
        mock_model = MagicMock()
        mock_model.update_order.side_effect = [
            Exception("Network error"),
            {"s": "ok", "id": "ORD-123", "message": "Order modified"},
        ]
        self.manager._fyers_model = mock_model

        result = await self.manager.modify_order(
            {"id": "ORD-123", "type": 3, "stopPrice": 108.0}
        )
        assert result.success is True
        assert mock_model.update_order.call_count == 2


# ---------------------------------------------------------------------------
# Task 6.6: TestPositionModelTrailingFields
# ---------------------------------------------------------------------------

class TestPositionModelTrailingFields:
    def test_trailing_sl_columns_exist(self):
        """Position model has trailing_sl_active, peak_profit, initial_sl_distance columns."""
        from backend.models.position import Position

        table = Position.__table__
        column_names = {col.name for col in table.columns}
        assert "trailing_sl_active" in column_names
        assert "peak_profit" in column_names
        assert "initial_sl_distance" in column_names

    def test_trailing_sl_column_defaults(self):
        """Trailing SL columns have correct defaults."""
        from backend.models.position import Position

        table = Position.__table__
        cols = {col.name: col for col in table.columns}

        # trailing_sl_active defaults to False
        assert cols["trailing_sl_active"].default is not None
        assert cols["trailing_sl_active"].default.arg is False

        # peak_profit defaults to 0
        assert cols["peak_profit"].default is not None
        assert cols["peak_profit"].default.arg == 0


# ---------------------------------------------------------------------------
# Task 6.7: TestAuditTrailingSlEvent
# ---------------------------------------------------------------------------

class TestAuditTrailingSlEvent:
    @pytest.mark.asyncio
    async def test_trailing_sl_updated_logged(self):
        """TRAILING_SL_UPDATED event logged on successful update."""
        trailing_result = TrailingStopResult(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("100"),
            current_price=Decimal("120"),
            direction="LONG",
            current_sl=Decimal("90"),
            new_sl=Decimal("116"),
            peak_profit=Decimal("20"),
            unrealized_pnl=Decimal("20"),
            r_multiple=Decimal("2"),
            should_update=True,
        )
        order_resp = OrderResponse(
            order_id="ORD-456", status="ok", message="Modified", success=True
        )

        with patch(
            "backend.utils.audit.audit_trade_decision", new_callable=AsyncMock
        ) as mock_audit:
            await audit_trailing_sl_event(trailing_result, order_resp)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args
            assert call_kwargs.kwargs["event_type"] == "TRAILING_SL_UPDATED"
            assert "SBIN" in call_kwargs.kwargs["event_description"]

    @pytest.mark.asyncio
    async def test_trailing_sl_update_failed_logged(self):
        """TRAILING_SL_UPDATE_FAILED event logged on failed modify."""
        trailing_result = TrailingStopResult(
            symbol="SBIN",
            account_id="acc-1",
            should_update=True,
            new_sl=Decimal("116"),
            current_sl=Decimal("90"),
            peak_profit=Decimal("20"),
        )
        order_resp = OrderResponse(
            order_id="", status="error", message="Failed", success=False
        )

        with patch(
            "backend.utils.audit.audit_trade_decision", new_callable=AsyncMock
        ) as mock_audit:
            await audit_trailing_sl_event(trailing_result, order_resp)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args
            assert call_kwargs.kwargs["event_type"] == "TRAILING_SL_UPDATE_FAILED"

    @pytest.mark.asyncio
    async def test_no_event_when_should_update_false(self):
        """No audit event when should_update is False."""
        trailing_result = TrailingStopResult(should_update=False)

        with patch(
            "backend.utils.audit.audit_trade_decision", new_callable=AsyncMock
        ) as mock_audit:
            await audit_trailing_sl_event(trailing_result, None)
            mock_audit.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_crash_on_audit_failure(self):
        """Audit failure does not raise."""
        trailing_result = TrailingStopResult(
            symbol="SBIN", should_update=True, new_sl=Decimal("116")
        )
        order_resp = OrderResponse(success=True, order_id="ORD-1")

        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
            side_effect=Exception("DB down"),
        ):
            # Should not raise
            await audit_trailing_sl_event(trailing_result, order_resp)


# ---------------------------------------------------------------------------
# Story 10.8: Trailing Stop Tightening Tests
# ---------------------------------------------------------------------------

class TestTightenConfigDefaults:
    """Task 6.1: RiskConfig tighten defaults."""

    def test_tighten_defaults(self):
        """RiskConfig has tighten defaults."""
        cfg = RiskConfig()
        assert cfg.trailing_sl_tighten_r == 2.0
        assert cfg.trailing_sl_tighten_lock_pct == 0.90

    def test_module_level_defaults(self):
        """Module-level default constants."""
        assert DEFAULT_TRAILING_SL_TIGHTEN_R == 2.0
        assert DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT == 0.90

    def test_from_dict_loads_tighten_params(self):
        """from_dict loads tighten params."""
        params = {
            "trailing_sl_tighten_r": "3.0",
            "trailing_sl_tighten_lock_pct": "0.95",
        }
        cfg = RiskConfig.from_dict(params)
        assert cfg.trailing_sl_tighten_r == 3.0
        assert cfg.trailing_sl_tighten_lock_pct == 0.95

    def test_from_dict_missing_tighten_uses_defaults(self):
        """from_dict falls back to defaults when tighten params missing."""
        cfg = RiskConfig.from_dict({})
        assert cfg.trailing_sl_tighten_r == 2.0
        assert cfg.trailing_sl_tighten_lock_pct == 0.90

    def test_custom_tighten_fields(self):
        """Can override tighten fields."""
        cfg = RiskConfig(
            trailing_sl_tighten_r=1.5,
            trailing_sl_tighten_lock_pct=0.95,
        )
        assert cfg.trailing_sl_tighten_r == 1.5
        assert cfg.trailing_sl_tighten_lock_pct == 0.95


class TestTightenBelowThreshold:
    """Task 6.2: Below tighten threshold uses standard lock (AC #2)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_below_tighten_r_uses_breakeven(self):
        """At 1.5R (< 2.0R tighten_r), breakeven SL is used."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 15 profit = 1.5R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert result.lock_pct == 0.80
        # At 1R-2R range: breakeven = entry_price = 100
        assert result.new_sl == Decimal("100")


class TestTightenAtThreshold:
    """Task 6.3: At tighten threshold (2.0R exactly), 90% lock applied (AC #1)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_at_tighten_r_uses_tightened_lock(self):
        """At exactly 2.0R, tightened 90% lock activates."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("120"),  # 20 profit = 2.0R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert result.lock_pct == 0.90
        # new_sl = 100 + (20 * 0.90) = 118
        assert result.new_sl == Decimal("118")


class TestTightenAboveThreshold:
    """Task 6.4: Above tighten threshold (2.5R), 90% lock applied (AC #1)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_above_tighten_r_uses_tightened_lock(self):
        """At 2.5R (> 2.0R), tightened 90% lock is used."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("125"),  # 25 profit = 2.5R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert result.lock_pct == 0.90
        # new_sl = 100 + (25 * 0.90) = 122.5
        assert result.new_sl == Decimal("122.5")


class TestTightenLongCalculation:
    """Task 6.5: LONG tightened calculation (AC #3)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_long_tightened_sl(self):
        """LONG: entry=1000, peak=200 (2R), lock=90% → new_sl=1180."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("1000"),
            current_price=Decimal("1200"),  # 200 profit = 2R
            direction="LONG",
            sl_distance=Decimal("100"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("900"),
        )
        assert result.should_update is True
        assert result.lock_pct == 0.90
        assert result.new_sl == Decimal("1180")


class TestTightenShortCalculation:
    """Task 6.6: SHORT tightened calculation (AC #3)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_short_tightened_sl(self):
        """SHORT: entry=1000, peak=200 (2R), lock=90% → new_sl=820."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("1000"),
            current_price=Decimal("800"),  # 200 profit = 2R
            direction="SHORT",
            sl_distance=Decimal("100"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("1100"),
        )
        assert result.should_update is True
        assert result.lock_pct == 0.90
        assert result.new_sl == Decimal("820")


class TestTightenResultLockPct:
    """Task 6.7: TrailingStopResult.lock_pct reflects effective value (AC #4)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_lock_pct_reflects_effective_standard(self):
        """At 1.5R, result.lock_pct == 0.80."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.lock_pct == 0.80

    def test_lock_pct_reflects_effective_tightened(self):
        """At 2.0R, result.lock_pct == 0.90."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("120"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.lock_pct == 0.90


class TestTightenUpdateReason:
    """Task 6.8: update_reason mentions tightening (AC #4)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_update_reason_includes_tightened(self):
        """When tightened, update_reason mentions tightening."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("120"),  # 2.0R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert "tighten" in result.update_reason.lower()

    def test_update_reason_no_tighten_below_threshold(self):
        """When not tightened, update_reason does not mention tightening."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 1.5R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert "tighten" not in result.update_reason.lower()


class TestTightenDisableMechanism:
    """Task 6.9: tighten_r=999 disables tightening (AC #7)."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_tighten_r_999_never_tightens(self):
        """With tighten_r=999, even at 2R, breakeven applies (below tighten threshold)."""
        cfg = _make_risk_config(trailing_sl_tighten_r=999.0)
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("120"),  # 2.0R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            config=cfg,
        )
        assert result.should_update is True
        assert result.lock_pct == 0.80
        # Below tighten_r (999): breakeven = entry_price = 100
        assert result.new_sl == Decimal("100")


class TestTightenCustomConfig:
    """Task 6.11: Custom tighten config."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_custom_tighten_at_1_5r_with_95pct(self):
        """Tighten at 1.5R with 95% lock."""
        cfg = _make_risk_config(
            trailing_sl_tighten_r=1.5,
            trailing_sl_tighten_lock_pct=0.95,
        )
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 1.5R exactly
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            config=cfg,
        )
        assert result.should_update is True
        assert result.lock_pct == 0.95
        # new_sl = 100 + (15 * 0.95) = 114.25
        assert result.new_sl == Decimal("114.25")


class TestTightenTransition:
    """Task 6.12: Transition from below to above tighten threshold."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_transition_1_9r_to_2_1r(self):
        """At 1.9R breakeven, at 2.1R tightened lock."""
        # 1.9R → breakeven
        result_before = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("119"),  # 19 profit = 1.9R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result_before.lock_pct == 0.80
        # At 1R-2R range: breakeven = entry_price = 100
        assert result_before.new_sl == Decimal("100")

        # 2.1R → tightened 90%
        result_after = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("121"),  # 21 profit = 2.1R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("19"),  # peak from previous call
            current_sl=Decimal("100"),  # SL from previous call (breakeven)
        )
        assert result_after.lock_pct == 0.90
        # new_sl = 100 + (21 * 0.90) = 118.9
        assert result_after.new_sl == Decimal("118.9")


class TestTightenAudit:
    """Task 6.1 (audit): Audit includes tighten info (AC #6)."""

    @pytest.mark.asyncio
    async def test_audit_includes_tighten_info(self):
        """Audit details include tightened and effective_lock_pct."""
        trailing_result = TrailingStopResult(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("100"),
            current_price=Decimal("120"),
            direction="LONG",
            current_sl=Decimal("90"),
            new_sl=Decimal("118"),
            peak_profit=Decimal("20"),
            unrealized_pnl=Decimal("20"),
            r_multiple=Decimal("2"),
            lock_pct=0.90,
            should_update=True,
            update_reason="tightened at 2.0R",
        )
        order_resp = OrderResponse(
            order_id="ORD-789", status="ok", message="Modified", success=True
        )

        with patch(
            "backend.utils.audit.audit_trade_decision", new_callable=AsyncMock
        ) as mock_audit:
            await audit_trailing_sl_event(trailing_result, order_resp)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args.kwargs
            details = call_kwargs["all_dimension_scores"]
            assert "lock_pct" in details
            assert details["lock_pct"] == "0.9"
            assert "tightened" in details
            assert details["tightened"] == "True"


# ---------------------------------------------------------------------------
# Candle-structure trailing SL tests (spec compliance)
# ---------------------------------------------------------------------------


class TestCandleStructureTrailing:
    """Verify candle-structure trailing SL per spec."""

    def setup_method(self):
        self.rm = RiskManager()

    def test_at_1r_uses_breakeven_not_percentage(self):
        """At exactly 1R, SL = entry_price (breakeven), not 80% of peak."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),  # 10 profit = 1R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
        )
        assert result.should_update is True
        assert result.new_sl == Decimal("100")  # breakeven

    def test_at_1r_with_candle_low_above_breakeven(self):
        """At 1R with prev candle low above entry → use candle low."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            prev_candle_low=Decimal("103"),
        )
        assert result.should_update is True
        assert result.new_sl == Decimal("103")

    def test_at_1r_with_candle_low_below_breakeven_uses_breakeven(self):
        """At 1R with prev candle low below entry → use breakeven."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("110"),
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("90"),
            prev_candle_low=Decimal("97"),
        )
        assert result.should_update is True
        assert result.new_sl == Decimal("100")  # breakeven, not 97

    def test_post_1r_trails_candle_low_long(self):
        """Post-tighten_r (2R+), SL trails prev candle low for LONG."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("125"),  # 25 profit = 2.5R
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("25"),
            current_sl=Decimal("100"),
            prev_candle_low=Decimal("118"),
        )
        assert result.should_update is True
        assert result.new_sl == Decimal("118")

    def test_post_1r_trails_candle_high_short(self):
        """Post-tighten_r (2R+), SL trails prev candle high for SHORT."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("75"),  # 25 profit = 2.5R
            direction="SHORT",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("25"),
            current_sl=Decimal("100"),
            prev_candle_high=Decimal("82"),
        )
        assert result.should_update is True
        assert result.new_sl == Decimal("82")

    def test_sl_never_moves_backward_with_candle(self):
        """SL at 103 should not drop to 101 even if candle low is 101."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("115"),  # 1.5R, in 1R-2R range
            direction="LONG",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("15"),
            current_sl=Decimal("103"),
            prev_candle_low=Decimal("101"),
        )
        # Breakeven (100) < current_sl (103) → clamped to 103 → no improvement
        assert result.should_update is False
        assert result.update_reason == "NO_IMPROVEMENT"

    def test_short_at_1r_breakeven(self):
        """SHORT at 1R should set SL to entry (breakeven)."""
        result = self.rm.evaluate_trailing_sl(
            entry_price=Decimal("100"),
            current_price=Decimal("90"),  # 10 profit = 1R
            direction="SHORT",
            sl_distance=Decimal("10"),
            peak_profit=Decimal("0"),
            current_sl=Decimal("110"),
        )
        assert result.should_update is True
        assert result.new_sl == Decimal("100")

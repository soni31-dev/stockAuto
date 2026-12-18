"""Tests for Story 4.5: Stop-Loss Calculation and Order Placement.

Covers:
- StopLossResult frozen dataclass
- calculate_stop_loss() method on RiskManager
- OrderResponse frozen dataclass
- FYERS order placement
- Position model
- Audit logging for SL events
"""

import pytest
from decimal import Decimal
from dataclasses import FrozenInstanceError
from unittest.mock import patch, AsyncMock, MagicMock

from backend.core.risk_manager import (
    RiskConfig,
    RiskManager,
    StopLossResult,
    BLOCK_SL_TOO_TIGHT,
    BLOCK_SL_TOO_WIDE,
    BLOCK_SL_CALCULATION_FAILED,
    DEFAULT_SL_MIN_DISTANCE_PCT,
    DEFAULT_SL_MAX_DISTANCE_PCT,
    audit_stop_loss_event,
)
from backend.services.broker_api import OrderResponse


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _make_risk_config(**overrides) -> RiskConfig:
    """Build RiskConfig with optional overrides."""
    defaults = {
        "sl_atr_multiplier_5m": 1.5,
        "sl_atr_multiplier_15m": 1.5,
        "sl_atr_multiplier_1h": 2.0,
    }
    defaults.update(overrides)
    return RiskConfig(**defaults)


# ---------------------------------------------------------------------------
# Task 1 Tests: StopLossResult frozen dataclass
# ---------------------------------------------------------------------------

class TestStopLossResult:
    def test_default_values(self):
        """All fields have sensible defaults."""
        result = StopLossResult()
        assert result.symbol == ""
        assert result.account_id == ""
        assert result.entry_price == Decimal("0")
        assert result.sl_price == Decimal("0")
        assert result.sl_distance == Decimal("0")
        assert result.sl_distance_pct == 0.0
        assert result.direction == ""
        assert result.timeframe == ""
        assert result.sl_method == ""
        assert result.atr_value == Decimal("0")
        assert result.atr_multiplier == 0.0
        assert result.valid is True
        assert result.block_reason == ""

    def test_frozen(self):
        """Dataclass is immutable."""
        result = StopLossResult()
        with pytest.raises((AttributeError, FrozenInstanceError)):
            result.valid = False  # type: ignore[misc]

    def test_custom_values(self):
        """Can create with custom field values."""
        result = StopLossResult(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            sl_price=Decimal("485"),
            sl_distance=Decimal("15"),
            sl_distance_pct=0.03,
            direction="LONG",
            timeframe="5M",
            sl_method="ATR",
            atr_value=Decimal("10"),
            atr_multiplier=1.5,
            valid=True,
            block_reason="",
        )
        assert result.symbol == "SBIN"
        assert result.sl_price == Decimal("485")
        assert result.sl_method == "ATR"


# ---------------------------------------------------------------------------
# Task 1 Tests: RiskConfig ATR multiplier fields
# ---------------------------------------------------------------------------

class TestRiskConfigATRMultipliers:
    def test_default_atr_multipliers(self):
        """RiskConfig has ATR multiplier defaults."""
        config = RiskConfig()
        assert config.sl_atr_multiplier_5m == 1.5
        assert config.sl_atr_multiplier_15m == 1.5
        assert config.sl_atr_multiplier_1h == 2.0

    def test_custom_atr_multipliers(self):
        """Can override ATR multipliers."""
        config = RiskConfig(sl_atr_multiplier_5m=2.0, sl_atr_multiplier_1h=3.0)
        assert config.sl_atr_multiplier_5m == 2.0
        assert config.sl_atr_multiplier_1h == 3.0

    def test_from_dict_atr_multipliers(self):
        """from_dict() loads ATR multipliers (not percentages)."""
        params = {
            "sl_atr_multiplier_5m": "2.5",
            "sl_atr_multiplier_15m": "1.8",
            "sl_atr_multiplier_1h": "3.0",
        }
        config = RiskConfig.from_dict(params)
        assert config.sl_atr_multiplier_5m == 2.5
        assert config.sl_atr_multiplier_15m == 1.8
        assert config.sl_atr_multiplier_1h == 3.0


# ---------------------------------------------------------------------------
# Task 1 Tests: BLOCK_SL_CALCULATION_FAILED constant
# ---------------------------------------------------------------------------

class TestBlockSLCalculationFailed:
    def test_constant_exists(self):
        """BLOCK_SL_CALCULATION_FAILED constant exists with correct value."""
        assert BLOCK_SL_CALCULATION_FAILED == "SL_CALCULATION_FAILED"


# ---------------------------------------------------------------------------
# Task 2 Tests: calculate_stop_loss()
# ---------------------------------------------------------------------------

class TestCalculateStopLoss:
    def test_atr_based_long_5m(self):
        """ATR-based SL for LONG 5M: entry - (ATR × 1.5)."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            account_id="acc-1",
        )
        assert result.valid is True
        assert result.sl_price == Decimal("1000") - Decimal("10") * Decimal("1.5")
        assert result.sl_method == "ATR"
        assert result.direction == "LONG"
        assert result.timeframe == "5M"

    def test_atr_based_long_15m(self):
        """ATR-based SL for LONG 15M: entry - (ATR × 1.5)."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="15M",
            atr_value=Decimal("10"),
        )
        assert result.valid is True
        assert result.sl_price == Decimal("1000") - Decimal("10") * Decimal("1.5")

    def test_atr_based_long_1h(self):
        """ATR-based SL for LONG 1H: entry - (ATR × 2.0)."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="1H",
            atr_value=Decimal("10"),
        )
        assert result.valid is True
        assert result.sl_price == Decimal("1000") - Decimal("10") * Decimal("2.0")

    def test_atr_based_short_5m(self):
        """ATR-based SL for SHORT 5M: entry + (ATR × 1.5)."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="SHORT",
            timeframe="5M",
            atr_value=Decimal("10"),
        )
        assert result.valid is True
        assert result.sl_price == Decimal("1000") + Decimal("10") * Decimal("1.5")

    def test_atr_based_short_1h(self):
        """ATR-based SL for SHORT 1H: entry + (ATR × 2.0)."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="SHORT",
            timeframe="1H",
            atr_value=Decimal("10"),
        )
        assert result.valid is True
        assert result.sl_price == Decimal("1000") + Decimal("10") * Decimal("2.0")

    def test_pattern_based_long(self):
        """Pattern-based SL for LONG: use pattern_sl_level directly."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            pattern_sl_level=Decimal("980"),
        )
        assert result.valid is True
        assert result.sl_price == Decimal("980")
        assert result.sl_method == "PATTERN"

    def test_pattern_based_short(self):
        """Pattern-based SL for SHORT: use pattern_sl_level directly."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="SHORT",
            timeframe="5M",
            pattern_sl_level=Decimal("1020"),
        )
        assert result.valid is True
        assert result.sl_price == Decimal("1020")
        assert result.sl_method == "PATTERN"

    def test_pattern_priority_over_atr(self):
        """Pattern SL used when both pattern and ATR provided (if valid distance)."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            pattern_sl_level=Decimal("980"),
        )
        assert result.sl_method == "PATTERN"
        assert result.sl_price == Decimal("980")

    def test_pattern_wrong_side_long_falls_back_to_atr(self):
        """LONG with pattern SL above entry falls back to ATR."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            pattern_sl_level=Decimal("1020"),  # Above entry — wrong for LONG
        )
        assert result.sl_method == "ATR"
        assert result.sl_price == Decimal("985")  # ATR fallback: 1000 - 10*1.5

    def test_pattern_wrong_side_short_falls_back_to_atr(self):
        """SHORT with pattern SL below entry falls back to ATR."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="SHORT",
            timeframe="5M",
            atr_value=Decimal("10"),
            pattern_sl_level=Decimal("980"),  # Below entry — wrong for SHORT
        )
        assert result.sl_method == "ATR"
        assert result.sl_price == Decimal("1015")  # ATR fallback: 1000 + 10*1.5

    def test_pattern_equal_to_entry_falls_back(self):
        """Pattern SL equal to entry price falls back to ATR."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            pattern_sl_level=Decimal("1000"),  # Equal to entry
        )
        assert result.sl_method == "ATR"

    def test_pattern_invalid_falls_back_to_atr(self):
        """Pattern SL too tight falls back to ATR-based."""
        rm = RiskManager()
        # Pattern SL = 999 → distance 1 = 0.1% < 0.5% min → too tight
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            pattern_sl_level=Decimal("999"),
        )
        assert result.sl_method == "ATR"

    def test_sl_too_tight_blocked(self):
        """SL distance below sl_min_distance_pct → blocked."""
        rm = RiskManager()
        # ATR = 1 → distance = 1.5 → 0.15% < 0.5% min
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("1"),
        )
        assert result.valid is False
        assert result.block_reason == BLOCK_SL_TOO_TIGHT

    def test_sl_too_wide_blocked(self):
        """SL distance above sl_max_distance_pct → blocked."""
        rm = RiskManager()
        # ATR = 50 → distance = 75 → 7.5% > 5% max
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("50"),
        )
        assert result.valid is False
        assert result.block_reason == BLOCK_SL_TOO_WIDE

    def test_no_sl_data_blocked(self):
        """No ATR and no pattern SL → blocked."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
        )
        assert result.valid is False
        assert result.block_reason == BLOCK_SL_CALCULATION_FAILED

    def test_invalid_entry_price_blocked(self):
        """entry_price <= 0 → blocked."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("0"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
        )
        assert result.valid is False
        assert result.block_reason == BLOCK_SL_CALCULATION_FAILED

    def test_negative_entry_price_blocked(self):
        """Negative entry_price → blocked."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("-100"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
        )
        assert result.valid is False
        assert result.block_reason == BLOCK_SL_CALCULATION_FAILED

    def test_invalid_direction_blocked(self):
        """Invalid direction string → blocked."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="UP",
            timeframe="5M",
            atr_value=Decimal("10"),
        )
        assert result.valid is False
        assert result.block_reason == BLOCK_SL_CALCULATION_FAILED

    def test_result_fields_populated(self):
        """All result fields are correctly populated."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            account_id="acc-1",
        )
        assert result.entry_price == Decimal("1000")
        assert result.account_id == "acc-1"
        assert result.atr_value == Decimal("10")
        assert result.atr_multiplier == 1.5
        assert result.sl_distance == Decimal("15")
        assert result.sl_distance_pct == pytest.approx(0.015)


# ---------------------------------------------------------------------------
# Task 2 Tests: Per-account config
# ---------------------------------------------------------------------------

class TestCalculateStopLossPerAccount:
    def test_config_override(self):
        """Caller-provided config overrides manager default."""
        rm = RiskManager()  # default multipliers
        override_config = _make_risk_config(sl_atr_multiplier_5m=3.0)
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            config=override_config,
        )
        # 3.0 × 10 = 30 → SL at 970
        assert result.sl_price == Decimal("970")
        assert result.atr_multiplier == 3.0

    def test_none_config_uses_manager_default(self):
        """config=None falls back to self.config."""
        rm = RiskManager()
        result = rm.calculate_stop_loss(
            entry_price=Decimal("1000"),
            direction="LONG",
            timeframe="5M",
            atr_value=Decimal("10"),
            config=None,
        )
        # Default 1.5 × 10 = 15 → SL at 985
        assert result.sl_price == Decimal("985")

    def test_account_isolation(self):
        """Two accounts checked independently with different configs."""
        rm = RiskManager()
        config_a = _make_risk_config(sl_atr_multiplier_5m=1.0)
        config_b = _make_risk_config(sl_atr_multiplier_5m=3.0)

        result_a = rm.calculate_stop_loss(
            entry_price=Decimal("1000"), direction="LONG",
            timeframe="5M", atr_value=Decimal("10"),
            account_id="acc-a", config=config_a,
        )
        result_b = rm.calculate_stop_loss(
            entry_price=Decimal("1000"), direction="LONG",
            timeframe="5M", atr_value=Decimal("10"),
            account_id="acc-b", config=config_b,
        )
        assert result_a.sl_price == Decimal("990")  # 1.0 × 10
        assert result_b.sl_price == Decimal("970")  # 3.0 × 10


# ---------------------------------------------------------------------------
# Task 3 Tests: OrderResponse frozen dataclass
# ---------------------------------------------------------------------------

class TestOrderResponse:
    def test_default_values(self):
        """All fields have sensible defaults."""
        resp = OrderResponse()
        assert resp.order_id == ""
        assert resp.status == ""
        assert resp.message == ""
        assert resp.success is False

    def test_custom_values(self):
        """Can create with custom field values."""
        resp = OrderResponse(
            order_id="123456",
            status="ok",
            message="Order placed",
            success=True,
        )
        assert resp.order_id == "123456"
        assert resp.success is True

    def test_frozen(self):
        """Dataclass is immutable."""
        resp = OrderResponse()
        with pytest.raises((AttributeError, FrozenInstanceError)):
            resp.success = True  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Task 3 Tests: FYERS place_order()
# ---------------------------------------------------------------------------

@pytest.mark.usefixtures("as_if_through_orders")
class TestFyersPlaceOrder:
    @pytest.mark.asyncio
    async def test_place_order_success(self):
        """Successful order returns OrderResponse with order_id."""
        from backend.services.fyers_client import FyersAuthManager

        mgr = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        mock_model = MagicMock()
        mock_model.place_order.return_value = {
            "s": "ok",
            "id": "230310000000001",
            "message": "Order placed successfully",
        }
        mgr._fyers_model = mock_model

        order_data = {
            "symbol": "NSE:SBIN-EQ",
            "qty": 100,
            "type": 3,
            "side": -1,
            "productType": "INTRADAY",
            "limitPrice": 0,
            "stopPrice": 492.16,
            "validity": "DAY",
            "disclosedQty": 0,
            "offlineOrder": False,
        }
        result = await mgr.place_order(order_data)
        assert isinstance(result, OrderResponse)
        assert result.success is True
        assert result.order_id == "230310000000001"
        mock_model.place_order.assert_called_once_with(data=order_data)

    @pytest.mark.asyncio
    async def test_place_order_failure(self):
        """Failed order returns OrderResponse with success=False."""
        from backend.services.fyers_client import FyersAuthManager

        mgr = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        mock_model = MagicMock()
        mock_model.place_order.return_value = {
            "s": "error",
            "message": "Insufficient margin",
        }
        mgr._fyers_model = mock_model

        result = await mgr.place_order({"symbol": "NSE:SBIN-EQ", "qty": 100})
        assert result.success is False
        assert "Insufficient margin" in result.message

    @pytest.mark.asyncio
    async def test_place_order_not_authenticated(self):
        """Raises AuthenticationError when _fyers_model is None."""
        from backend.services.fyers_client import FyersAuthManager
        from backend.services.broker_api import AuthenticationError

        mgr = FyersAuthManager(app_id="test_app", secret_key="test_secret")
        mgr._fyers_model = None

        with pytest.raises(AuthenticationError):
            await mgr.place_order({"symbol": "NSE:SBIN-EQ"})


# ---------------------------------------------------------------------------
# Task 4 Tests: Position model
# ---------------------------------------------------------------------------

class TestPositionModel:
    def test_model_instantiation(self):
        """Position model can be instantiated with required fields."""
        from backend.models.position import Position

        pos = Position(
            account_id="acc-uuid-123",
            symbol="SBIN",
            timeframe="5M",
            direction="LONG",
            entry_price=500.00,
            quantity=100,
            sl_price=485.00,
            sl_order_id="order-123",
        )
        assert pos.symbol == "SBIN"
        assert pos.direction == "LONG"
        assert pos.sl_order_id == "order-123"

    def test_model_tablename(self):
        """Position model uses 'positions' table."""
        from backend.models.position import Position

        assert Position.__tablename__ == "positions"


# ---------------------------------------------------------------------------
# Task 5 Tests: Audit stop-loss events
# ---------------------------------------------------------------------------

class TestAuditStopLossEvent:
    @pytest.mark.asyncio
    async def test_audit_sl_placed(self):
        """SL_ORDER_PLACED event logged on successful placement."""
        sl_result = StopLossResult(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            sl_price=Decimal("485"),
            sl_distance=Decimal("15"),
            valid=True,
        )
        order_resp = OrderResponse(
            order_id="order-123",
            status="ok",
            message="Order placed",
            success=True,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_stop_loss_event(sl_result, order_resp)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "SL_ORDER_PLACED"
            assert call_kwargs["symbol"] == "SBIN"
            assert call_kwargs["account_id"] == "acc-1"

    @pytest.mark.asyncio
    async def test_audit_sl_failed(self):
        """SL_ORDER_FAILED event logged on failed placement."""
        sl_result = StopLossResult(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            sl_price=Decimal("485"),
            valid=True,
        )
        order_resp = OrderResponse(
            order_id="",
            status="error",
            message="Insufficient margin",
            success=False,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_stop_loss_event(sl_result, order_resp)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "SL_ORDER_FAILED"

    @pytest.mark.asyncio
    async def test_audit_failure_swallowed(self):
        """Audit failure does not crash."""
        sl_result = StopLossResult(
            symbol="SBIN",
            account_id="acc-1",
            valid=True,
        )
        order_resp = OrderResponse(success=True, order_id="123")
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
            side_effect=RuntimeError("DB down"),
        ):
            # Should not raise
            await audit_stop_loss_event(sl_result, order_resp)

    @pytest.mark.asyncio
    async def test_audit_no_event_without_order(self):
        """No audit event when order_response is None (calculation only)."""
        sl_result = StopLossResult(valid=True)
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_stop_loss_event(sl_result, None)
            mock_audit.assert_not_called()

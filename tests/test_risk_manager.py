"""Tests for risk management: position sizing, allocation limits, position limits,
daily loss limit enforcement, event-based position size reduction.

Story 4.1: Position Sizing with 1% Risk Per Trade.
Story 4.2: Daily Loss Limit Enforcement (3% Max).
Story 4.3: Per-Stock Allocation Limit (20% Max).
Story 4.4: Max Open Positions Limit (3 Concurrent).
Story 5.3: Event-Based Position Size Reduction.
"""

import pytest
from decimal import Decimal

from unittest.mock import AsyncMock, MagicMock, patch

from backend.core.risk_manager import (
    RiskConfig,
    PositionSizeResult,
    RiskManager,
    DailyLossResult,
    DailyPnLTracker,
    audit_position_sizing,
    SymbolAllocationResult,
    audit_daily_loss_event,
    OpenPositionsResult,
    audit_symbol_allocation_event,
    audit_position_limit_event,
    BLOCK_CAPITAL_UNAVAILABLE,
    BLOCK_CONFIDENCE_BLOCKED,
    BLOCK_DAILY_LOSS_LIMIT,
    BLOCK_MAX_ALLOCATION,
    BLOCK_MAX_POSITIONS,
    BLOCK_POSITION_SIZE_EXCESSIVE,
    BLOCK_POSITION_SIZE_ZERO,
    BLOCK_SL_TOO_TIGHT,
    BLOCK_SL_TOO_WIDE,
    BLOCK_EVENT_POSITION_SIZE_ZERO,
    BLOCK_EVENT_SIZE_BELOW_MINIMUM,
    DAILY_LOSS_WARNING,
    DEFAULT_RISK_PER_TRADE_PCT,
    DEFAULT_MAX_SYMBOL_ALLOCATION_PCT,
    DEFAULT_MAX_OPEN_POSITIONS,
    DEFAULT_MAX_QUANTITY_SANITY,
    DEFAULT_SL_MIN_DISTANCE_PCT,
    DEFAULT_SL_MAX_DISTANCE_PCT,
    DEFAULT_DAILY_LOSS_LIMIT_PCT,
    DEFAULT_DAILY_LOSS_ALERT_THRESHOLD_PCT,
)
from backend.core.confidence_engine import ConfidenceResult


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _make_risk_config(**kwargs) -> RiskConfig:
    """Create RiskConfig with defaults, overridable via kwargs."""
    return RiskConfig(**kwargs)


def _make_confidence_result(
    trade_allowed: bool = True,
    position_size_modifier: float = 1.0,
    total_score: int = 60,
    confidence_level: str = "NORMAL",
    block_reason: str = "",
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
) -> ConfidenceResult:
    """Create a ConfidenceResult for testing risk manager."""
    return ConfidenceResult(
        symbol=symbol,
        timeframe=timeframe,
        pattern_score=30,
        ema_score=15,
        volume_score=10,
        total_score=total_score,
        max_possible=90,
        trade_allowed=trade_allowed,
        pattern_name="Hammer",
        pattern_type="single",
        confidence_level=confidence_level,
        block_reason=block_reason,
        position_size_modifier=position_size_modifier,
    )


# ---------------------------------------------------------------------------
# Task 1 Tests: RiskConfig frozen dataclass
# ---------------------------------------------------------------------------

class TestRiskConfig:
    def test_defaults_values(self):
        config = RiskConfig.defaults()
        assert config.risk_per_trade_pct == DEFAULT_RISK_PER_TRADE_PCT
        assert config.max_symbol_allocation_pct == DEFAULT_MAX_SYMBOL_ALLOCATION_PCT
        assert config.max_open_positions == DEFAULT_MAX_OPEN_POSITIONS
        assert config.max_quantity_sanity == DEFAULT_MAX_QUANTITY_SANITY
        assert config.capital_refresh_time == "09:10"
        assert config.sl_min_distance_pct == DEFAULT_SL_MIN_DISTANCE_PCT
        assert config.sl_max_distance_pct == DEFAULT_SL_MAX_DISTANCE_PCT

    def test_frozen_immutability(self):
        config = RiskConfig.defaults()
        with pytest.raises(AttributeError):
            config.risk_per_trade_pct = 0.02  # type: ignore[misc]

    def test_from_dict_all_overrides(self):
        params = {
            "risk_per_trade_pct": "2.0",           # 2% → 0.02
            "max_symbol_allocation_pct": "30.0",   # 30% → 0.30
            "max_open_positions": "5",
            "sl_min_distance_pct": "1.0",          # 1% → 0.01
            "sl_max_distance_pct": "8.0",          # 8% → 0.08
            "max_quantity_sanity": "5000",
        }
        config = RiskConfig.from_dict(params)
        assert config.risk_per_trade_pct == pytest.approx(0.02)
        assert config.max_symbol_allocation_pct == pytest.approx(0.30)
        assert config.max_open_positions == 5
        assert config.sl_min_distance_pct == pytest.approx(0.01)
        assert config.sl_max_distance_pct == pytest.approx(0.08)
        assert config.max_quantity_sanity == 5000

    def test_from_dict_empty_returns_defaults(self):
        config = RiskConfig.from_dict({})
        assert config == RiskConfig.defaults()

    def test_from_dict_partial_override(self):
        params = {"risk_per_trade_pct": "1.5"}  # 1.5% → 0.015
        config = RiskConfig.from_dict(params)
        assert config.risk_per_trade_pct == pytest.approx(0.015)
        assert config.max_open_positions == DEFAULT_MAX_OPEN_POSITIONS  # unchanged

    def test_from_dict_bad_value_uses_default(self):
        params = {"risk_per_trade_pct": "not_a_number"}
        config = RiskConfig.from_dict(params)
        assert config.risk_per_trade_pct == DEFAULT_RISK_PER_TRADE_PCT

    def test_from_dict_ignores_unknown_keys(self):
        params = {"unknown_param": "42"}
        config = RiskConfig.from_dict(params)
        assert config == RiskConfig.defaults()

    def test_custom_config_creation(self):
        config = _make_risk_config(risk_per_trade_pct=0.02, max_open_positions=5)
        assert config.risk_per_trade_pct == 0.02
        assert config.max_open_positions == 5


# ---------------------------------------------------------------------------
# Task 1b Tests: RiskConfig.from_database()
# ---------------------------------------------------------------------------

def _mock_db_rows(rows: list[tuple[str, str]]):
    """Create mock DB row objects with parameter_name/parameter_value attrs."""
    result = []
    for name, value in rows:
        row = MagicMock()
        row.parameter_name = name
        row.parameter_value = value
        result.append(row)
    return result


class TestRiskConfigFromDatabase:
    def test_loads_system_defaults(self):
        """Loads risk params from system_config when no account overrides."""
        session = MagicMock()
        # account_config: empty
        # system_config: has risk params
        session.execute.side_effect = [
            MagicMock(fetchall=MagicMock(return_value=[])),
            MagicMock(fetchall=MagicMock(return_value=_mock_db_rows([
                ("risk_per_trade_pct", "1.0"),
                ("max_symbol_allocation_pct", "20.0"),
                ("max_open_positions", "3"),
                ("sl_min_distance_pct", "0.5"),
                ("sl_max_distance_pct", "5.0"),
                ("max_quantity_sanity", "10000"),
            ]))),
        ]
        config = RiskConfig.from_database("acc-1", session)
        assert config.risk_per_trade_pct == pytest.approx(0.01)
        assert config.max_symbol_allocation_pct == pytest.approx(0.20)
        assert config.max_open_positions == 3

    def test_account_overrides_take_precedence(self):
        """Account-specific config overrides system defaults."""
        session = MagicMock()
        session.execute.side_effect = [
            MagicMock(fetchall=MagicMock(return_value=_mock_db_rows([
                ("risk_per_trade_pct", "2.0"),  # account override: 2%
            ]))),
            MagicMock(fetchall=MagicMock(return_value=_mock_db_rows([
                ("risk_per_trade_pct", "1.0"),  # system default: 1%
                ("max_open_positions", "3"),
            ]))),
        ]
        config = RiskConfig.from_database("acc-1", session)
        assert config.risk_per_trade_pct == pytest.approx(0.02)  # account wins
        assert config.max_open_positions == 3  # system default used

    def test_empty_string_override_not_skipped(self):
        """Empty string in account_config must NOT fall through to system default."""
        session = MagicMock()
        session.execute.side_effect = [
            MagicMock(fetchall=MagicMock(return_value=_mock_db_rows([
                ("max_open_positions", ""),  # empty string override
            ]))),
            MagicMock(fetchall=MagicMock(return_value=_mock_db_rows([
                ("max_open_positions", "5"),  # system default
            ]))),
        ]
        config = RiskConfig.from_database("acc-1", session)
        # Empty string should be caught by from_dict() ValueError, falling
        # back to field default (3), NOT to system default (5)
        assert config.max_open_positions == DEFAULT_MAX_OPEN_POSITIONS

    def test_db_failure_returns_defaults(self):
        """DB exception returns default config."""
        session = MagicMock()
        session.execute.side_effect = Exception("DB connection failed")
        config = RiskConfig.from_database("acc-1", session)
        assert config == RiskConfig.defaults()

    def test_empty_results_returns_defaults(self):
        """No rows in either table returns defaults."""
        session = MagicMock()
        session.execute.side_effect = [
            MagicMock(fetchall=MagicMock(return_value=[])),
            MagicMock(fetchall=MagicMock(return_value=[])),
        ]
        config = RiskConfig.from_database("acc-1", session)
        assert config == RiskConfig.defaults()


# ---------------------------------------------------------------------------
# Task 2 Tests: PositionSizeResult frozen dataclass
# ---------------------------------------------------------------------------

class TestPositionSizeResult:
    def test_default_values(self):
        result = PositionSizeResult()
        assert result.symbol == ""
        assert result.account_id == ""
        assert result.quantity == 0
        assert result.entry_price == Decimal("0")
        assert result.sl_price == Decimal("0")
        assert result.trade_allowed is True
        assert result.block_reason == ""
        assert result.position_size_modifier == 1.0

    def test_frozen_immutability(self):
        result = PositionSizeResult(symbol="RELIANCE")
        with pytest.raises(AttributeError):
            result.quantity = 100  # type: ignore[misc]

    def test_custom_values(self):
        result = PositionSizeResult(
            symbol="SBIN",
            account_id="acc-1",
            quantity=2500,
            entry_price=Decimal("100"),
            sl_price=Decimal("98"),
            sl_distance=Decimal("2"),
            risk_amount=Decimal("5000"),
            position_value=Decimal("250000"),
            position_size_modifier=1.0,
            trade_allowed=True,
            capital_used=Decimal("500000"),
        )
        assert result.quantity == 2500
        assert result.position_value == Decimal("250000")


# ---------------------------------------------------------------------------
# Task 3 Tests: RiskManager position sizing
# ---------------------------------------------------------------------------

class TestCalculatePositionSize:
    """Tests for RiskManager.calculate_position_size()."""

    def test_basic_formula(self):
        """capital=500000, risk=1%, entry=100, sl=98 → qty=2500."""
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            account_id="acc-1",
            symbol="RELIANCE",
            entry_price=Decimal("100"),
            sl_price=Decimal("98"),
            capital=Decimal("500000"),
            confidence_result=cr,
        )
        assert result.trade_allowed is True
        assert result.quantity == 2500
        assert result.risk_amount == Decimal("5000")
        assert result.sl_distance == Decimal("2")
        assert result.position_value == Decimal("250000")

    def test_modifier_normal(self):
        """Normal confidence (1.0x) → no change."""
        rm = RiskManager()
        cr = _make_confidence_result(position_size_modifier=1.0)
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        assert result.quantity == 2500

    def test_modifier_high(self):
        """High confidence (1.2x) → 20% more shares."""
        rm = RiskManager()
        cr = _make_confidence_result(position_size_modifier=1.2)
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        # 2500 * 1.2 = 3000
        assert result.quantity == 3000

    def test_modifier_blocked(self):
        """Blocked confidence (0.0x) → trade not allowed."""
        rm = RiskManager()
        cr = _make_confidence_result(
            trade_allowed=False,
            position_size_modifier=0.0,
            block_reason="CONFIDENCE_TOO_LOW",
        )
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CONFIDENCE_BLOCKED
        assert result.quantity == 0

    def test_quantity_rounds_down(self):
        """Quantity always rounds DOWN via int() truncation."""
        rm = RiskManager()
        cr = _make_confidence_result()
        # capital=100000, risk=1%=1000, sl_distance=3 → 1000/3 = 333.33 → 333
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("97"),
            Decimal("100000"), cr,
        )
        assert result.quantity == 333

    def test_quantity_rounds_down_with_modifier(self):
        """Modifier applied then truncated: int(333 * 1.2) = int(399.6) = 399."""
        rm = RiskManager()
        cr = _make_confidence_result(position_size_modifier=1.2)
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("97"),
            Decimal("100000"), cr,
        )
        assert result.quantity == 399

    def test_zero_quantity_blocked(self):
        """Very large SL → quantity rounds to 0 → blocked."""
        rm = RiskManager(_make_risk_config(sl_max_distance_pct=0.50))
        cr = _make_confidence_result()
        # capital=10000, risk=100, sl_distance=200 → 100/200 = 0.5 → int=0
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("500"), Decimal("300"),
            Decimal("10000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_POSITION_SIZE_ZERO

    def test_excessive_quantity_blocked(self):
        """Quantity > max_quantity_sanity → blocked."""
        rm = RiskManager(_make_risk_config(max_quantity_sanity=100))
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_POSITION_SIZE_EXCESSIVE
        assert result.quantity == 2500  # still calculated, just blocked

    def test_sl_too_tight(self):
        """SL distance < 0.5% of entry → blocked."""
        rm = RiskManager()
        cr = _make_confidence_result()
        # entry=1000, sl=999.4 → distance=0.6 → 0.06% < 0.5%
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("1000"), Decimal("999.40"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_SL_TOO_TIGHT

    def test_sl_too_wide(self):
        """SL distance > 5% of entry → blocked."""
        rm = RiskManager()
        cr = _make_confidence_result()
        # entry=100, sl=93 → distance=7 → 7% > 5%
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("93"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_SL_TOO_WIDE

    def test_sl_at_minimum_boundary(self):
        """SL distance exactly at 0.5% → allowed."""
        rm = RiskManager()
        cr = _make_confidence_result()
        # entry=1000, sl=995 → distance=5 → exactly 0.5%
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("1000"), Decimal("995"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is True

    def test_sl_at_maximum_boundary(self):
        """SL distance exactly at 5% → allowed."""
        rm = RiskManager()
        cr = _make_confidence_result()
        # entry=100, sl=95 → distance=5 → exactly 5%
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("95"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is True

    def test_zero_sl_distance_blocked(self):
        """Entry == SL → distance=0 → blocked."""
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("100"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_POSITION_SIZE_ZERO

    def test_short_position_sl_above(self):
        """Short: entry < sl, distance still positive via abs()."""
        rm = RiskManager()
        cr = _make_confidence_result()
        # Short: entry=100, sl=102 → distance=2
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("102"),
            Decimal("500000"), cr,
        )
        assert result.trade_allowed is True
        assert result.sl_distance == Decimal("2")
        assert result.quantity == 2500

    def test_result_includes_account_id(self):
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-123", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        assert result.account_id == "acc-123"

    def test_result_includes_modifier(self):
        rm = RiskManager()
        cr = _make_confidence_result(position_size_modifier=1.2)
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        assert result.position_size_modifier == 1.2

    def test_custom_risk_config(self):
        """Custom risk % (2%) doubles position size."""
        config = _make_risk_config(risk_per_trade_pct=0.02)
        rm = RiskManager(config)
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        # risk=500000*0.02=10000, distance=2, qty=5000
        assert result.quantity == 5000


# ---------------------------------------------------------------------------
# Task 4 Tests: Per-stock allocation check
# ---------------------------------------------------------------------------

class TestCheckSymbolAllocation:
    """Story 4.1 placeholder tests — updated for SymbolAllocationResult return type."""

    def test_within_limit(self):
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN", account_id="acc-1",
            entry_price=Decimal("500"), original_quantity=100,
            current_exposure=Decimal("0"), capital=Decimal("500000"),
        )
        assert result.allowed is True
        assert result.block_reason == ""

    def test_exactly_at_limit(self):
        """Exactly at 20% limit → allowed."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN", account_id="acc-1",
            entry_price=Decimal("1000"), original_quantity=100,
            current_exposure=Decimal("0"), capital=Decimal("500000"),
        )
        assert result.allowed is True

    def test_exceeds_limit(self):
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN", account_id="acc-1",
            entry_price=Decimal("1000"), original_quantity=101,
            current_exposure=Decimal("0"), capital=Decimal("500000"),
        )
        # 101 * 1000 = 101000 > 100000 → sized down to 100
        assert result.allowed is True
        assert result.sized_down is True
        assert result.adjusted_quantity == 100

    def test_cumulative_exceeds_limit(self):
        """Existing exposure + new exceeds limit."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN", account_id="acc-1",
            entry_price=Decimal("500"), original_quantity=100,
            current_exposure=Decimal("60000"), capital=Decimal("500000"),
        )
        # 60000 + 50000 = 110000 > 100000 (20% of 500000) → sized down
        assert result.allowed is True
        assert result.sized_down is True
        # Remaining room: 100000 - 60000 = 40000, 40000/500 = 80
        assert result.adjusted_quantity == 80

    def test_custom_allocation_limit(self):
        config = _make_risk_config(max_symbol_allocation_pct=0.30)
        rm = RiskManager(config)
        result = rm.check_symbol_allocation(
            symbol="SBIN", account_id="acc-1",
            entry_price=Decimal("500"), original_quantity=280,
            current_exposure=Decimal("0"), capital=Decimal("500000"),
        )
        # 30% of 500000 = 150000, 280*500=140000 < 150000 → allowed
        assert result.allowed is True


# ---------------------------------------------------------------------------
# Task 5 Tests: Max open positions check
# ---------------------------------------------------------------------------

class TestCheckOpenPositions:
    """Story 4.1 placeholder tests — updated for OpenPositionsResult return type."""

    def test_below_limit(self):
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=2, account_id="acc-1")
        assert isinstance(result, OpenPositionsResult)
        assert result.allowed is True
        assert result.block_reason == ""

    def test_at_limit(self):
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=3, account_id="acc-1")
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_POSITIONS

    def test_above_limit(self):
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=5, account_id="acc-1")
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_POSITIONS

    def test_zero_positions(self):
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=0, account_id="acc-1")
        assert result.allowed is True

    def test_custom_limit(self):
        config = _make_risk_config(max_open_positions=5)
        rm = RiskManager(config)
        result = rm.check_open_positions(current_open_count=4, account_id="acc-1")
        assert result.allowed is True
        result = rm.check_open_positions(current_open_count=5, account_id="acc-1")
        assert result.allowed is False


# ---------------------------------------------------------------------------
# Task 6 Tests: Account capital fetching
# ---------------------------------------------------------------------------

class TestGetAccountCapital:
    def test_cache_hit(self):
        rm = RiskManager()
        rm.cache_capital("acc-1", Decimal("500000"))
        capital = rm.get_account_capital("acc-1")
        assert capital == Decimal("500000")

    def test_fallback_to_db_capital(self):
        rm = RiskManager()
        capital = rm.get_account_capital("acc-1", db_capital=Decimal("300000"))
        assert capital == Decimal("300000")

    def test_db_capital_cached_after_fetch(self):
        rm = RiskManager()
        rm.get_account_capital("acc-1", db_capital=Decimal("300000"))
        # Should be cached now
        capital = rm.get_account_capital("acc-1")
        assert capital == Decimal("300000")

    def test_no_capital_returns_none(self):
        rm = RiskManager()
        capital = rm.get_account_capital("acc-1")
        assert capital is None

    def test_zero_db_capital_returns_none(self):
        rm = RiskManager()
        capital = rm.get_account_capital("acc-1", db_capital=Decimal("0"))
        assert capital is None

    def test_clear_cache(self):
        rm = RiskManager()
        rm.cache_capital("acc-1", Decimal("500000"))
        rm.clear_capital_cache()
        capital = rm.get_account_capital("acc-1")
        assert capital is None

    def test_multiple_accounts_isolated(self):
        rm = RiskManager()
        rm.cache_capital("acc-1", Decimal("500000"))
        rm.cache_capital("acc-2", Decimal("300000"))
        assert rm.get_account_capital("acc-1") == Decimal("500000")
        assert rm.get_account_capital("acc-2") == Decimal("300000")
        assert rm.get_account_capital("acc-3") is None

    def test_negative_db_capital_returns_none(self):
        rm = RiskManager()
        capital = rm.get_account_capital("acc-1", db_capital=Decimal("-100"))
        assert capital is None

    def test_capital_drift_warning(self, caplog):
        """Cache with >10% drift from DB capital logs warning."""
        import logging
        rm = RiskManager()
        with caplog.at_level(logging.WARNING):
            rm.cache_capital(
                "acc-1",
                Decimal("600000"),
                db_capital=Decimal("500000"),
            )
        assert "Capital drift" in caplog.text
        # Capital is still cached despite warning
        assert rm.get_account_capital("acc-1") == Decimal("600000")

    def test_capital_no_drift_warning(self, caplog):
        """Cache with <10% drift does not log warning."""
        import logging
        rm = RiskManager()
        with caplog.at_level(logging.WARNING):
            rm.cache_capital(
                "acc-1",
                Decimal("505000"),
                db_capital=Decimal("500000"),
            )
        assert "Capital drift" not in caplog.text


# ---------------------------------------------------------------------------
# Task 9 Tests: Comprehensive / edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_very_small_capital(self):
        """Small capital → small quantity."""
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("10000"), cr,
        )
        # risk=100, distance=2, qty=50
        assert result.trade_allowed is True
        assert result.quantity == 50

    def test_very_large_capital(self):
        """Large capital with sane SL → may exceed sanity check."""
        rm = RiskManager()
        cr = _make_confidence_result()
        # capital=100M, risk=1M, distance=2, qty=500000 > 10000 sanity
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("100000000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_POSITION_SIZE_EXCESSIVE

    def test_negative_sl_distance_short(self):
        """Short position with SL above entry → abs() makes it positive."""
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("200"), Decimal("204"),
            Decimal("500000"), cr,
        )
        assert result.sl_distance == Decimal("4")
        assert result.trade_allowed is True
        # risk=5000, distance=4, qty=1250
        assert result.quantity == 1250

    def test_batch_position_sizing(self):
        """Batch sizing with per-item error handling."""
        rm = RiskManager()
        entries = [
            ("acc-1", "RELIANCE", Decimal("100"), Decimal("98"), Decimal("500000")),
            ("acc-2", "SBIN", Decimal("200"), Decimal("196"), Decimal("300000")),
        ]
        results = []
        for account_id, symbol, entry, sl, capital in entries:
            cr = _make_confidence_result(symbol=symbol)
            try:
                result = rm.calculate_position_size(
                    account_id, symbol, entry, sl, capital, cr,
                )
                results.append(result)
            except Exception:
                pass  # per-item error handling

        assert len(results) == 2
        assert results[0].quantity == 2500  # 5000/2
        assert results[1].quantity == 750   # 3000/4

    def test_capital_used_always_set(self):
        """capital_used is set in all result types."""
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        assert result.capital_used == Decimal("500000")

    def test_blocked_result_capital_used(self):
        """Even blocked trades report capital_used."""
        rm = RiskManager()
        cr = _make_confidence_result(trade_allowed=False, position_size_modifier=0.0)
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("500000"), cr,
        )
        assert result.capital_used == Decimal("500000")

    def test_negative_capital_blocked(self):
        """Negative capital → blocked with CAPITAL_UNAVAILABLE."""
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("-50000"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CAPITAL_UNAVAILABLE

    def test_zero_capital_blocked(self):
        """Zero capital → blocked with CAPITAL_UNAVAILABLE."""
        rm = RiskManager()
        cr = _make_confidence_result()
        result = rm.calculate_position_size(
            "acc-1", "SBIN", Decimal("100"), Decimal("98"),
            Decimal("0"), cr,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CAPITAL_UNAVAILABLE


# ---------------------------------------------------------------------------
# Task 8 Tests: Audit logging
# ---------------------------------------------------------------------------

class TestAuditPositionSizing:
    @pytest.mark.asyncio
    async def test_audit_allowed_trade(self):
        """Allowed trade logs POSITION_SIZED event."""
        result = PositionSizeResult(
            symbol="RELIANCE",
            account_id="acc-1",
            quantity=2500,
            entry_price=Decimal("100"),
            sl_price=Decimal("98"),
            sl_distance=Decimal("2"),
            risk_amount=Decimal("5000"),
            position_value=Decimal("250000"),
            position_size_modifier=1.0,
            trade_allowed=True,
            capital_used=Decimal("500000"),
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_position_sizing(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "POSITION_SIZED"
            assert call_kwargs["symbol"] == "RELIANCE"
            assert call_kwargs["account_id"] == "acc-1"
            assert call_kwargs["trade_executed"] is True

    @pytest.mark.asyncio
    async def test_audit_blocked_trade(self):
        """Blocked trade logs POSITION_BLOCKED event."""
        result = PositionSizeResult(
            symbol="SBIN",
            account_id="acc-2",
            trade_allowed=False,
            block_reason="POSITION_SIZE_ZERO_SL_TOO_WIDE",
            sl_distance=Decimal("200"),
            position_size_modifier=1.0,
            capital_used=Decimal("500000"),
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_position_sizing(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "POSITION_BLOCKED"
            assert call_kwargs["trade_executed"] is False
            assert call_kwargs["decision_reasoning"] == "POSITION_SIZE_ZERO_SL_TOO_WIDE"

    @pytest.mark.asyncio
    async def test_audit_failure_does_not_raise(self):
        """Audit failure is swallowed — never crashes the system."""
        result = PositionSizeResult(
            symbol="RELIANCE",
            account_id="acc-1",
            trade_allowed=True,
            capital_used=Decimal("500000"),
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
            side_effect=RuntimeError("DB down"),
        ):
            # Should not raise
            await audit_position_sizing(result)


# ===========================================================================
# Story 4.2 Tests: Daily Loss Limit Enforcement (3% Max)
# ===========================================================================

# ---------------------------------------------------------------------------
# Task 1 Tests: RiskConfig daily loss fields
# ---------------------------------------------------------------------------

class TestRiskConfigDailyLoss:
    def test_defaults_include_daily_loss_fields(self):
        config = RiskConfig.defaults()
        assert config.daily_loss_limit_pct == DEFAULT_DAILY_LOSS_LIMIT_PCT
        assert config.daily_loss_alert_threshold_pct == DEFAULT_DAILY_LOSS_ALERT_THRESHOLD_PCT
        assert config.daily_loss_limit_pct == pytest.approx(0.03)
        assert config.daily_loss_alert_threshold_pct == pytest.approx(0.02)

    def test_from_dict_converts_daily_loss_pct(self):
        """DB stores 3.0 (3%), code converts to 0.03."""
        params = {"daily_loss_limit_pct": "3.0", "daily_loss_alert_threshold_pct": "2.0"}
        config = RiskConfig.from_dict(params)
        assert config.daily_loss_limit_pct == pytest.approx(0.03)
        assert config.daily_loss_alert_threshold_pct == pytest.approx(0.02)

    def test_from_dict_custom_daily_loss(self):
        """Custom daily loss limit: 5% → 0.05."""
        params = {"daily_loss_limit_pct": "5.0"}
        config = RiskConfig.from_dict(params)
        assert config.daily_loss_limit_pct == pytest.approx(0.05)
        # alert threshold unchanged
        assert config.daily_loss_alert_threshold_pct == DEFAULT_DAILY_LOSS_ALERT_THRESHOLD_PCT

    def test_from_database_loads_daily_loss(self):
        """daily_loss_limit_pct loaded from DB via per_account category."""
        session = MagicMock()
        session.execute.side_effect = [
            MagicMock(fetchall=MagicMock(return_value=_mock_db_rows([
                ("daily_loss_limit_pct", "4.0"),  # account override: 4%
            ]))),
            MagicMock(fetchall=MagicMock(return_value=_mock_db_rows([
                ("daily_loss_limit_pct", "3.0"),  # system default: 3%
                ("daily_loss_alert_threshold_pct", "2.0"),
            ]))),
        ]
        config = RiskConfig.from_database("acc-1", session)
        assert config.daily_loss_limit_pct == pytest.approx(0.04)  # account wins
        assert config.daily_loss_alert_threshold_pct == pytest.approx(0.02)


# ---------------------------------------------------------------------------
# Task 2 Tests: DailyLossResult frozen dataclass
# ---------------------------------------------------------------------------

class TestDailyLossResult:
    def test_default_values(self):
        result = DailyLossResult()
        assert result.account_id == ""
        assert result.daily_pnl == Decimal("0")
        assert result.starting_capital == Decimal("0")
        assert result.loss_pct == 0.0
        assert result.limit_pct == 0.03
        assert result.trade_allowed is True
        assert result.block_reason == ""
        assert result.warning_issued is False

    def test_frozen_immutability(self):
        result = DailyLossResult(account_id="acc-1")
        with pytest.raises(AttributeError):
            result.trade_allowed = False  # type: ignore[misc]

    def test_custom_values(self):
        result = DailyLossResult(
            account_id="acc-1",
            daily_pnl=Decimal("-15000"),
            starting_capital=Decimal("500000"),
            loss_pct=0.03,
            limit_pct=0.03,
            trade_allowed=False,
            block_reason=BLOCK_DAILY_LOSS_LIMIT,
            warning_issued=True,
        )
        assert result.daily_pnl == Decimal("-15000")
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_DAILY_LOSS_LIMIT


# ---------------------------------------------------------------------------
# Task 3 Tests: DailyPnLTracker
# ---------------------------------------------------------------------------

class TestDailyPnLTracker:
    def test_record_single_loss(self):
        """Single losing trade accumulates correctly."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        result = tracker.record_trade_pnl("acc-1", Decimal("-5000"), config)
        assert result.daily_pnl == Decimal("-5000")
        assert result.trade_allowed is True  # -1% < -3%

    def test_record_multiple_losses_accumulate(self):
        """Multiple losses accumulate to trigger limit."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-5000"), config)  # -1%
        tracker.record_trade_pnl("acc-1", Decimal("-5000"), config)  # -2%
        result = tracker.record_trade_pnl("acc-1", Decimal("-5000"), config)  # -3%
        assert result.daily_pnl == Decimal("-15000")
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_DAILY_LOSS_LIMIT

    def test_warning_at_threshold(self):
        """Warning issued at 2% loss (before 3% halt)."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        result = tracker.record_trade_pnl("acc-1", Decimal("-10000"), config)  # -2%
        assert result.warning_issued is True
        assert result.trade_allowed is True  # not halted yet

    def test_warning_sent_only_once(self):
        """Warning flag set only once per account per day."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        r1 = tracker.record_trade_pnl("acc-1", Decimal("-10000"), config)  # -2%
        assert r1.warning_issued is True
        r2 = tracker.record_trade_pnl("acc-1", Decimal("-1000"), config)  # -2.2%
        assert r2.warning_issued is False  # already sent

    def test_positive_pnl_no_warning(self):
        """Winning trade → no warning, no halt."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        result = tracker.record_trade_pnl("acc-1", Decimal("10000"), config)
        assert result.trade_allowed is True
        assert result.warning_issued is False
        assert result.daily_pnl == Decimal("10000")

    def test_mixed_pnl_cumulative(self):
        """Wins and losses tracked cumulatively."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("5000"), config)   # +1%
        tracker.record_trade_pnl("acc-1", Decimal("-10000"), config)  # net -1%
        result = tracker.record_trade_pnl("acc-1", Decimal("-3000"), config)  # net -1.6%
        assert result.daily_pnl == Decimal("-8000")
        assert result.trade_allowed is True

    def test_account_isolation(self):
        """Account A halted, account B unaffected."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        tracker.set_starting_capital("acc-2", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)  # -3% → halt
        assert tracker.is_account_halted("acc-1") is True
        assert tracker.is_account_halted("acc-2") is False
        result = tracker.record_trade_pnl("acc-2", Decimal("-5000"), config)
        assert result.trade_allowed is True

    def test_is_account_halted(self):
        """Halted account returns True."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        assert tracker.is_account_halted("acc-1") is False
        tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)
        assert tracker.is_account_halted("acc-1") is True

    def test_halted_account_blocks_new_trades(self):
        """After halt, check_daily_loss returns blocked."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)  # halt
        result = tracker.check_daily_loss("acc-1", config)
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_DAILY_LOSS_LIMIT

    def test_reset_daily(self):
        """Reset clears all P&L, halts, warnings."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)
        assert tracker.is_account_halted("acc-1") is True
        tracker.reset_daily()
        assert tracker.is_account_halted("acc-1") is False
        assert tracker.get_daily_pnl("acc-1") == Decimal("0")

    def test_get_daily_pnl(self):
        """Get current P&L for an account."""
        tracker = DailyPnLTracker()
        assert tracker.get_daily_pnl("acc-1") == Decimal("0")
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-5000"), config)
        assert tracker.get_daily_pnl("acc-1") == Decimal("-5000")

    def test_boundary_exactly_at_3pct(self):
        """Exactly at 3% loss → halted."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        result = tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_DAILY_LOSS_LIMIT

    def test_boundary_exactly_at_2pct(self):
        """Exactly at 2% loss → warning but NOT halted."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        result = tracker.record_trade_pnl("acc-1", Decimal("-10000"), config)
        assert result.warning_issued is True
        assert result.trade_allowed is True

    def test_boundary_just_below_3pct(self):
        """Just below 3% → allowed."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        result = tracker.record_trade_pnl("acc-1", Decimal("-14999"), config)
        assert result.trade_allowed is True

    def test_starting_capital_not_set(self):
        """No starting capital → check blocks trades."""
        tracker = DailyPnLTracker()
        config = _make_risk_config()
        result = tracker.check_daily_loss("acc-1", config)
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CAPITAL_UNAVAILABLE

    def test_get_all_account_status(self):
        """Dashboard-ready status dict with loss_pct and warning_sent."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        tracker.set_starting_capital("acc-2", Decimal("300000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)  # halt
        tracker.record_trade_pnl("acc-2", Decimal("-3000"), config)   # ok
        status = tracker.get_all_account_status()
        assert status["acc-1"]["halted"] is True
        assert status["acc-1"]["daily_pnl"] == Decimal("-15000")
        assert status["acc-1"]["loss_pct"] == pytest.approx(0.03)
        assert status["acc-2"]["halted"] is False
        assert status["acc-2"]["daily_pnl"] == Decimal("-3000")
        assert status["acc-2"]["loss_pct"] == pytest.approx(0.01)
        assert status["acc-2"]["warning_sent"] is False

    def test_custom_loss_limit(self):
        """Custom daily loss limit: 5%."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config(daily_loss_limit_pct=0.05)
        result = tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)  # -3%
        assert result.trade_allowed is True  # 3% < 5% limit
        result = tracker.record_trade_pnl("acc-1", Decimal("-10000"), config)  # -5%
        assert result.trade_allowed is False

    def test_record_pnl_after_halt_still_blocked(self):
        """Recording more losses on halted account keeps it blocked."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)  # halt
        assert tracker.is_account_halted("acc-1") is True
        result = tracker.record_trade_pnl("acc-1", Decimal("-5000"), config)
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_DAILY_LOSS_LIMIT
        assert result.daily_pnl == Decimal("-20000")

    def test_zero_starting_capital_blocks_trades(self):
        """Zero starting capital → trades blocked with CAPITAL_UNAVAILABLE."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("0"))
        config = _make_risk_config()
        result = tracker.check_daily_loss("acc-1", config)
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CAPITAL_UNAVAILABLE

    def test_negative_starting_capital_blocks_trades(self):
        """Negative starting capital → trades blocked with CAPITAL_UNAVAILABLE."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("-100000"))
        config = _make_risk_config()
        result = tracker.check_daily_loss("acc-1", config)
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CAPITAL_UNAVAILABLE

    def test_halted_account_stays_halted_after_positive_pnl(self):
        """Halted account remains halted even if winning trades bring P&L positive."""
        tracker = DailyPnLTracker()
        tracker.set_starting_capital("acc-1", Decimal("500000"))
        config = _make_risk_config()
        tracker.record_trade_pnl("acc-1", Decimal("-15000"), config)  # -3% → halt
        assert tracker.is_account_halted("acc-1") is True
        # Existing position hits TP, bringing cumulative P&L positive
        result = tracker.record_trade_pnl("acc-1", Decimal("20000"), config)
        assert result.trade_allowed is False  # MUST stay halted
        assert result.block_reason == BLOCK_DAILY_LOSS_LIMIT
        assert result.daily_pnl == Decimal("5000")  # net positive but still halted


# ---------------------------------------------------------------------------
# Task 5 Tests: RiskManager daily loss integration
# ---------------------------------------------------------------------------

class TestRiskManagerDailyLossIntegration:
    def test_risk_manager_has_tracker(self):
        rm = RiskManager()
        assert isinstance(rm.daily_pnl_tracker, DailyPnLTracker)

    def test_check_daily_loss_limit_delegates(self):
        rm = RiskManager()
        rm.daily_pnl_tracker.set_starting_capital("acc-1", Decimal("500000"))
        rm.daily_pnl_tracker.record_trade_pnl("acc-1", Decimal("-15000"), rm.config)
        result = rm.check_daily_loss_limit("acc-1")
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_DAILY_LOSS_LIMIT

    def test_check_daily_loss_limit_allowed(self):
        rm = RiskManager()
        rm.daily_pnl_tracker.set_starting_capital("acc-1", Decimal("500000"))
        result = rm.check_daily_loss_limit("acc-1")
        assert result.trade_allowed is True


# ---------------------------------------------------------------------------
# Task 6 Tests: Audit daily loss events
# ---------------------------------------------------------------------------

class TestAuditDailyLossEvent:
    @pytest.mark.asyncio
    async def test_audit_daily_loss_limit_reached(self):
        result = DailyLossResult(
            account_id="acc-1",
            daily_pnl=Decimal("-15000"),
            starting_capital=Decimal("500000"),
            loss_pct=0.03,
            limit_pct=0.03,
            trade_allowed=False,
            block_reason=BLOCK_DAILY_LOSS_LIMIT,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_daily_loss_event(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "DAILY_LOSS_LIMIT_REACHED"
            assert call_kwargs["account_id"] == "acc-1"
            assert call_kwargs["trade_executed"] is False

    @pytest.mark.asyncio
    async def test_audit_daily_loss_warning(self):
        result = DailyLossResult(
            account_id="acc-1",
            daily_pnl=Decimal("-10000"),
            starting_capital=Decimal("500000"),
            loss_pct=0.02,
            limit_pct=0.03,
            trade_allowed=True,
            warning_issued=True,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_daily_loss_event(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == DAILY_LOSS_WARNING

    @pytest.mark.asyncio
    async def test_audit_daily_loss_failure_swallowed(self):
        result = DailyLossResult(
            account_id="acc-1",
            trade_allowed=False,
            block_reason=BLOCK_DAILY_LOSS_LIMIT,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
            side_effect=RuntimeError("DB down"),
        ):
            # Should not raise
            await audit_daily_loss_event(result)


# ===========================================================================
# Story 4.3: Per-Stock Allocation Limit (20% Max)
# ===========================================================================


# ---------------------------------------------------------------------------
# Task 1 Tests: SymbolAllocationResult frozen dataclass
# ---------------------------------------------------------------------------

class TestSymbolAllocationResult:
    def test_default_values(self):
        """All fields have sensible defaults."""
        result = SymbolAllocationResult()
        assert result.symbol == ""
        assert result.account_id == ""
        assert result.allowed is True
        assert result.original_quantity == 0
        assert result.adjusted_quantity == 0
        assert result.new_position_value == Decimal("0")
        assert result.current_exposure == Decimal("0")
        assert result.total_exposure == Decimal("0")
        assert result.max_allowed_exposure == Decimal("0")
        assert result.capital == Decimal("0")
        assert result.allocation_pct == 0.0
        assert result.limit_pct == DEFAULT_MAX_SYMBOL_ALLOCATION_PCT
        assert result.sized_down is False
        assert result.block_reason == ""

    def test_frozen(self):
        """Dataclass is immutable."""
        result = SymbolAllocationResult()
        with pytest.raises(AttributeError):
            result.allowed = False  # type: ignore[misc]

    def test_custom_values(self):
        """Can create with custom field values."""
        result = SymbolAllocationResult(
            symbol="SBIN",
            account_id="acc-1",
            allowed=False,
            original_quantity=100,
            adjusted_quantity=50,
            new_position_value=Decimal("50000"),
            current_exposure=Decimal("60000"),
            total_exposure=Decimal("110000"),
            max_allowed_exposure=Decimal("100000"),
            capital=Decimal("500000"),
            allocation_pct=0.22,
            limit_pct=0.20,
            sized_down=True,
            block_reason="",
        )
        assert result.symbol == "SBIN"
        assert result.adjusted_quantity == 50
        assert result.sized_down is True


# ---------------------------------------------------------------------------
# Task 2 Tests: Enhanced check_symbol_allocation()
# ---------------------------------------------------------------------------

class TestEnhancedCheckSymbolAllocation:
    def test_within_limit_returns_result(self):
        """Full quantity allowed when well within limit."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        assert isinstance(result, SymbolAllocationResult)
        assert result.allowed is True
        assert result.adjusted_quantity == 100
        assert result.original_quantity == 100
        assert result.sized_down is False
        assert result.block_reason == ""
        assert result.new_position_value == Decimal("50000")
        assert result.total_exposure == Decimal("50000")
        assert result.max_allowed_exposure == Decimal("100000")

    def test_exactly_at_limit_allowed(self):
        """Exactly at 20% limit → allowed."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("1000"),
            original_quantity=100,
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        # 100 * 1000 = 100000 = 20% of 500000
        assert result.allowed is True
        assert result.adjusted_quantity == 100
        assert result.sized_down is False

    def test_exceeds_limit_sized_down(self):
        """Exceeds limit but can be sized down."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=250,  # 250 * 500 = 125000 > 100000
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        assert result.allowed is True
        assert result.sized_down is True
        assert result.adjusted_quantity == 200  # 100000 / 500 = 200
        assert result.original_quantity == 250
        assert result.block_reason == ""

    def test_exceeds_limit_with_existing_exposure_sized_down(self):
        """Existing exposure + new exceeds limit, sized down to fit."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,  # 100 * 500 = 50000
            current_exposure=Decimal("60000"),  # 60000 + 50000 = 110000 > 100000
            capital=Decimal("500000"),
        )
        assert result.allowed is True
        assert result.sized_down is True
        # Remaining room: 100000 - 60000 = 40000, 40000 / 500 = 80
        assert result.adjusted_quantity == 80

    def test_no_room_at_all_blocked(self):
        """Current exposure already at limit → blocked."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("100000"),  # Already at 20%
            capital=Decimal("500000"),
        )
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_ALLOCATION
        assert result.adjusted_quantity == 0
        assert result.sized_down is False

    def test_size_down_to_exactly_one_share(self):
        """Size down results in exactly 1 share — still allowed."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("99500"),  # Room: 100000 - 99500 = 500 = 1 share
            capital=Decimal("500000"),
        )
        assert result.allowed is True
        assert result.sized_down is True
        assert result.adjusted_quantity == 1

    def test_less_than_one_share_room_blocked(self):
        """Remaining room is less than 1 share → blocked."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("99800"),  # Room: 200, 200/500 = 0 shares
            capital=Decimal("500000"),
        )
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_ALLOCATION
        assert result.adjusted_quantity == 0

    def test_custom_allocation_limit_30pct(self):
        """Custom 30% allocation limit."""
        config = _make_risk_config(max_symbol_allocation_pct=0.30)
        rm = RiskManager(config)
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=280,  # 280 * 500 = 140000 < 150000 (30%)
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        assert result.allowed is True
        assert result.adjusted_quantity == 280
        assert result.sized_down is False

    def test_allocation_pct_calculated(self):
        """allocation_pct reflects total_exposure / capital."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,  # 50000
            current_exposure=Decimal("30000"),  # total = 80000
            capital=Decimal("500000"),
        )
        assert result.allowed is True
        # allocation_pct = 80000 / 500000 = 0.16
        assert result.allocation_pct == pytest.approx(0.16)

    def test_high_price_stock(self):
        """High-price stock (e.g., MRF) sized down properly."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="MRF",
            account_id="acc-1",
            entry_price=Decimal("120000"),
            original_quantity=2,  # 2 * 120000 = 240000 > 100000
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        # Room = 100000, 100000 / 120000 = 0 shares (int truncation)
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_ALLOCATION

    def test_high_price_stock_fits(self):
        """High-price stock that fits within allocation."""
        config = _make_risk_config(max_symbol_allocation_pct=0.30)
        rm = RiskManager(config)
        result = rm.check_symbol_allocation(
            symbol="MRF",
            account_id="acc-1",
            entry_price=Decimal("120000"),
            original_quantity=1,  # 1 * 120000 = 120000 < 150000 (30%)
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        assert result.allowed is True
        assert result.adjusted_quantity == 1

    def test_zero_capital_blocked(self):
        """Zero capital → blocked."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("0"),
            capital=Decimal("0"),
        )
        assert result.allowed is False
        assert result.block_reason == BLOCK_CAPITAL_UNAVAILABLE

    def test_zero_quantity_blocked(self):
        """Zero original quantity → blocked."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=0,
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_ALLOCATION

    def test_result_fields_populated(self):
        """All result fields populated correctly."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("20000"),
            capital=Decimal("500000"),
        )
        assert result.symbol == "SBIN"
        assert result.account_id == "acc-1"
        assert result.capital == Decimal("500000")
        assert result.current_exposure == Decimal("20000")
        assert result.limit_pct == 0.20

    def test_zero_entry_price_blocked(self):
        """Zero entry price → blocked."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("0"),
            original_quantity=100,
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_ALLOCATION

    def test_negative_entry_price_blocked(self):
        """Negative entry price → blocked."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("-500"),
            original_quantity=100,
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
        )
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_ALLOCATION

    def test_blocked_result_shows_requested_position_value(self):
        """Blocked result's new_position_value shows what was requested (for audit)."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("100000"),  # already at limit
            capital=Decimal("500000"),
        )
        assert result.allowed is False
        # new_position_value reflects the requested trade, not the adjusted (0)
        assert result.new_position_value == Decimal("50000")
        assert result.adjusted_quantity == 0

    def test_negative_current_exposure_clamped_to_zero(self):
        """Negative current_exposure is clamped to zero to prevent bypass."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=250,  # 250 * 500 = 125000 > 100000
            current_exposure=Decimal("-50000"),  # Should be clamped to 0
            capital=Decimal("500000"),
        )
        # Without clamp: remaining_room = 100000 - (-50000) = 150000 → 300 shares
        # With clamp: remaining_room = 100000 - 0 = 100000 → 200 shares (sized down)
        assert result.allowed is True
        assert result.sized_down is True
        assert result.adjusted_quantity == 200
        assert result.current_exposure == Decimal("0")


# ---------------------------------------------------------------------------
# Task 3 Tests: Per-account config support
# ---------------------------------------------------------------------------

class TestAllocationPerAccountConfig:
    def test_override_config_parameter(self):
        """Caller-provided config overrides manager default."""
        rm = RiskManager()  # default 20%
        override_config = _make_risk_config(max_symbol_allocation_pct=0.10)
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=120,  # 120 * 500 = 60000 > 50000 (10%)
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
            config=override_config,
        )
        assert result.allowed is True
        assert result.sized_down is True
        assert result.adjusted_quantity == 100  # 50000 / 500 = 100
        assert result.limit_pct == 0.10

    def test_none_config_uses_manager_default(self):
        """config=None falls back to self.config."""
        rm = RiskManager()
        result = rm.check_symbol_allocation(
            symbol="SBIN",
            account_id="acc-1",
            entry_price=Decimal("500"),
            original_quantity=100,
            current_exposure=Decimal("0"),
            capital=Decimal("500000"),
            config=None,
        )
        assert result.allowed is True
        assert result.limit_pct == DEFAULT_MAX_SYMBOL_ALLOCATION_PCT

    def test_account_isolation_different_limits(self):
        """Two accounts with different allocation limits are independent."""
        rm = RiskManager()
        config_a = _make_risk_config(max_symbol_allocation_pct=0.10)
        config_b = _make_risk_config(max_symbol_allocation_pct=0.30)

        result_a = rm.check_symbol_allocation(
            symbol="SBIN", account_id="acc-a",
            entry_price=Decimal("500"), original_quantity=120,
            current_exposure=Decimal("0"), capital=Decimal("500000"),
            config=config_a,
        )
        result_b = rm.check_symbol_allocation(
            symbol="SBIN", account_id="acc-b",
            entry_price=Decimal("500"), original_quantity=120,
            current_exposure=Decimal("0"), capital=Decimal("500000"),
            config=config_b,
        )
        # Account A: 10% limit → 50000 max, 60000 requested → sized down to 100
        assert result_a.sized_down is True
        assert result_a.adjusted_quantity == 100
        # Account B: 30% limit → 150000 max, 60000 requested → full quantity
        assert result_b.sized_down is False
        assert result_b.adjusted_quantity == 120


# ---------------------------------------------------------------------------
# Task 4 Tests: Audit symbol allocation events
# ---------------------------------------------------------------------------

class TestAuditSymbolAllocationEvent:
    @pytest.mark.asyncio
    async def test_audit_blocked_trade(self):
        """Blocked allocation logs SYMBOL_ALLOCATION_BLOCKED event."""
        result = SymbolAllocationResult(
            symbol="SBIN",
            account_id="acc-1",
            allowed=False,
            original_quantity=100,
            adjusted_quantity=0,
            new_position_value=Decimal("50000"),
            current_exposure=Decimal("100000"),
            total_exposure=Decimal("150000"),
            max_allowed_exposure=Decimal("100000"),
            capital=Decimal("500000"),
            allocation_pct=0.30,
            limit_pct=0.20,
            block_reason=BLOCK_MAX_ALLOCATION,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_symbol_allocation_event(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "SYMBOL_ALLOCATION_BLOCKED"
            assert call_kwargs["symbol"] == "SBIN"
            assert call_kwargs["account_id"] == "acc-1"
            assert call_kwargs["trade_executed"] is False

    @pytest.mark.asyncio
    async def test_audit_sized_down_trade(self):
        """Sized-down allocation logs SYMBOL_ALLOCATION_SIZED_DOWN event."""
        result = SymbolAllocationResult(
            symbol="SBIN",
            account_id="acc-1",
            allowed=True,
            original_quantity=250,
            adjusted_quantity=200,
            sized_down=True,
            new_position_value=Decimal("125000"),
            current_exposure=Decimal("0"),
            total_exposure=Decimal("100000"),
            max_allowed_exposure=Decimal("100000"),
            capital=Decimal("500000"),
            allocation_pct=0.20,
            limit_pct=0.20,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_symbol_allocation_event(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "SYMBOL_ALLOCATION_SIZED_DOWN"
            assert call_kwargs["trade_executed"] is True

    @pytest.mark.asyncio
    async def test_audit_passthrough_no_event(self):
        """Allowed trade without size-down does NOT generate audit event."""
        result = SymbolAllocationResult(
            symbol="SBIN",
            account_id="acc-1",
            allowed=True,
            sized_down=False,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_symbol_allocation_event(result)
            mock_audit.assert_not_called()

    @pytest.mark.asyncio
    async def test_audit_failure_swallowed(self):
        """Audit failure does not crash."""
        result = SymbolAllocationResult(
            symbol="SBIN",
            account_id="acc-1",
            allowed=False,
            block_reason=BLOCK_MAX_ALLOCATION,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
            side_effect=RuntimeError("DB down"),
        ):
            # Should not raise
            await audit_symbol_allocation_event(result)


# ===========================================================================
# Story 4.4: Max Open Positions Limit (3 Concurrent)
# ===========================================================================


# ---------------------------------------------------------------------------
# Task 1 Tests: OpenPositionsResult frozen dataclass
# ---------------------------------------------------------------------------

class TestOpenPositionsResult:
    def test_default_values(self):
        """All fields have sensible defaults."""
        result = OpenPositionsResult()
        assert result.account_id == ""
        assert result.allowed is True
        assert result.current_open_count == 0
        assert result.max_allowed == DEFAULT_MAX_OPEN_POSITIONS
        assert result.block_reason == ""

    def test_frozen(self):
        """Dataclass is immutable."""
        result = OpenPositionsResult()
        with pytest.raises(AttributeError):
            result.allowed = False  # type: ignore[misc]

    def test_custom_values(self):
        """Can create with custom field values."""
        result = OpenPositionsResult(
            account_id="acc-1",
            allowed=False,
            current_open_count=3,
            max_allowed=3,
            block_reason=BLOCK_MAX_POSITIONS,
        )
        assert result.account_id == "acc-1"
        assert result.allowed is False
        assert result.current_open_count == 3
        assert result.max_allowed == 3
        assert result.block_reason == BLOCK_MAX_POSITIONS


# ---------------------------------------------------------------------------
# Task 2 Tests: Enhanced check_open_positions()
# ---------------------------------------------------------------------------

class TestEnhancedCheckOpenPositions:
    def test_allowed_returns_result(self):
        """Allowed trade returns OpenPositionsResult with correct fields."""
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=1, account_id="acc-1")
        assert isinstance(result, OpenPositionsResult)
        assert result.allowed is True
        assert result.account_id == "acc-1"
        assert result.current_open_count == 1
        assert result.max_allowed == 3
        assert result.block_reason == ""

    def test_blocked_at_limit(self):
        """Blocked when current_open_count == max_open_positions."""
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=3, account_id="acc-1")
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_POSITIONS
        assert result.current_open_count == 3
        assert result.max_allowed == 3

    def test_blocked_above_limit(self):
        """Blocked when current_open_count > max_open_positions."""
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=5, account_id="acc-1")
        assert result.allowed is False
        assert result.block_reason == BLOCK_MAX_POSITIONS

    def test_per_account_config_override(self):
        """Caller-provided config overrides manager default."""
        rm = RiskManager()  # default max=3
        override_config = _make_risk_config(max_open_positions=5)
        result = rm.check_open_positions(
            current_open_count=4, account_id="acc-1", config=override_config,
        )
        assert result.allowed is True
        assert result.max_allowed == 5

    def test_none_config_uses_manager_default(self):
        """config=None falls back to self.config."""
        rm = RiskManager()
        result = rm.check_open_positions(
            current_open_count=2, account_id="acc-1", config=None,
        )
        assert result.allowed is True
        assert result.max_allowed == DEFAULT_MAX_OPEN_POSITIONS

    def test_account_isolation(self):
        """Two accounts checked independently."""
        rm = RiskManager()
        config_a = _make_risk_config(max_open_positions=2)
        config_b = _make_risk_config(max_open_positions=5)

        result_a = rm.check_open_positions(
            current_open_count=2, account_id="acc-a", config=config_a,
        )
        result_b = rm.check_open_positions(
            current_open_count=2, account_id="acc-b", config=config_b,
        )
        assert result_a.allowed is False  # 2 >= 2
        assert result_b.allowed is True   # 2 < 5

    def test_negative_count_clamped_to_zero(self):
        """Negative current_open_count is clamped to 0."""
        rm = RiskManager()
        result = rm.check_open_positions(current_open_count=-1, account_id="acc-1")
        assert result.allowed is True
        assert result.current_open_count == 0

    def test_max_open_positions_boundary_one(self):
        """Boundary: max_open_positions=1 (DB minimum) allows 0, blocks 1."""
        config = _make_risk_config(max_open_positions=1)
        rm = RiskManager(config)
        result_zero = rm.check_open_positions(current_open_count=0, account_id="acc-1")
        assert result_zero.allowed is True
        assert result_zero.max_allowed == 1
        result_one = rm.check_open_positions(current_open_count=1, account_id="acc-1")
        assert result_one.allowed is False
        assert result_one.block_reason == BLOCK_MAX_POSITIONS


# ---------------------------------------------------------------------------
# Task 3 Tests: Audit position limit events
# ---------------------------------------------------------------------------

class TestAuditPositionLimitEvent:
    @pytest.mark.asyncio
    async def test_audit_blocked_trade(self):
        """Blocked position logs POSITION_LIMIT_BLOCKED event."""
        result = OpenPositionsResult(
            account_id="acc-1",
            allowed=False,
            current_open_count=3,
            max_allowed=3,
            block_reason=BLOCK_MAX_POSITIONS,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_position_limit_event(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "POSITION_LIMIT_BLOCKED"
            assert call_kwargs["account_id"] == "acc-1"
            assert call_kwargs["trade_executed"] is False
            assert call_kwargs["all_dimension_scores"] == {
                "current_open_count": 3,
                "max_allowed": 3,
            }

    @pytest.mark.asyncio
    async def test_audit_passthrough_no_event(self):
        """Allowed trade does NOT generate audit event."""
        result = OpenPositionsResult(
            account_id="acc-1",
            allowed=True,
            current_open_count=1,
            max_allowed=3,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
        ) as mock_audit:
            await audit_position_limit_event(result)
            mock_audit.assert_not_called()

    @pytest.mark.asyncio
    async def test_audit_failure_swallowed(self):
        """Audit failure does not crash."""
        result = OpenPositionsResult(
            account_id="acc-1",
            allowed=False,
            block_reason=BLOCK_MAX_POSITIONS,
        )
        with patch(
            "backend.utils.audit.audit_trade_decision",
            new_callable=AsyncMock,
            side_effect=RuntimeError("DB down"),
        ):
            # Should not raise
            await audit_position_limit_event(result)


# ---------------------------------------------------------------------------
# Story 5.3: Event-Based Position Size Reduction Tests
# ---------------------------------------------------------------------------

class TestEventPositionSizeReduction:
    """Test event_position_size_multiplier integration with calculate_position_size()."""

    def setup_method(self):
        self.rm = RiskManager()

    def _base_args(self, modifier: float = 1.0) -> dict:
        """Common args for calculate_position_size()."""
        return {
            "account_id": "acc-1",
            "symbol": "RELIANCE",
            "entry_price": Decimal("100"),
            "sl_price": Decimal("99"),
            "capital": Decimal("500000"),
            "confidence_result": _make_confidence_result(position_size_modifier=modifier),
        }

    def test_no_event_multiplier_unchanged(self):
        """Without event multiplier, quantity is unchanged (AC #6)."""
        result = self.rm.calculate_position_size(**self._base_args())
        # Risk = 500000 * 0.01 = 5000, SL = 1, qty = 5000 * 1.0 = 5000
        assert result.quantity == 5000
        assert result.trade_allowed is True
        assert result.event_position_size_multiplier is None

    def test_event_multiplier_reduces_quantity(self):
        """Event multiplier 0.50 halves quantity (AC #1)."""
        result = self.rm.calculate_position_size(
            **self._base_args(), event_position_size_multiplier=0.50,
        )
        # qty = 5000 * 1.0 (conf) * 0.50 (event) = 2500
        assert result.quantity == 2500
        assert result.trade_allowed is True
        assert result.event_position_size_multiplier == 0.50

    def test_event_multiplier_070(self):
        """Event multiplier 0.70 (FO_EXPIRY) reduces by 30%."""
        result = self.rm.calculate_position_size(
            **self._base_args(), event_position_size_multiplier=0.70,
        )
        # qty = 5000 * 0.70 = 3500
        assert result.quantity == 3500
        assert result.trade_allowed is True

    def test_event_multiplier_compounds_with_confidence(self):
        """Event multiplier compounds with confidence modifier (AC #7)."""
        result = self.rm.calculate_position_size(
            **self._base_args(modifier=1.2),  # HIGH confidence bonus
            event_position_size_multiplier=0.50,
        )
        # base = 5000, conf mod = 1.2 → 6000, event = 0.50 → 3000
        assert result.quantity == 3000
        assert result.trade_allowed is True

    def test_event_multiplier_zero_blocks_trade(self):
        """Zero event multiplier blocks trade (AC #3)."""
        result = self.rm.calculate_position_size(
            **self._base_args(), event_position_size_multiplier=0.0,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_EVENT_POSITION_SIZE_ZERO
        assert result.event_position_size_multiplier == 0.0

    def test_event_multiplier_below_minimum_blocks(self):
        """Quantity < 1 after event reduction blocks trade (AC #4)."""
        # Use very small capital so base qty is small
        result = self.rm.calculate_position_size(
            account_id="acc-1",
            symbol="RELIANCE",
            entry_price=Decimal("100"),
            sl_price=Decimal("99"),
            capital=Decimal("100"),  # Risk = 1, qty = 1
            confidence_result=_make_confidence_result(),
            event_position_size_multiplier=0.50,
        )
        # base = 1, conf = 1.0, event = 0.50 → int(1*0.5) = 0
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_EVENT_SIZE_BELOW_MINIMUM

    def test_event_multiplier_1_no_change(self):
        """Multiplier 1.0 has no effect (AC #6)."""
        result = self.rm.calculate_position_size(
            **self._base_args(), event_position_size_multiplier=1.0,
        )
        assert result.quantity == 5000
        assert result.trade_allowed is True
        assert result.event_position_size_multiplier == 1.0

    def test_event_multiplier_in_result(self):
        """event_position_size_multiplier is present in PositionSizeResult."""
        result = self.rm.calculate_position_size(
            **self._base_args(), event_position_size_multiplier=0.80,
        )
        assert result.event_position_size_multiplier == 0.80

    def test_confidence_blocked_still_blocks(self):
        """Confidence-blocked trade stays blocked even with event multiplier."""
        result = self.rm.calculate_position_size(
            account_id="acc-1",
            symbol="RELIANCE",
            entry_price=Decimal("100"),
            sl_price=Decimal("99"),
            capital=Decimal("500000"),
            confidence_result=_make_confidence_result(
                trade_allowed=False, block_reason="CONFIDENCE_TOO_LOW",
                position_size_modifier=0.0,
            ),
            event_position_size_multiplier=0.50,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CONFIDENCE_BLOCKED
        assert result.event_position_size_multiplier == 0.50

    def test_event_multiplier_negative_clamped(self):
        """Negative event multiplier is clamped to 0.0 and blocks trade."""
        result = self.rm.calculate_position_size(
            **self._base_args(), event_position_size_multiplier=-0.5,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_EVENT_POSITION_SIZE_ZERO
        assert result.event_position_size_multiplier == 0.0

    def test_event_multiplier_above_1_clamped(self):
        """Multiplier > 1.0 is clamped to 1.0 (no increase allowed)."""
        result = self.rm.calculate_position_size(
            **self._base_args(), event_position_size_multiplier=1.5,
        )
        # Clamped to 1.0, so quantity unchanged: 5000
        assert result.quantity == 5000
        assert result.trade_allowed is True
        assert result.event_position_size_multiplier == 1.0

    def test_capital_blocked_propagates_event_multiplier(self):
        """BLOCK_CAPITAL_UNAVAILABLE still reports event multiplier."""
        result = self.rm.calculate_position_size(
            account_id="acc-1",
            symbol="RELIANCE",
            entry_price=Decimal("100"),
            sl_price=Decimal("99"),
            capital=Decimal("0"),
            confidence_result=_make_confidence_result(),
            event_position_size_multiplier=0.50,
        )
        assert result.trade_allowed is False
        assert result.block_reason == BLOCK_CAPITAL_UNAVAILABLE
        assert result.event_position_size_multiplier == 0.50

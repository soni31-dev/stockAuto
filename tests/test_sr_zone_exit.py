"""Tests for S/R Zone Exit (Story 10.5).

Covers: SRZoneConfig, _check_sr_zone integration with ExitPriorityChecker
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.exit_manager import (
    EXIT_REASON_SR_ZONE,
    EXIT_REASON_STOP_LOSS,
    ExitPriorityChecker,
    ExitPriorityConfig,
)


def _import_sr_zone_config():
    from backend.core.exit_manager import (
        SRZoneConfig,
        _SR_ZONE_DB_PARAM_MAP,
        _DEFAULT_SR_ZONE_TOLERANCE_PCT,
    )
    return (
        SRZoneConfig,
        _SR_ZONE_DB_PARAM_MAP,
        _DEFAULT_SR_ZONE_TOLERANCE_PCT,
    )


# ===========================================================================
# 6.1 — SRZoneConfig tests
# ===========================================================================


class TestSRZoneConfig:
    """Config tests: defaults, from_database, partial, error, frozen."""

    def test_defaults(self):
        """defaults() returns expected tolerance value."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        cfg = SRZoneConfig.defaults()
        assert cfg.tolerance_pct == 0.003

    def test_module_level_defaults(self):
        """Module-level default constant matches dataclass default."""
        (SRZoneConfig, _, default_tol) = _import_sr_zone_config()
        assert default_tol == 0.003

    def test_db_param_map_keys(self):
        """DB param map has expected keys."""
        (_, db_map, __) = _import_sr_zone_config()
        assert "exit_sr_zone_tolerance_pct" in db_map

    def test_frozen_immutability(self):
        """Config is frozen — cannot assign attributes."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        cfg = SRZoneConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.tolerance_pct = 0.01  # type: ignore[misc]

    def test_from_database_full(self):
        """from_database loads tolerance from DB rows."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        rows = [
            SimpleNamespace(parameter_name="exit_sr_zone_tolerance_pct", parameter_value="0.005"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = SRZoneConfig.from_database(session)
        assert cfg.tolerance_pct == 0.005

    def test_from_database_empty_result(self):
        """from_database with no rows returns defaults."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = SRZoneConfig.from_database(session)
        assert cfg.tolerance_pct == 0.003

    def test_from_database_error_fallback(self):
        """from_database falls back to defaults on DB error."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = SRZoneConfig.from_database(session)
        assert cfg.tolerance_pct == 0.003

    def test_from_database_invalid_value(self):
        """from_database handles invalid param values gracefully."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        rows = [
            SimpleNamespace(parameter_name="exit_sr_zone_tolerance_pct", parameter_value="not_a_number"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = SRZoneConfig.from_database(session)
        assert cfg.tolerance_pct == 0.003  # falls back to default


# ===========================================================================
# 6.2 — Price exactly at S/R level (distance=0)
# ===========================================================================


class TestPriceExactlyAtSR:
    """Price exactly at S/R level → exit triggered (AC #1, #2)."""

    def test_price_at_sr_level(self):
        """Price = S/R level → distance=0 → exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1060"),
            "sr_levels": [Decimal("1060")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE
        assert result.exit_priority == 3


# ===========================================================================
# 6.3 — Price just within tolerance (0.29%)
# ===========================================================================


class TestPriceJustWithinTolerance:
    """Price within 0.29% of S/R → exit triggered."""

    def test_within_tolerance(self):
        """0.29% < 0.3% → exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        # S/R at 1000, price at 1002.9 → 0.29% distance
        market_data = {
            "current_price": Decimal("1002.9"),
            "sr_levels": [Decimal("1000")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE


# ===========================================================================
# 6.4 — Price just outside tolerance (0.31%)
# ===========================================================================


class TestPriceJustOutsideTolerance:
    """Price at 0.31% of S/R → no exit."""

    def test_outside_tolerance(self):
        """0.31% > 0.3% → no exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        # S/R at 1000, price at 1003.1 → 0.31% distance
        market_data = {
            "current_price": Decimal("1003.1"),
            "sr_levels": [Decimal("1000")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_SR_ZONE


# ===========================================================================
# 6.5 — Price exactly at tolerance boundary (0.3%)
# ===========================================================================


class TestPriceAtBoundary:
    """Price at exactly 0.3% of S/R → exit (inclusive <=)."""

    def test_at_boundary(self):
        """Exactly 0.3% → exit triggered."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        # S/R at 1000, price at 1003 → exactly 0.3%
        market_data = {
            "current_price": Decimal("1003"),
            "sr_levels": [Decimal("1000")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE


# ===========================================================================
# 6.6 — Multiple S/R levels: first match triggers
# ===========================================================================


class TestMultipleSRLevels:
    """Multiple S/R levels: first match triggers, details include level."""

    def test_first_match_triggers(self):
        """Two levels — first within tolerance triggers exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1060"),
            "sr_levels": [
                Decimal("1060"),     # Within tolerance (0%)
                Decimal("1020"),     # Out of range
                Decimal("980"),      # Out of range
            ],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE
        assert "1060" in result.details


# ===========================================================================
# 6.7 — No sr_levels
# ===========================================================================


class TestNoSRLevels:
    """No sr_levels in market_data → graceful skip (AC #6)."""

    def test_no_sr_levels_key(self):
        """Missing sr_levels → no exit from S/R zone."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {"current_price": Decimal("1060")}
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_SR_ZONE

    def test_empty_sr_levels(self):
        """Empty sr_levels list → no exit from S/R zone."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1060"),
            "sr_levels": [],
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_SR_ZONE

    def test_sr_levels_none(self):
        """sr_levels=None → no exit from S/R zone."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1060"),
            "sr_levels": None,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_SR_ZONE


# ===========================================================================
# 6.8 — No current_price
# ===========================================================================


class TestNoCurrentPriceSR:
    """No current_price → graceful skip (AC #7)."""

    def test_no_current_price(self):
        """Missing current_price → no exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=None,
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "sr_levels": [Decimal("1060")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is False


# ===========================================================================
# 6.9 — Short-circuit: SL triggers at P1, S/R at P3 not evaluated
# ===========================================================================


class TestShortCircuitSLBeforeSR:
    """SL triggers at P1, S/R at P3 not evaluated (AC #8)."""

    def test_sl_preempts_sr(self):
        """SL hit → exit at P1, S/R not evaluated."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("990"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        # Price at SL AND near S/R → SL takes priority
        market_data = {
            "current_price": Decimal("980"),
            "sr_levels": [Decimal("980")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_priority == 1
        assert result.checks_performed == 1


# ===========================================================================
# 6.10 — Details string includes S/R level, current price, distance pct
# ===========================================================================


class TestDetailsStringSR:
    """Details include S/R level, current price, distance (AC #9)."""

    def test_details_content(self):
        """Details mention S/R level, distance percentage."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1001"),
            "sr_levels": [Decimal("1000")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert "1000" in result.details  # S/R level
        assert "1001" in result.details  # current price


# ===========================================================================
# 6.11 — Custom config tolerance
# ===========================================================================


class TestCustomTolerance:
    """Custom tolerance (0.5%) works correctly."""

    def test_custom_tolerance(self):
        """0.5% tolerance: 0.45% distance → exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        cfg = SRZoneConfig(tolerance_pct=0.005)
        checker = ExitPriorityChecker(sr_zone_config=cfg)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        # S/R at 1000, price at 1004.5 → 0.45% distance (within 0.5%)
        market_data = {
            "current_price": Decimal("1004.5"),
            "sr_levels": [Decimal("1000")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE


# ===========================================================================
# 6.12 — Decimal precision: realistic price values
# ===========================================================================


class TestDecimalPrecision:
    """Decimal precision with realistic Indian stock prices."""

    def test_realistic_price(self):
        """Realistic price: ₹1523.45 near S/R ₹1520 → 0.227% → exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="RELIANCE", account_id="acc-1", sl_price=Decimal("1500"),
            direction="LONG", entry_price=Decimal("1510"), timeframe="15m",
        )
        market_data = {
            "current_price": Decimal("1523.45"),
            "sr_levels": [Decimal("1520")],
        }
        result = checker.evaluate(pos, market_data)
        # distance = |1523.45 - 1520| / 1520 = 3.45/1520 = 0.00227 = 0.227%
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE


# ===========================================================================
# 6.13 — Integration: full evaluate() pipeline returns exit_priority=3
# ===========================================================================


class TestIntegrationPipelineSR:
    """S/R zone within full pipeline returns correct priority."""

    def test_evaluate_returns_priority_3(self):
        """Full pipeline: S/R zone exit returns exit_priority=3, checks_performed=3."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="INFY", account_id="acc-42", sl_price=Decimal("1400"),
            direction="LONG", entry_price=Decimal("1450"), timeframe="15m",
        )
        market_data = {
            "current_price": Decimal("1500"),
            "sr_levels": [Decimal("1500")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE
        assert result.exit_priority == 3
        assert result.checks_performed == 3
        assert result.symbol == "INFY"
        assert result.account_id == "acc-42"


# ===========================================================================
# 6.14 — S/R level of 0 or negative: skip level
# ===========================================================================


class TestInvalidSRLevels:
    """S/R level of 0 or negative: skip level, avoid division by zero."""

    def test_zero_sr_level_skipped(self):
        """S/R level=0 skipped, next valid level checked."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1060"),
            "sr_levels": [Decimal("0"), Decimal("-100"), Decimal("1060")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE
        assert "1060" in result.details

    def test_short_position_triggers_sr(self):
        """SHORT position near S/R level also triggers exit (direction-agnostic)."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("1020"),
            direction="SHORT", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("981"),
            "sr_levels": [Decimal("980")],
        }
        result = checker.evaluate(pos, market_data)
        # distance = |981-980|/980 = 0.00102 = 0.102% < 0.3%
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_SR_ZONE

    def test_all_invalid_levels(self):
        """All S/R levels invalid (0 or negative) → no exit."""
        SRZoneConfig, *_ = _import_sr_zone_config()
        checker = ExitPriorityChecker(
            sr_zone_config=SRZoneConfig.defaults(),
        )
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5m",
        )
        market_data = {
            "current_price": Decimal("1060"),
            "sr_levels": [Decimal("0"), Decimal("-50")],
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_SR_ZONE

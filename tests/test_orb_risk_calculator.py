"""Tests for ORBRiskCalculator — Story 11.3.

Tests ORB risk management: SL at opposite end of range,
target = range projected from breakout price.
"""

from datetime import date, datetime, time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.orb_detector import ORBRangeData
from backend.core.orb_risk_calculator import ORBRiskCalculator, ORBRiskConfig, ORBRiskResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_orb_range(
    symbol: str = "RELIANCE",
    orb_high: float = 2550.0,
    orb_low: float = 2530.0,
    is_valid: bool = True,
) -> ORBRangeData:
    td = date(2026, 3, 13)
    return ORBRangeData(
        symbol=symbol,
        trade_date=td,
        orb_high=Decimal(str(orb_high)),
        orb_low=Decimal(str(orb_low)),
        range_pct=Decimal("0.79"),
        breakout_high_level=Decimal(str(orb_high)),
        breakout_low_level=Decimal(str(orb_low)),
        is_valid=is_valid,
        capture_start=datetime(td.year, td.month, td.day, 9, 15),
        capture_end=datetime(td.year, td.month, td.day, 9, 45),
    )


def _make_time(hour: int, minute: int = 0) -> datetime:
    """Create a datetime for time-based tests."""
    return datetime(2026, 3, 13, hour, minute)


# ===========================================================================
# Task 6.1 — ORBRiskConfig tests (AC #9)
# ===========================================================================

class TestORBRiskConfig:

    def test_defaults(self):
        cfg = ORBRiskConfig.defaults()
        assert cfg.entry_cutoff_time == "11:00"

    def test_from_database_loads_params(self):
        rows = [
            SimpleNamespace(parameter_name="orb_entry_cutoff_time", parameter_value="10:30"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = ORBRiskConfig.from_database(mock_session)
        assert cfg.entry_cutoff_time == "10:30"

    def test_from_database_empty_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        cfg = ORBRiskConfig.from_database(mock_session)
        assert cfg.entry_cutoff_time == "11:00"

    def test_from_database_error_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = ORBRiskConfig.from_database(mock_session)
        assert cfg.entry_cutoff_time == "11:00"

    def test_frozen_immutability(self):
        cfg = ORBRiskConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.entry_cutoff_time = "12:00"


# ===========================================================================
# Task 6.2 — LONG SL at orb_low (AC #1)
# ===========================================================================

class TestLongSL:

    def test_long_sl_at_orb_low(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 0))
        assert result.sl_price == Decimal("2530")
        assert result.is_valid is True


# ===========================================================================
# Task 6.3 — SHORT SL at orb_high (AC #2)
# ===========================================================================

class TestShortSL:

    def test_short_sl_at_orb_high(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "SHORT", Decimal("2525"), _make_time(10, 0))
        assert result.sl_price == Decimal("2550")
        assert result.is_valid is True


# ===========================================================================
# Task 6.4 — LONG target = breakout_price + range (AC #3)
# ===========================================================================

class TestLongTarget:

    def test_long_target_projected(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)  # range = 20
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 0))
        assert result.target_price == Decimal("2575")  # 2555 + 20
        assert result.range_value == Decimal("20")


# ===========================================================================
# Task 6.5 — SHORT target = breakout_price - range (AC #4)
# ===========================================================================

class TestShortTarget:

    def test_short_target_projected(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)  # range = 20
        result = calc.calculate_orb_risk(orb, "SHORT", Decimal("2525"), _make_time(10, 0))
        assert result.target_price == Decimal("2505")  # 2525 - 20
        assert result.range_value == Decimal("20")


# ===========================================================================
# Task 6.6 — Result contains all fields (AC #5)
# ===========================================================================

class TestResultFields:

    def test_result_has_all_fields(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 0))
        assert hasattr(result, "symbol")
        assert hasattr(result, "breakout_type")
        assert hasattr(result, "entry_price")
        assert hasattr(result, "sl_price")
        assert hasattr(result, "target_price")
        assert hasattr(result, "sl_distance")
        assert hasattr(result, "target_distance")
        assert hasattr(result, "range_value")
        assert hasattr(result, "risk_reward_ratio")
        assert hasattr(result, "time_valid")
        assert hasattr(result, "is_valid")
        assert hasattr(result, "reason")
        assert result.symbol == "RELIANCE"
        assert result.entry_price == Decimal("2555")
        assert result.reason == "valid"


# ===========================================================================
# Task 6.7 — Time valid before cutoff (AC #7)
# ===========================================================================

class TestTimeValid:

    def test_before_cutoff(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 30))
        assert result.time_valid is True
        assert result.is_valid is True


# ===========================================================================
# Task 6.8 — Time invalid at/after cutoff (AC #8)
# ===========================================================================

class TestTimeInvalid:

    def test_at_cutoff(self):
        """Exactly at 11:00 → invalid (strict <)."""
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(11, 0))
        assert result.time_valid is False
        assert result.is_valid is False
        assert result.reason == "past_entry_cutoff"

    def test_after_cutoff(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(11, 30))
        assert result.time_valid is False
        assert result.is_valid is False
        assert result.reason == "past_entry_cutoff"


# ===========================================================================
# Task 6.9 — Invalid breakout_type → rejected (AC #10)
# ===========================================================================

class TestInvalidBreakoutType:

    def test_none_breakout_type(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "NONE", Decimal("2555"), _make_time(10, 0))
        assert result.is_valid is False
        assert result.reason == "invalid_breakout_type"

    def test_empty_breakout_type(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "", Decimal("2555"), _make_time(10, 0))
        assert result.is_valid is False
        assert result.reason == "invalid_breakout_type"

    def test_invalid_string(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "BUY", Decimal("2555"), _make_time(10, 0))
        assert result.is_valid is False
        assert result.reason == "invalid_breakout_type"


# ===========================================================================
# Task 6.10 — Risk/reward ratio (target_distance / sl_distance)
# ===========================================================================

class TestRiskRewardRatio:

    def test_long_rr_ratio(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)  # range = 20
        # breakout at 2555: sl_distance = 2555 - 2530 = 25, target_distance = 20
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 0))
        assert result.sl_distance == Decimal("25")
        assert result.target_distance == Decimal("20")
        assert result.risk_reward_ratio == pytest.approx(0.8)  # 20/25

    def test_short_rr_ratio(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)  # range = 20
        # breakout at 2525: sl_distance = 2550 - 2525 = 25, target_distance = 20
        result = calc.calculate_orb_risk(orb, "SHORT", Decimal("2525"), _make_time(10, 0))
        assert result.sl_distance == Decimal("25")
        assert result.target_distance == Decimal("20")
        assert result.risk_reward_ratio == pytest.approx(0.8)


# ===========================================================================
# Task 6.11 — Custom cutoff time (AC #9)
# ===========================================================================

class TestCustomCutoff:

    def test_custom_cutoff_1030(self):
        cfg = ORBRiskConfig(entry_cutoff_time="10:30")
        calc = ORBRiskCalculator(config=cfg)
        orb = _make_orb_range(orb_high=2550, orb_low=2530)

        # 10:29 → valid
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 29))
        assert result.time_valid is True
        assert result.is_valid is True

        # 10:30 → invalid
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 30))
        assert result.time_valid is False
        assert result.is_valid is False


# ===========================================================================
# Task 6.12 — sl_distance and target_distance always positive
# ===========================================================================

class TestDistancesPositive:

    def test_long_distances_positive(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2555"), _make_time(10, 0))
        assert result.sl_distance > 0
        assert result.target_distance > 0

    def test_short_distances_positive(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "SHORT", Decimal("2525"), _make_time(10, 0))
        assert result.sl_distance > 0
        assert result.target_distance > 0


# ===========================================================================
# Task 6.13 — Case-insensitive breakout_type (M2 review fix)
# ===========================================================================

class TestCaseInsensitiveBreakoutType:

    def test_lowercase_long(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "long", Decimal("2555"), _make_time(10, 0))
        assert result.is_valid is True
        assert result.breakout_type == "LONG"
        assert result.sl_price == Decimal("2530")

    def test_mixed_case_short(self):
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "Short", Decimal("2525"), _make_time(10, 0))
        assert result.is_valid is True
        assert result.breakout_type == "SHORT"
        assert result.sl_price == Decimal("2550")

    def test_lowercase_past_cutoff_normalized(self):
        """Time-cutoff rejection should also have normalized breakout_type."""
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "long", Decimal("2555"), _make_time(11, 30))
        assert result.is_valid is False
        assert result.breakout_type == "LONG"


# ===========================================================================
# Task 6.14 — Zero sl_distance edge case (M3 review fix)
# ===========================================================================

class TestZeroSLDistance:

    def test_long_breakout_at_orb_low(self):
        """Breakout price == orb_low → sl_distance=0, rr_ratio=0.0, still valid."""
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "LONG", Decimal("2530"), _make_time(10, 0))
        assert result.is_valid is True
        assert result.sl_distance == Decimal("0")
        assert result.risk_reward_ratio == 0.0

    def test_short_breakout_at_orb_high(self):
        """Breakout price == orb_high → sl_distance=0, rr_ratio=0.0, still valid."""
        calc = ORBRiskCalculator()
        orb = _make_orb_range(orb_high=2550, orb_low=2530)
        result = calc.calculate_orb_risk(orb, "SHORT", Decimal("2550"), _make_time(10, 0))
        assert result.is_valid is True
        assert result.sl_distance == Decimal("0")
        assert result.risk_reward_ratio == 0.0

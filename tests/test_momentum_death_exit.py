"""Tests for Momentum Death Exit — Story 12.5.

Tests RSI extreme + volume delta flip exit at Priority 4,
config loading, graceful skip on missing data, and boundary cases.
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.exit_manager import (
    EXIT_REASON_MOMENTUM_DEATH,
    ExitPriorityChecker,
    MomentumDeathConfig,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_position(
    symbol: str = "RELIANCE",
    account_id: str = "acc1",
    direction: str = "LONG",
    entry_price: Decimal = Decimal("1000.00"),
    sl_price: Decimal | None = None,
):
    return SimpleNamespace(
        symbol=symbol,
        account_id=account_id,
        direction=direction,
        entry_price=entry_price,
        sl_price=sl_price,
        peak_price=entry_price,
        partial_exit_done=False,
        timeframe="5m",
        entry_time=None,
    )


def _make_market_data(
    current_price: Decimal = Decimal("1050.00"),
    rsi: float | None = 78.0,
    volume_delta: int | None = -150,
):
    md: dict = {"current_price": current_price}
    if rsi is not None:
        md["rsi"] = rsi
    if volume_delta is not None:
        md["volume_delta"] = volume_delta
    return md


# ===========================================================================
# Task 5.1 — MomentumDeathConfig (AC #6)
# ===========================================================================

class TestMomentumDeathConfigDefaults:

    def test_defaults(self):
        cfg = MomentumDeathConfig.defaults()
        assert cfg.rsi_long_threshold == 75.0
        assert cfg.rsi_short_threshold == 25.0

    def test_frozen(self):
        cfg = MomentumDeathConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.rsi_long_threshold = 80.0

    def test_from_database(self):
        rows = [
            SimpleNamespace(parameter_name="momentum_death_rsi_long_threshold", parameter_value="80.0"),
            SimpleNamespace(parameter_name="momentum_death_rsi_short_threshold", parameter_value="20.0"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = MomentumDeathConfig.from_database(mock_session)
        assert cfg.rsi_long_threshold == 80.0
        assert cfg.rsi_short_threshold == 20.0

    def test_from_database_error_fallback(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = MomentumDeathConfig.from_database(mock_session)
        assert cfg.rsi_long_threshold == 75.0
        assert cfg.rsi_short_threshold == 25.0


# ===========================================================================
# Task 5.2 — LONG exit: RSI > 75 AND volume_delta < 0 (AC #1)
# ===========================================================================

class TestLongMomentumDeath:

    def test_long_exit_triggered(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=78.0, volume_delta=-150)
        result = checker.evaluate(pos, md)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MOMENTUM_DEATH
        assert result.exit_priority == 4
        assert "RSI=78.0" in result.details
        assert "volume_delta=-150" in result.details


# ===========================================================================
# Task 5.3 — SHORT exit: RSI < 25 AND volume_delta > 0 (AC #2)
# ===========================================================================

class TestShortMomentumDeath:

    def test_short_exit_triggered(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="SHORT", entry_price=Decimal("1100.00"))
        # current=940 < sl_price=950, so SHORT SL (>= sl) won't fire
        md = _make_market_data(current_price=Decimal("940.00"), rsi=22.0, volume_delta=200)
        result = checker.evaluate(pos, md)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MOMENTUM_DEATH
        assert result.exit_priority == 4
        assert "RSI=22.0" in result.details


# ===========================================================================
# Task 5.4 — RSI not extreme: no exit (AC #3)
# ===========================================================================

class TestRSINotExtreme:

    def test_long_rsi_normal(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=60.0, volume_delta=-150)
        result = checker.evaluate(pos, md)
        # RSI 60 < 75 → momentum death not triggered
        # But check other exits may or may not fire — we care that MOMENTUM_DEATH is NOT the reason
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH

    def test_short_rsi_normal(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="SHORT")
        md = _make_market_data(rsi=40.0, volume_delta=200)
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.5 — RSI extreme but volume delta NOT flipped (AC #4)
# ===========================================================================

class TestVolumeNotFlipped:

    def test_long_rsi_high_but_delta_positive(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=80.0, volume_delta=100)  # delta positive = still buying
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH

    def test_short_rsi_low_but_delta_negative(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="SHORT")
        md = _make_market_data(rsi=20.0, volume_delta=-100)  # delta negative = still selling
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.6 — Missing RSI: graceful skip (AC #5)
# ===========================================================================

class TestMissingRSI:

    def test_no_rsi_in_market_data(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=None, volume_delta=-150)
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.7 — Missing volume_delta: graceful skip (AC #5)
# ===========================================================================

class TestMissingVolumeDelta:

    def test_no_volume_delta_in_market_data(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=80.0, volume_delta=None)
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.8 — ExitCheckResult fields on trigger (AC #7)
# ===========================================================================

class TestExitResultFields:

    def test_result_fields_on_trigger(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(current_price=Decimal("1080.00"), rsi=78.5, volume_delta=-200)
        result = checker.evaluate(pos, md)
        assert result.should_exit is True
        assert result.exit_reason == "MOMENTUM_DEATH"
        assert result.exit_priority == 4
        assert result.exit_price == Decimal("1080.00")
        assert result.symbol == "RELIANCE"
        assert result.account_id == "acc1"


# ===========================================================================
# Task 5.9 — Unknown trade_direction: no exit (AC #8)
# ===========================================================================

class TestUnknownDirection:

    def test_unknown_direction(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="NONE")
        md = _make_market_data(rsi=80.0, volume_delta=-150)
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.10 — Custom config thresholds
# ===========================================================================

class TestCustomConfig:

    def test_custom_rsi_thresholds(self):
        cfg = MomentumDeathConfig(rsi_long_threshold=80.0, rsi_short_threshold=20.0)
        checker = ExitPriorityChecker(momentum_death_config=cfg)
        pos = _make_position(direction="LONG")
        # RSI 78 < 80 threshold → should NOT trigger
        md = _make_market_data(rsi=78.0, volume_delta=-150)
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH

        # RSI 82 > 80 threshold → SHOULD trigger
        md2 = _make_market_data(rsi=82.0, volume_delta=-150)
        result2 = checker.evaluate(pos, md2)
        assert result2.exit_reason == EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.11 — Boundary: RSI exactly at threshold → NOT triggered (strict >)
# ===========================================================================

class TestBoundaryRSI:

    def test_rsi_exactly_at_long_threshold(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=75.0, volume_delta=-150)  # exactly 75, not > 75
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH

    def test_rsi_exactly_at_short_threshold(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="SHORT")
        md = _make_market_data(rsi=25.0, volume_delta=150)  # exactly 25, not < 25
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.12 — Boundary: volume_delta exactly 0 → NOT triggered
# ===========================================================================

class TestBoundaryVolumeDelta:

    def test_volume_delta_zero_long(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=80.0, volume_delta=0)  # exactly 0, not < 0
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH

    def test_volume_delta_zero_short(self):
        checker = ExitPriorityChecker()
        pos = _make_position(direction="SHORT")
        md = _make_market_data(rsi=20.0, volume_delta=0)  # exactly 0, not > 0
        result = checker.evaluate(pos, md)
        assert result.exit_reason != EXIT_REASON_MOMENTUM_DEATH


# ===========================================================================
# Task 5.13 — Integration: priority 4 in evaluate() chain
# ===========================================================================

class TestPriorityChain:

    def test_momentum_death_at_priority_4(self):
        """Momentum death fires at priority 4 in the full evaluate chain."""
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = _make_market_data(rsi=78.0, volume_delta=-150)
        result = checker.evaluate(pos, md)
        assert result.exit_priority == 4
        assert result.checks_performed >= 4


# ===========================================================================
# Task 5.14 — Partial DB config
# ===========================================================================

class TestPartialDBConfig:

    def test_only_long_threshold_in_db(self):
        rows = [
            SimpleNamespace(parameter_name="momentum_death_rsi_long_threshold", parameter_value="80.0"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = MomentumDeathConfig.from_database(mock_session)
        assert cfg.rsi_long_threshold == 80.0
        assert cfg.rsi_short_threshold == 25.0  # default


# ===========================================================================
# Task 5.15 — Invalid DB value fallback
# ===========================================================================

class TestInvalidDBValue:

    def test_non_numeric_value_fallback(self):
        rows = [
            SimpleNamespace(parameter_name="momentum_death_rsi_long_threshold", parameter_value="abc"),
            SimpleNamespace(parameter_name="momentum_death_rsi_short_threshold", parameter_value="20.0"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = MomentumDeathConfig.from_database(mock_session)
        assert cfg.rsi_long_threshold == 75.0  # default (invalid "abc" skipped)
        assert cfg.rsi_short_threshold == 20.0  # valid override


# ===========================================================================
# Task 5.16 — Constructor: momentum_death_config stored
# ===========================================================================

class TestConstructorConfig:

    def test_config_stored_as_attribute(self):
        cfg = MomentumDeathConfig(rsi_long_threshold=80.0)
        checker = ExitPriorityChecker(momentum_death_config=cfg)
        assert checker.momentum_death_config.rsi_long_threshold == 80.0

    def test_default_config_when_none(self):
        checker = ExitPriorityChecker()
        assert checker.momentum_death_config.rsi_long_threshold == 75.0
        assert checker.momentum_death_config.rsi_short_threshold == 25.0


# ===========================================================================
# Task 5.17 — Exit with missing current_price → exit_price is None
# ===========================================================================

class TestMissingCurrentPrice:

    def test_exit_price_none_when_no_current_price(self):
        """Momentum death triggers but exit_price is None when current_price missing."""
        checker = ExitPriorityChecker()
        pos = _make_position(direction="LONG")
        md = {"rsi": 80.0, "volume_delta": -200}  # no current_price
        # Stop-loss needs current_price too, so it won't fire either
        # Momentum death should still trigger (rsi/volume_delta present)
        triggered, exit_price, details = checker._check_momentum_death(pos, md)
        assert triggered is True
        assert exit_price is None
        assert "RSI=80.0" in details

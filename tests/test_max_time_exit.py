"""Tests for Max Time Exit with 2-Candle Buffer (Story 10.7).

Covers: MaxTimeConfig, _CANDLE_DURATION_MINUTES, _check_max_time integration
with ExitPriorityChecker
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.exit_manager import (
    EXIT_REASON_MAX_TIME,
    EXIT_REASON_STOP_LOSS,
    ExitPriorityChecker,
)


def _import_max_time_config():
    from backend.core.exit_manager import (
        MaxTimeConfig,
        _CANDLE_DURATION_MINUTES,
        _DEFAULT_MAX_TIME_BUFFER_CANDLES,
        _MAX_TIME_DB_PARAM_MAP,
    )
    return (
        MaxTimeConfig,
        _CANDLE_DURATION_MINUTES,
        _DEFAULT_MAX_TIME_BUFFER_CANDLES,
        _MAX_TIME_DB_PARAM_MAP,
    )


# ===========================================================================
# 6.1 — MaxTimeConfig tests: defaults, from_database, frozen
# ===========================================================================


class TestMaxTimeConfig:
    """Config tests: defaults, from_database, partial, error, frozen."""

    def test_defaults(self):
        """defaults() returns expected buffer_candles."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        assert cfg.buffer_candles == 2

    def test_module_level_defaults(self):
        """Module-level default constant matches dataclass default."""
        (_, __, default_buffer, ___) = _import_max_time_config()
        assert default_buffer == 2

    def test_db_param_map_keys(self):
        """DB param map has expected keys."""
        (_, __, ___, db_map) = _import_max_time_config()
        assert "exit_max_time_buffer_candles" in db_map

    def test_frozen_immutability(self):
        """Config is frozen — cannot assign attributes."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.buffer_candles = 5  # type: ignore[misc]

    def test_from_database_full(self):
        """from_database loads buffer_candles from DB rows."""
        MaxTimeConfig, *_ = _import_max_time_config()
        rows = [
            SimpleNamespace(parameter_name="exit_max_time_buffer_candles", parameter_value="3"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = MaxTimeConfig.from_database(session)
        assert cfg.buffer_candles == 3

    def test_from_database_empty_result(self):
        """from_database with no rows returns defaults."""
        MaxTimeConfig, *_ = _import_max_time_config()
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = MaxTimeConfig.from_database(session)
        assert cfg.buffer_candles == 2

    def test_from_database_error_fallback(self):
        """from_database falls back to defaults on DB error."""
        MaxTimeConfig, *_ = _import_max_time_config()
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = MaxTimeConfig.from_database(session)
        assert cfg.buffer_candles == 2

    def test_from_database_invalid_value(self):
        """from_database handles invalid param values gracefully."""
        MaxTimeConfig, *_ = _import_max_time_config()
        rows = [
            SimpleNamespace(parameter_name="exit_max_time_buffer_candles", parameter_value="not_a_number"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = MaxTimeConfig.from_database(session)
        assert cfg.buffer_candles == 2  # falls back to default


# ===========================================================================
# 6.2 — get_buffer_minutes for all 3 timeframes
# ===========================================================================


class TestGetBufferMinutes:
    """get_buffer_minutes returns correct buffer for each timeframe (AC #2)."""

    def test_5m_buffer(self):
        """5M: 2 candles × 5 min = 10 min buffer."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        assert cfg.get_buffer_minutes("5M") == 10

    def test_15m_buffer(self):
        """15M: 2 candles × 15 min = 30 min buffer."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        assert cfg.get_buffer_minutes("15M") == 30

    def test_1h_buffer(self):
        """1H: 2 candles × 60 min = 120 min buffer."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        assert cfg.get_buffer_minutes("1H") == 120

    def test_case_insensitive(self):
        """Timeframe lookup is case-insensitive."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        assert cfg.get_buffer_minutes("5m") == 10
        assert cfg.get_buffer_minutes("1h") == 120


# ===========================================================================
# 6.3 — get_buffer_minutes for unknown timeframe → None
# ===========================================================================


class TestGetBufferMinutesUnknown:
    """Unknown timeframe returns None (AC #9)."""

    def test_unknown_timeframe(self):
        """Unknown timeframe '2H' → None."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        assert cfg.get_buffer_minutes("2H") is None

    def test_empty_string(self):
        """Empty string → None."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig.defaults()
        assert cfg.get_buffer_minutes("") is None


# ===========================================================================
# 6.4 — 5M max time exit: elapsed >= 25min → exit triggered
# ===========================================================================


class TestMaxTimeExit5M:
    """5M: max=15 + buffer=10 = 25min total. Exit at/past 25min (AC #1, #2)."""

    def test_5m_exit_past_total(self):
        """5M: elapsed=26min > total=25min → exit triggered."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=26),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME
        assert result.exit_priority == 6


# ===========================================================================
# 6.5 — 15M max time exit: elapsed >= 90min → exit triggered
# ===========================================================================


class TestMaxTimeExit15M:
    """15M: max=60 + buffer=30 = 90min total. Exit at/past 90min (AC #1, #2)."""

    def test_15m_exit_past_total(self):
        """15M: elapsed=95min > total=90min → exit triggered."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="15M",
            entry_time=now - timedelta(minutes=95),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 60,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME
        assert result.exit_priority == 6


# ===========================================================================
# 6.6 — 1H max time exit: elapsed >= 360min → exit triggered
# ===========================================================================


class TestMaxTimeExit1H:
    """1H: max=240 + buffer=120 = 360min total. Exit at/past 360min (AC #1, #2)."""

    def test_1h_exit_past_total(self):
        """1H: elapsed=370min > total=360min → exit triggered."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="1H",
            entry_time=now - timedelta(minutes=370),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 240,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME
        assert result.exit_priority == 6


# ===========================================================================
# 6.7 — Elapsed below total allowed → no exit
# ===========================================================================


class TestBelowTotalAllowed:
    """Elapsed below total → no exit (AC #3)."""

    def test_below_total_no_exit(self):
        """5M: elapsed=20min < total=25min → no exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=20),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME


# ===========================================================================
# 6.8 — Elapsed exactly at total allowed → exit triggered (inclusive >=)
# ===========================================================================


class TestExactlyAtTotalAllowed:
    """Exactly at total → exit triggers (AC #4, inclusive >=)."""

    def test_exactly_at_total(self):
        """5M: elapsed=25min == total=25min → exit triggered."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=25),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME
        assert result.exit_priority == 6


# ===========================================================================
# 6.9 — No current_time → graceful skip
# ===========================================================================


class TestNoCurrentTime:
    """No current_time → graceful skip (AC #6)."""

    def test_no_current_time_key(self):
        """Missing current_time key → no exit from max time."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=30),
        )
        market_data = {
            "current_price": Decimal("995"),
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME

    def test_current_time_none(self):
        """current_time=None explicitly → no exit from max time."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=30),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": None,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME


# ===========================================================================
# 6.10 — No entry_time on position → graceful skip
# ===========================================================================


class TestNoEntryTime:
    """No entry_time on position → graceful skip (AC #7)."""

    def test_no_entry_time(self):
        """Position without entry_time → no exit from max time."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME


# ===========================================================================
# 6.11 — No max_time_minutes → graceful skip
# ===========================================================================


class TestNoMaxTimeMinutes:
    """No max_time_minutes → graceful skip (AC #8)."""

    def test_no_max_time_minutes(self):
        """Missing max_time_minutes → no exit from max time."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=30),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME


# ===========================================================================
# 6.12 — Unknown timeframe → graceful skip
# ===========================================================================


class TestUnknownTimeframe:
    """Unknown timeframe → graceful skip (AC #9)."""

    def test_unknown_timeframe(self):
        """Timeframe '2H' → unknown_timeframe, no exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="2H",
            entry_time=now - timedelta(minutes=500),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 240,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME


# ===========================================================================
# 6.13 — Short-circuit: higher priority exit triggers first
# ===========================================================================


class TestShortCircuitSLBeforeMaxTime:
    """SL triggers at P1, max time at P6 not evaluated (AC #10)."""

    def test_sl_preempts_max_time(self):
        """SL hit → exit at P1, max time not evaluated."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("990"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=30),
        )
        market_data = {
            "current_price": Decimal("980"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_priority == 1
        assert result.checks_performed == 1


# ===========================================================================
# 6.14 — Details string includes elapsed, total_allowed, max_time, buffer
# ===========================================================================


class TestDetailsString:
    """Details include elapsed, total, max, buffer (AC #11)."""

    def test_details_content(self):
        """Details mention elapsed, allowed, max, and buffer values."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=26),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert "26.0" in result.details  # elapsed minutes
        assert "25" in result.details    # total allowed
        assert "15" in result.details    # max_time_minutes
        assert "10" in result.details    # buffer minutes


# ===========================================================================
# 6.15 — Custom buffer_candles (e.g., 3) works correctly
# ===========================================================================


class TestCustomBufferCandles:
    """Custom buffer_candles (3) works correctly."""

    def test_custom_buffer_3_candles(self):
        """Buffer=3 for 5M: 3×5=15 buffer, total=15+15=30. At 30min → exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig(buffer_candles=3)
        checker = ExitPriorityChecker(max_time_config=cfg)
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=30),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME

    def test_custom_buffer_3_below_total(self):
        """Buffer=3 for 5M: total=30. At 28min → no exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig(buffer_candles=3)
        checker = ExitPriorityChecker(max_time_config=cfg)
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=28),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME


# ===========================================================================
# 6.16 — Integration: max time within full evaluate() pipeline
# ===========================================================================


class TestIntegrationPipelineMaxTime:
    """Max time within full pipeline returns exit_priority=6."""

    def test_evaluate_returns_priority_6(self):
        """Full pipeline: max time exit returns exit_priority=6, checks_performed=6."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="INFY", account_id="acc-42", sl_price=Decimal("1400"),
            direction="LONG", entry_price=Decimal("1450"), timeframe="15M",
            entry_time=now - timedelta(minutes=95),
        )
        market_data = {
            "current_price": Decimal("1440"),
            "current_time": now,
            "max_time_minutes": 60,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME
        assert result.exit_priority == 6
        assert result.checks_performed == 6
        assert result.symbol == "INFY"
        assert result.account_id == "acc-42"


# ===========================================================================
# 6.17 — Both LONG and SHORT positions trigger max time exit
# ===========================================================================


class TestBothDirections:
    """Both LONG and SHORT trigger max time exit (direction-agnostic)."""

    def test_long_max_time(self):
        """LONG position past max time → exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=26),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME

    def test_short_max_time(self):
        """SHORT position past max time → exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("1020"),
            direction="SHORT", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=26),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME


# ===========================================================================
# Edge cases — buffer_candles=0, max_time_minutes=0, missing current_price
# ===========================================================================


class TestBufferCandlesZero:
    """buffer_candles=0 → no buffer, exit at max_time exactly."""

    def test_zero_buffer(self):
        """Buffer=0, max=15min, elapsed=15min → exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        cfg = MaxTimeConfig(buffer_candles=0)
        checker = ExitPriorityChecker(max_time_config=cfg)
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=15),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME


class TestMaxTimeMinutesZero:
    """max_time_minutes=0 → total=buffer only."""

    def test_max_time_zero(self):
        """max_time=0, buffer=10min, elapsed=10min → exit."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME


class TestMissingCurrentPriceMaxTime:
    """Max time exit triggers but current_price missing → exit_price=None."""

    def test_exit_with_no_current_price(self):
        """Max time triggers without current_price → exit_price is None."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=None,
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=26),
        )
        market_data = {
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_MAX_TIME
        assert result.exit_price is None


class TestMissingTimeframeAttribute:
    """Position without timeframe attribute — framework catches the exception."""

    def test_no_timeframe_attr(self):
        """Position missing timeframe → AttributeError caught by framework, no crash."""
        MaxTimeConfig, *_ = _import_max_time_config()
        checker = ExitPriorityChecker(max_time_config=MaxTimeConfig.defaults())
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"),
            entry_time=now - timedelta(minutes=30),
            # NOTE: no timeframe attribute
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        # Should NOT crash — framework exception handling skips the check
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_MAX_TIME


class TestCandleDurationMinutes:
    """_CANDLE_DURATION_MINUTES has correct entries."""

    def test_candle_durations(self):
        """Verify all three candle durations."""
        (_, candle_durations, __, ___) = _import_max_time_config()
        assert candle_durations == {"5M": 5, "15M": 15, "1H": 60}

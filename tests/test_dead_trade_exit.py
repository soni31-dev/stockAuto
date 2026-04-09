"""Tests for Dead Trade Exit (Story 10.6).

Covers: DeadTradeConfig, _check_dead_trade integration with ExitPriorityChecker.
The dead trade check uses price progress toward target (< 40% at halfway).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.exit_manager import (
    EXIT_REASON_DEAD_TRADE,
    EXIT_REASON_STOP_LOSS,
    ExitPriorityChecker,
)


def _import_dead_trade_config():
    from backend.core.exit_manager import (
        DeadTradeConfig,
        _DEAD_TRADE_DB_PARAM_MAP,
        _DEFAULT_DEAD_TRADE_CONFIDENCE_THRESHOLD,
        _DEFAULT_DEAD_TRADE_HALFWAY_PCT,
    )
    return (
        DeadTradeConfig,
        _DEAD_TRADE_DB_PARAM_MAP,
        _DEFAULT_DEAD_TRADE_CONFIDENCE_THRESHOLD,
        _DEFAULT_DEAD_TRADE_HALFWAY_PCT,
    )


# ===========================================================================
# 6.1 — DeadTradeConfig tests
# ===========================================================================


class TestDeadTradeConfig:
    """Config tests: defaults, from_database, partial, error, frozen."""

    def test_defaults(self):
        """defaults() returns expected threshold and halfway values."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        cfg = DeadTradeConfig.defaults()
        assert cfg.confidence_threshold == 40
        assert cfg.halfway_pct == 0.5

    def test_module_level_defaults(self):
        """Module-level default constants match dataclass defaults."""
        (DeadTradeConfig, _, default_thresh, default_half) = _import_dead_trade_config()
        assert default_thresh == 40
        assert default_half == 0.5

    def test_db_param_map_keys(self):
        """DB param map has expected keys."""
        (_, db_map, __, ___) = _import_dead_trade_config()
        assert "exit_dead_trade_confidence_threshold" in db_map
        assert "exit_dead_trade_halfway_pct" in db_map

    def test_frozen_immutability(self):
        """Config is frozen — cannot assign attributes."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        cfg = DeadTradeConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.confidence_threshold = 50  # type: ignore[misc]

    def test_from_database_full(self):
        """from_database loads both params from DB rows."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        rows = [
            SimpleNamespace(parameter_name="exit_dead_trade_confidence_threshold", parameter_value="50"),
            SimpleNamespace(parameter_name="exit_dead_trade_halfway_pct", parameter_value="0.3"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = DeadTradeConfig.from_database(session)
        assert cfg.confidence_threshold == 50
        assert cfg.halfway_pct == 0.3

    def test_from_database_empty_result(self):
        """from_database with no rows returns defaults."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = DeadTradeConfig.from_database(session)
        assert cfg.confidence_threshold == 40
        assert cfg.halfway_pct == 0.5

    def test_from_database_error_fallback(self):
        """from_database falls back to defaults on DB error."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = DeadTradeConfig.from_database(session)
        assert cfg.confidence_threshold == 40
        assert cfg.halfway_pct == 0.5

    def test_from_database_invalid_value(self):
        """from_database handles invalid param values gracefully."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        rows = [
            SimpleNamespace(parameter_name="exit_dead_trade_confidence_threshold", parameter_value="not_a_number"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = rows
        cfg = DeadTradeConfig.from_database(session)
        assert cfg.confidence_threshold == 40  # falls back to default


# ===========================================================================
# 6.2 — Price progress < 40% at halfway -> exit triggered
# ===========================================================================


class TestPriceProgressBelowThreshold:
    """Price progress < 40% at halfway -> exit (AC #1, #2)."""

    def test_low_progress_at_halfway(self):
        """Entry=1000, target=1050, current=1005 (10% progress) at 8min -> dead trade exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE
        assert result.exit_priority == 5


# ===========================================================================
# 6.3 — Price progress exactly at 40% -> no exit (strict <)
# ===========================================================================


class TestPriceProgressAtThreshold:
    """Price progress exactly 40% -> no exit (strict <)."""

    def test_progress_exactly_at_40pct(self):
        """Entry=1000, target=1050, current=1020 (40% progress) -> no exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("1020"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.4 — Price progress above 40% -> no exit
# ===========================================================================


class TestPriceProgressAboveThreshold:
    """Price progress > 40% at halfway -> no exit."""

    def test_good_progress(self):
        """Entry=1000, target=1050, current=1030 (60% progress) -> no exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("1030"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.5 — Before halfway point -> no exit regardless of progress
# ===========================================================================


class TestBeforeHalfway:
    """Before halfway -> no exit regardless of progress (AC #4)."""

    def test_before_halfway_low_progress(self):
        """Low progress but only 5min into 15min window -> no exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=5),  # 5min < 7.5min halfway
        )
        market_data = {
            "current_price": Decimal("1001"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.6 — Exactly at halfway point -> check is performed (inclusive >=)
# ===========================================================================


class TestExactlyAtHalfway:
    """Exactly at halfway -> check IS performed (AC #1, inclusive >=)."""

    def test_exactly_at_halfway(self):
        """Low progress at exactly 7.5min (halfway of 15min) -> exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=7, seconds=30),  # exactly 7.5min
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.7 — Past halfway point -> check is performed
# ===========================================================================


class TestPastHalfway:
    """Past halfway -> check IS performed (AC #1)."""

    def test_past_halfway(self):
        """Low progress at 10min (past 7.5min halfway) -> exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.8 — No target_price -> graceful skip
# ===========================================================================


class TestNoTargetPrice:
    """No target_price -> graceful skip."""

    def test_no_target_price_key(self):
        """Missing target_price -> no exit from dead trade."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE

    def test_target_price_none(self):
        """target_price=None explicitly -> no exit from dead trade."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": None,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.9 — No current_time -> graceful skip
# ===========================================================================


class TestNoCurrentTime:
    """No current_time -> graceful skip (AC #7)."""

    def test_no_current_time(self):
        """Missing current_time -> no exit from dead trade."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.10 — No entry_time on position -> graceful skip
# ===========================================================================


class TestNoEntryTime:
    """No entry_time on position -> graceful skip (AC #7)."""

    def test_no_entry_time(self):
        """Position without entry_time -> no exit from dead trade."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.11 — No max_time_minutes -> graceful skip
# ===========================================================================


class TestNoMaxTimeMinutes:
    """No max_time_minutes -> graceful skip (AC #8)."""

    def test_no_max_time_minutes(self):
        """Missing max_time_minutes -> no exit from dead trade."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.12 — Details string includes progress, elapsed, halfway
# ===========================================================================


class TestDetailsString:
    """Details include progress ratio, elapsed, halfway (AC #9)."""

    def test_details_content(self):
        """Details mention progress ratio and timing."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert "10.0%" in result.details  # progress ratio
        assert "40%" in result.details  # threshold
        assert "10.0" in result.details  # elapsed minutes
        assert "7.5" in result.details  # halfway minutes


# ===========================================================================
# 6.13 — Short-circuit: higher priority exit triggers first
# ===========================================================================


class TestShortCircuitSLBeforeDeadTrade:
    """SL triggers at P1, dead trade at P5 not evaluated (AC #10)."""

    def test_sl_preempts_dead_trade(self):
        """SL hit -> exit at P1, dead trade not evaluated."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("990"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "current_price": Decimal("980"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_priority == 1
        assert result.checks_performed == 1


# ===========================================================================
# 6.14 — Custom halfway_pct works correctly
# ===========================================================================


class TestCustomHalfwayPct:
    """Custom halfway_pct (0.3) works correctly."""

    def test_custom_halfway_triggers_earlier(self):
        """Halfway=0.3, 15min window -> check at 4.5min. At 5min, low progress -> exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        cfg = DeadTradeConfig(confidence_threshold=40, halfway_pct=0.3)
        checker = ExitPriorityChecker(dead_trade_config=cfg)
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=5),  # 5min > 4.5min (0.3*15)
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.15 — Integration: dead trade within full evaluate() pipeline
# ===========================================================================


class TestIntegrationPipelineDeadTrade:
    """Dead trade within full pipeline returns correct priority."""

    def test_evaluate_returns_priority_5(self):
        """Full pipeline: dead trade exit returns exit_priority=5, checks_performed=5."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="INFY", account_id="acc-42", sl_price=Decimal("1400"),
            direction="LONG", entry_price=Decimal("1450"), timeframe="15M",
            entry_time=now - timedelta(minutes=35),
        )
        market_data = {
            "current_price": Decimal("1452"),
            "target_price": Decimal("1500"),
            "current_time": now,
            "max_time_minutes": 60,
        }
        # progress = |1452-1450|/|1500-1450| = 2/50 = 4% < 40%
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE
        assert result.exit_priority == 5
        assert result.checks_performed == 5
        assert result.symbol == "INFY"
        assert result.account_id == "acc-42"


# ===========================================================================
# 6.16 — All three timeframes
# ===========================================================================


class TestAllTimeframes:
    """All three timeframes: 5M, 15M, 1H."""

    def test_5m_timeframe(self):
        """5M: max=15min, halfway=7.5min, at 8min with low progress -> exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE

    def test_15m_timeframe(self):
        """15M: max=60min, halfway=30min, at 35min with low progress -> exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="15M",
            entry_time=now - timedelta(minutes=35),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 60,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE

    def test_1h_timeframe(self):
        """1H: max=240min, halfway=120min, at 130min with low progress -> exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="1H",
            entry_time=now - timedelta(minutes=130),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 240,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


# ===========================================================================
# Review fixes — SHORT direction, max_time=0, missing current_price
# ===========================================================================


class TestShortDirectionDeadTrade:
    """SHORT position triggers dead trade exit (direction-agnostic)."""

    def test_short_dead_trade(self):
        """SHORT position with low progress toward target -> dead trade exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        # SHORT: entry=1000, target=950 (move down), current=998 (only 2/50=4% progress)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("1020"),
            direction="SHORT", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("998"),
            "target_price": Decimal("950"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE
        assert result.exit_priority == 5


class TestMaxTimeZero:
    """max_time_minutes=0 -> halfway=0, check triggers immediately."""

    def test_max_time_zero(self):
        """max_time=0, halfway=0, elapsed=1min -> check triggers, low progress -> exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=1),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


class TestMissingCurrentPriceDeadTrade:
    """Dead trade check with missing current_price -> no exit (needs price for progress)."""

    def test_no_current_price_skips(self):
        """Missing current_price -> dead trade check skips gracefully."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=None,
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=10),
        )
        market_data = {
            "target_price": Decimal("1050"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        # Without current_price, the dead trade check returns early
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE

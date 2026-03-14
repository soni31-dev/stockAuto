"""Tests for Dead Trade Exit (Story 10.6).

Covers: DeadTradeConfig, _check_dead_trade integration with ExitPriorityChecker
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
# 6.2 — Confidence below threshold at halfway → exit triggered
# ===========================================================================


class TestConfidenceBelowThreshold:
    """Confidence < 40 at halfway → exit (AC #1, #2)."""

    def test_confidence_below_at_halfway(self):
        """Confidence=30 at halfway (7.5min for 5M) → dead trade exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE
        assert result.exit_priority == 5


# ===========================================================================
# 6.3 — Confidence exactly at threshold (40) → no exit (strict <)
# ===========================================================================


class TestConfidenceAtThreshold:
    """Confidence exactly 40 → no exit (AC #3, uses strict <)."""

    def test_confidence_exactly_at_threshold(self):
        """Confidence=40 at halfway → no exit (strict <, not <=)."""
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
            "current_price": Decimal("995"),
            "current_confidence": 40,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.4 — Confidence above threshold → no exit
# ===========================================================================


class TestConfidenceAboveThreshold:
    """Confidence > 40 at halfway → no exit (AC #3)."""

    def test_confidence_above_threshold(self):
        """Confidence=60 at halfway → no exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 60,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.5 — Before halfway point → no exit regardless of confidence
# ===========================================================================


class TestBeforeHalfway:
    """Before halfway → no exit regardless of confidence (AC #4)."""

    def test_before_halfway_low_confidence(self):
        """Confidence=10 but only 5min into 15min window → no exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 10,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.6 — Exactly at halfway point → check is performed (inclusive >=)
# ===========================================================================


class TestExactlyAtHalfway:
    """Exactly at halfway → check IS performed (AC #1, inclusive >=)."""

    def test_exactly_at_halfway(self):
        """Confidence=30 at exactly 7.5min (halfway of 15min) → exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.7 — Past halfway point → check is performed
# ===========================================================================


class TestPastHalfway:
    """Past halfway → check IS performed (AC #1)."""

    def test_past_halfway(self):
        """Confidence=25 at 10min (past 7.5min halfway) → exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 25,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.8 — No current_confidence → graceful skip
# ===========================================================================


class TestNoCurrentConfidence:
    """No current_confidence → graceful skip (AC #6)."""

    def test_no_confidence_key(self):
        """Missing current_confidence → no exit from dead trade."""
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
            "current_price": Decimal("995"),
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE

    def test_confidence_none(self):
        """current_confidence=None explicitly → no exit from dead trade."""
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
            "current_price": Decimal("995"),
            "current_confidence": None,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.9 — No current_time → graceful skip
# ===========================================================================


class TestNoCurrentTime:
    """No current_time → graceful skip (AC #7)."""

    def test_no_current_time(self):
        """Missing current_time → no exit from dead trade."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.10 — No entry_time on position → graceful skip
# ===========================================================================


class TestNoEntryTime:
    """No entry_time on position → graceful skip (AC #7)."""

    def test_no_entry_time(self):
        """Position without entry_time → no exit from dead trade."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.11 — No max_time_minutes → graceful skip
# ===========================================================================


class TestNoMaxTimeMinutes:
    """No max_time_minutes → graceful skip (AC #8)."""

    def test_no_max_time_minutes(self):
        """Missing max_time_minutes → no exit from dead trade."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "current_time": now,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.12 — Details string includes confidence, threshold, elapsed, halfway
# ===========================================================================


class TestDetailsString:
    """Details include confidence, threshold, elapsed, halfway (AC #9)."""

    def test_details_content(self):
        """Details mention confidence value, threshold, and timing."""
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
            "current_price": Decimal("995"),
            "current_confidence": 25,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert "25" in result.details  # confidence value
        assert "40" in result.details  # threshold
        assert "10.0" in result.details  # elapsed minutes
        assert "7.5" in result.details  # halfway minutes


# ===========================================================================
# 6.13 — Short-circuit: higher priority exit triggers first
# ===========================================================================


class TestShortCircuitSLBeforeDeadTrade:
    """SL triggers at P1, dead trade at P5 not evaluated (AC #10)."""

    def test_sl_preempts_dead_trade(self):
        """SL hit → exit at P1, dead trade not evaluated."""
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
            "current_confidence": 10,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_STOP_LOSS
        assert result.exit_priority == 1
        assert result.checks_performed == 1


# ===========================================================================
# 6.14 — Custom config threshold (e.g., 50)
# ===========================================================================


class TestCustomThreshold:
    """Custom threshold (50) works correctly."""

    def test_custom_threshold_triggers(self):
        """Threshold=50, confidence=45 at halfway → exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        cfg = DeadTradeConfig(confidence_threshold=50, halfway_pct=0.5)
        checker = ExitPriorityChecker(dead_trade_config=cfg)
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_confidence": 45,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE

    def test_custom_threshold_no_trigger(self):
        """Threshold=50, confidence=50 at halfway → no exit (strict <)."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        cfg = DeadTradeConfig(confidence_threshold=50, halfway_pct=0.5)
        checker = ExitPriorityChecker(dead_trade_config=cfg)
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("980"),
            direction="LONG", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("995"),
            "current_confidence": 50,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.exit_reason != EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.15 — Custom halfway_pct (e.g., 0.3)
# ===========================================================================


class TestCustomHalfwayPct:
    """Custom halfway_pct (0.3) works correctly."""

    def test_custom_halfway_triggers_earlier(self):
        """Halfway=0.3, 15min window → check at 4.5min. At 5min, confidence=30 → exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


# ===========================================================================
# 6.16 — Integration: dead trade within full evaluate() pipeline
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
            "current_price": Decimal("1440"),
            "current_confidence": 20,
            "current_time": now,
            "max_time_minutes": 60,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE
        assert result.exit_priority == 5
        assert result.checks_performed == 5
        assert result.symbol == "INFY"
        assert result.account_id == "acc-42"


# ===========================================================================
# 6.17 — All three timeframes
# ===========================================================================


class TestAllTimeframes:
    """All three timeframes: 5M, 15M, 1H."""

    def test_5m_timeframe(self):
        """5M: max=15min, halfway=7.5min, at 8min with confidence=30 → exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE

    def test_15m_timeframe(self):
        """15M: max=60min, halfway=30min, at 35min with confidence=35 → exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 35,
            "current_time": now,
            "max_time_minutes": 60,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE

    def test_1h_timeframe(self):
        """1H: max=240min, halfway=120min, at 130min with confidence=20 → exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 20,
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
        """SHORT position with low confidence at halfway → dead trade exit."""
        DeadTradeConfig, *_ = _import_dead_trade_config()
        checker = ExitPriorityChecker(
            dead_trade_config=DeadTradeConfig.defaults(),
        )
        now = datetime(2026, 3, 13, 10, 0, 0, tzinfo=timezone.utc)
        pos = SimpleNamespace(
            symbol="TEST", account_id="acc-1", sl_price=Decimal("1020"),
            direction="SHORT", entry_price=Decimal("1000"), timeframe="5M",
            entry_time=now - timedelta(minutes=8),
        )
        market_data = {
            "current_price": Decimal("1005"),
            "current_confidence": 25,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE
        assert result.exit_priority == 5


class TestMaxTimeZero:
    """max_time_minutes=0 → halfway=0, check triggers immediately."""

    def test_max_time_zero(self):
        """max_time=0, halfway=0, elapsed=1min → check triggers, confidence=30 → exit."""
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
            "current_price": Decimal("995"),
            "current_confidence": 30,
            "current_time": now,
            "max_time_minutes": 0,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE


class TestMissingCurrentPriceDeadTrade:
    """Dead trade exit triggers but current_price missing → exit_price=None."""

    def test_exit_with_no_current_price(self):
        """Dead trade triggers without current_price → exit_price is None."""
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
            "current_confidence": 25,
            "current_time": now,
            "max_time_minutes": 15,
        }
        result = checker.evaluate(pos, market_data)
        assert result.should_exit is True
        assert result.exit_reason == EXIT_REASON_DEAD_TRADE
        assert result.exit_price is None

"""Tests for regime-based pattern filtering engine (Story 6.5)."""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
import logging

import pytest

from backend.core.market_regime import MarketRegime
from backend.core.pattern_detector import (
    ChartPatternResult,
    Direction,
    PatternResult,
)


# ─── Test Helpers ───────────────────────────────────────────────────────

def _make_pattern(name: str, confidence: int = 60) -> PatternResult:
    return PatternResult(
        name=name,
        direction=Direction.LONG,
        confidence=confidence,
        symbol="RELIANCE",
        timeframe="5min",
        timestamp=datetime(2026, 3, 11, 10, 0, tzinfo=timezone.utc),
    )


def _make_chart_pattern(name: str, confidence: int = 80) -> ChartPatternResult:
    return ChartPatternResult(
        name=name,
        direction=Direction.SHORT,
        confidence=confidence,
        symbol="RELIANCE",
        timeframe="15min",
        timestamp=datetime(2026, 3, 11, 10, 0, tzinfo=timezone.utc),
        support_level=Decimal("2400.00"),
        resistance_level=Decimal("2500.00"),
    )


# ═══════════════════════════════════════════════════════════════════════
# Task 1: PatternFilterConfig
# ═══════════════════════════════════════════════════════════════════════

class TestPatternFilterConfigDefaults:
    """Test PatternFilterConfig default values and construction."""

    def test_defaults_enabled(self):
        from backend.core.pattern_filter import PatternFilterConfig
        config = PatternFilterConfig.defaults()
        assert config.enabled is True

    def test_defaults_ranging_allowed_types(self):
        from backend.core.pattern_filter import PatternFilterConfig
        config = PatternFilterConfig.defaults()
        assert config.ranging_allowed_types == ("reversal",)

    def test_defaults_volatile_min_confidence(self):
        from backend.core.pattern_filter import PatternFilterConfig
        config = PatternFilterConfig.defaults()
        assert config.volatile_min_confidence == 70

    def test_frozen(self):
        from backend.core.pattern_filter import PatternFilterConfig
        config = PatternFilterConfig.defaults()
        with pytest.raises(AttributeError):
            config.enabled = False

    def test_custom_values(self):
        from backend.core.pattern_filter import PatternFilterConfig
        config = PatternFilterConfig(
            enabled=False,
            ranging_allowed_types=("reversal", "special"),
            volatile_min_confidence=75,
        )
        assert config.enabled is False
        assert config.ranging_allowed_types == ("reversal", "special")
        assert config.volatile_min_confidence == 75


class TestPatternFilterConfigFromDatabase:
    """Test PatternFilterConfig.from_database() loading."""

    def test_loads_all_params(self):
        from backend.core.pattern_filter import PatternFilterConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="pattern_filter_enabled", parameter_value="true", data_type="boolean"),
            MagicMock(parameter_name="pattern_filter_ranging_allowed_types", parameter_value="reversal,special", data_type="string"),
            MagicMock(parameter_name="pattern_filter_volatile_min_modifier", parameter_value="12", data_type="int"),
        ]

        config = PatternFilterConfig.from_database(mock_session)
        assert config.enabled is True
        assert config.ranging_allowed_types == ("reversal", "special")
        # modifier 12 + baseline 60 = 72
        assert config.volatile_min_confidence == 72

    def test_loads_disabled(self):
        from backend.core.pattern_filter import PatternFilterConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="pattern_filter_enabled", parameter_value="false", data_type="boolean"),
        ]

        config = PatternFilterConfig.from_database(mock_session)
        assert config.enabled is False

    def test_empty_result_returns_defaults(self):
        from backend.core.pattern_filter import PatternFilterConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        config = PatternFilterConfig.from_database(mock_session)
        assert config.enabled is True
        assert config.ranging_allowed_types == ("reversal",)
        assert config.volatile_min_confidence == 70

    def test_db_error_returns_defaults(self):
        from backend.core.pattern_filter import PatternFilterConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB connection error")

        config = PatternFilterConfig.from_database(mock_session)
        assert config.enabled is True

    def test_unknown_db_param_ignored(self):
        from backend.core.pattern_filter import PatternFilterConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="pattern_filter_enabled", parameter_value="false", data_type="boolean"),
            MagicMock(parameter_name="pattern_filter_unknown_future_param", parameter_value="42", data_type="int"),
        ]

        config = PatternFilterConfig.from_database(mock_session)
        assert config.enabled is False
        assert config.ranging_allowed_types == ("reversal",)
        assert config.volatile_min_confidence == 70

    def test_partial_result_uses_defaults_for_missing(self):
        from backend.core.pattern_filter import PatternFilterConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="pattern_filter_enabled", parameter_value="false", data_type="boolean"),
        ]

        config = PatternFilterConfig.from_database(mock_session)
        assert config.enabled is False
        assert config.ranging_allowed_types == ("reversal",)
        assert config.volatile_min_confidence == 70


# ═══════════════════════════════════════════════════════════════════════
# Task 2: Pattern Type Classification Map
# ═══════════════════════════════════════════════════════════════════════

class TestPatternTypeMap:
    """Test PATTERN_TYPE_MAP and get_pattern_type()."""

    def test_hammer_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Hammer") == "reversal"

    def test_shooting_star_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Shooting Star") == "reversal"

    def test_doji_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Doji") == "reversal"

    def test_marubozu_is_continuation(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Marubozu") == "continuation"

    def test_bullish_engulfing_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Bullish Engulfing") == "reversal"

    def test_bearish_engulfing_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Bearish Engulfing") == "reversal"

    def test_piercing_pattern_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Piercing Pattern") == "reversal"

    def test_dark_cloud_cover_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Dark Cloud Cover") == "reversal"

    def test_morning_star_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Morning Star") == "reversal"

    def test_evening_star_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Evening Star") == "reversal"

    def test_three_white_soldiers_is_continuation(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Three White Soldiers") == "continuation"

    def test_three_black_crows_is_continuation(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Three Black Crows") == "continuation"

    def test_double_top_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Double Top") == "reversal"

    def test_double_bottom_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Double Bottom") == "reversal"

    def test_head_and_shoulders_is_reversal(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Head & Shoulders") == "reversal"

    def test_triangle_breakout_is_breakout(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Triangle Breakout") == "breakout"

    def test_fake_breakout_is_special(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Fake Breakout") == "special"

    def test_all_patterns_covered(self):
        from backend.core.pattern_filter import PATTERN_TYPE_MAP
        expected_patterns = {
            "Hammer", "Shooting Star", "Doji", "Marubozu",
            "Bullish Engulfing", "Bearish Engulfing", "Piercing Pattern", "Dark Cloud Cover",
            "Morning Star", "Evening Star", "Three White Soldiers", "Three Black Crows",
            "Double Top", "Double Bottom", "Head & Shoulders",
            "Triangle Breakout", "Fake Breakout",
        }
        assert set(PATTERN_TYPE_MAP.keys()) == expected_patterns

    def test_unrecognized_pattern_returns_none(self):
        from backend.core.pattern_filter import get_pattern_type
        assert get_pattern_type("Unknown Pattern XYZ") is None

    def test_valid_type_values(self):
        from backend.core.pattern_filter import PATTERN_TYPE_MAP
        valid_types = {"reversal", "continuation", "breakout", "special"}
        for pattern_name, pattern_type in PATTERN_TYPE_MAP.items():
            assert pattern_type in valid_types, f"{pattern_name} has invalid type {pattern_type}"


# ═══════════════════════════════════════════════════════════════════════
# Task 3: PatternFilterResult and RegimePatternFilter
# ═══════════════════════════════════════════════════════════════════════

class TestPatternFilterResult:
    """Test PatternFilterResult frozen dataclass."""

    def test_creation(self):
        from backend.core.pattern_filter import PatternFilterResult
        result = PatternFilterResult(
            pattern_name="Hammer",
            pattern_type="reversal",
            regime="RANGING",
            allowed=True,
            reason=None,
        )
        assert result.pattern_name == "Hammer"
        assert result.pattern_type == "reversal"
        assert result.regime == "RANGING"
        assert result.allowed is True
        assert result.reason is None

    def test_frozen(self):
        from backend.core.pattern_filter import PatternFilterResult
        result = PatternFilterResult(
            pattern_name="Hammer",
            pattern_type="reversal",
            regime="RANGING",
            allowed=True,
            reason=None,
        )
        with pytest.raises(AttributeError):
            result.allowed = False

    def test_blocked_with_reason(self):
        from backend.core.pattern_filter import PatternFilterResult
        result = PatternFilterResult(
            pattern_name="Triangle Breakout",
            pattern_type="breakout",
            regime="RANGING",
            allowed=False,
            reason="Pattern type not allowed in RANGING regime",
        )
        assert result.allowed is False
        assert "RANGING" in result.reason


class TestRegimePatternFilterRanging:
    """Test RANGING regime filtering — blocks breakout and continuation."""

    def test_ranging_blocks_breakout(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Triangle Breakout", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is False
        assert result.reason is not None
        assert "RANGING" in result.reason

    def test_ranging_blocks_continuation(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Marubozu", confidence=60)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is False
        assert "RANGING" in result.reason

    def test_ranging_allows_reversal(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Hammer", confidence=55)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is True
        assert result.reason is None

    def test_ranging_allows_special(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Fake Breakout", confidence=85)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        # special is not in default ranging_allowed_types ("reversal" only)
        assert result.allowed is False

    def test_ranging_custom_allowed_types(self):
        from backend.core.pattern_filter import PatternFilterConfig, RegimePatternFilter
        config = PatternFilterConfig(
            enabled=True,
            ranging_allowed_types=("reversal", "special"),
            volatile_min_confidence=70,
        )
        filt = RegimePatternFilter(config=config)
        pattern = _make_pattern("Fake Breakout", confidence=85)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is True

    def test_ranging_blocks_three_white_soldiers(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Three White Soldiers", confidence=75)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is False

    def test_ranging_blocks_three_black_crows(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Three Black Crows", confidence=75)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is False


class TestRegimePatternFilterVolatile:
    """Test VOLATILE regime filtering — blocks low-confidence patterns."""

    def test_volatile_blocks_low_confidence(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Doji", confidence=40)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is False
        assert "VOLATILE" in result.reason

    def test_volatile_blocks_hammer(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Hammer", confidence=55)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is False

    def test_volatile_blocks_engulfing(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Bullish Engulfing", confidence=65)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is False

    def test_volatile_allows_morning_star(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Morning Star", confidence=75)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is True
        assert result.reason is None

    def test_volatile_allows_double_top(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Double Top", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is True

    def test_volatile_boundary_exactly_at_custom_threshold(self):
        """Confidence exactly at custom threshold should be allowed (>=)."""
        from backend.core.pattern_filter import PatternFilterConfig, RegimePatternFilter
        config = PatternFilterConfig(enabled=True, ranging_allowed_types=("reversal",), volatile_min_confidence=75)
        filt = RegimePatternFilter(config=config)
        pattern = _make_pattern("Morning Star", confidence=75)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is True

    def test_volatile_boundary_at_threshold(self):
        """Pattern at exactly volatile_min_confidence is allowed."""
        from backend.core.pattern_filter import PatternFilterConfig, RegimePatternFilter
        config = PatternFilterConfig(enabled=True, ranging_allowed_types=("reversal",), volatile_min_confidence=65)
        filt = RegimePatternFilter(config=config)
        pattern = _make_pattern("Bullish Engulfing", confidence=65)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is True

    def test_volatile_boundary_below_threshold(self):
        """Pattern 1 below volatile_min_confidence is blocked."""
        from backend.core.pattern_filter import PatternFilterConfig, RegimePatternFilter
        config = PatternFilterConfig(enabled=True, ranging_allowed_types=("reversal",), volatile_min_confidence=65)
        filt = RegimePatternFilter(config=config)
        pattern = _make_pattern("Marubozu", confidence=64)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is False

    def test_volatile_allows_fake_breakout(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Fake Breakout", confidence=85)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is True


class TestRegimePatternFilterTrendingNeutral:
    """Test TRENDING and NEUTRAL regimes — all patterns allowed."""

    def test_trending_allows_reversal(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Hammer", confidence=55)
        result = filt.evaluate(pattern, MarketRegime.TRENDING)
        assert result.allowed is True

    def test_trending_allows_continuation(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Marubozu", confidence=60)
        result = filt.evaluate(pattern, MarketRegime.TRENDING)
        assert result.allowed is True

    def test_trending_allows_breakout(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Triangle Breakout", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.TRENDING)
        assert result.allowed is True

    def test_trending_allows_special(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Fake Breakout", confidence=85)
        result = filt.evaluate(pattern, MarketRegime.TRENDING)
        assert result.allowed is True

    def test_trending_allows_low_confidence(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Doji", confidence=40)
        result = filt.evaluate(pattern, MarketRegime.TRENDING)
        assert result.allowed is True

    def test_neutral_allows_all(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Doji", confidence=40)
        result = filt.evaluate(pattern, MarketRegime.NEUTRAL)
        assert result.allowed is True

    def test_neutral_allows_breakout(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Triangle Breakout", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.NEUTRAL)
        assert result.allowed is True


class TestRegimePatternFilterDisabled:
    """Test disabled filter allows everything."""

    def test_disabled_allows_breakout_in_ranging(self):
        from backend.core.pattern_filter import PatternFilterConfig, RegimePatternFilter
        config = PatternFilterConfig(enabled=False, ranging_allowed_types=("reversal",), volatile_min_confidence=70)
        filt = RegimePatternFilter(config=config)
        pattern = _make_chart_pattern("Triangle Breakout", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is True

    def test_disabled_allows_low_confidence_in_volatile(self):
        from backend.core.pattern_filter import PatternFilterConfig, RegimePatternFilter
        config = PatternFilterConfig(enabled=False, ranging_allowed_types=("reversal",), volatile_min_confidence=70)
        filt = RegimePatternFilter(config=config)
        pattern = _make_pattern("Doji", confidence=40)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is True


class TestRegimePatternFilterUnrecognized:
    """Test unrecognized patterns are allowed with warning."""

    def test_unrecognized_allowed_in_ranging(self, caplog):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Unknown Magic Pattern", confidence=60)
        with caplog.at_level(logging.WARNING, logger="backend.core.pattern_filter"):
            result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is True
        assert result.pattern_type is None
        assert any("not classified" in r.message.lower() for r in caplog.records)

    def test_unrecognized_blocked_in_volatile(self, caplog):
        """Unrecognized patterns are blocked in VOLATILE regime for safety."""
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Alien Signal", confidence=30)
        with caplog.at_level(logging.WARNING, logger="backend.core.pattern_filter"):
            result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is False
        assert result.reason == "UNRECOGNIZED_PATTERN_IN_VOLATILE"


class TestRegimePatternFilterBatch:
    """Test evaluate_batch()."""

    def test_batch_filters_correctly(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        patterns = [
            _make_pattern("Hammer", confidence=55),          # reversal → allowed in RANGING
            _make_pattern("Marubozu", confidence=60),        # continuation → blocked in RANGING
            _make_chart_pattern("Triangle Breakout", confidence=80),  # breakout → blocked in RANGING
            _make_pattern("Morning Star", confidence=75),    # reversal → allowed in RANGING
        ]
        results = filt.evaluate_batch(patterns, MarketRegime.RANGING)
        assert len(results) == 4
        assert results[0].allowed is True   # Hammer
        assert results[1].allowed is False  # Marubozu
        assert results[2].allowed is False  # Triangle Breakout
        assert results[3].allowed is True   # Morning Star

    def test_batch_empty_list(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        results = filt.evaluate_batch([], MarketRegime.RANGING)
        assert results == []

    def test_batch_volatile_filters(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        patterns = [
            _make_pattern("Doji", confidence=40),            # blocked (< 70)
            _make_pattern("Morning Star", confidence=75),    # allowed (>= 70)
            _make_chart_pattern("Double Bottom", confidence=80),  # allowed (>= 70)
        ]
        results = filt.evaluate_batch(patterns, MarketRegime.VOLATILE)
        assert results[0].allowed is False
        assert results[1].allowed is True
        assert results[2].allowed is True


class TestRegimePatternFilterStats:
    """Test filter statistics tracking."""

    def test_stats_initially_empty(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        stats = filt.get_filter_stats()
        assert stats == {}

    def test_stats_count_blocks(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        # Block 2 in RANGING
        filt.evaluate(_make_pattern("Marubozu", confidence=60), MarketRegime.RANGING)
        filt.evaluate(_make_chart_pattern("Triangle Breakout", confidence=80), MarketRegime.RANGING)
        # Block 1 in VOLATILE
        filt.evaluate(_make_pattern("Doji", confidence=40), MarketRegime.VOLATILE)
        stats = filt.get_filter_stats()
        assert stats.get("RANGING", 0) == 2
        assert stats.get("VOLATILE", 0) == 1

    def test_stats_not_count_allowed(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        filt.evaluate(_make_pattern("Hammer", confidence=55), MarketRegime.RANGING)
        filt.evaluate(_make_pattern("Morning Star", confidence=75), MarketRegime.VOLATILE)
        stats = filt.get_filter_stats()
        assert stats == {}

    def test_reset_stats(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        filt.evaluate(_make_pattern("Marubozu", confidence=60), MarketRegime.RANGING)
        filt.reset_stats()
        stats = filt.get_filter_stats()
        assert stats == {}


class TestRegimePatternFilterLogging:
    """Test that blocked patterns log REGIME_PATTERN_MISMATCH."""

    def test_ranging_block_logs_reason(self, caplog):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Triangle Breakout", confidence=80)
        with caplog.at_level(logging.INFO, logger="backend.core.pattern_filter"):
            result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is False
        log_messages = " ".join(r.message for r in caplog.records)
        assert "REGIME_PATTERN_MISMATCH" in log_messages

    def test_volatile_block_logs_reason(self, caplog):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Doji", confidence=40)
        with caplog.at_level(logging.INFO, logger="backend.core.pattern_filter"):
            result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is False
        log_messages = " ".join(r.message for r in caplog.records)
        assert "REGIME_PATTERN_MISMATCH" in log_messages

    def test_block_log_includes_pattern_details(self, caplog):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_pattern("Marubozu", confidence=60)
        with caplog.at_level(logging.INFO, logger="backend.core.pattern_filter"):
            filt.evaluate(pattern, MarketRegime.RANGING)
        log_messages = " ".join(r.message for r in caplog.records)
        assert "Marubozu" in log_messages
        assert "continuation" in log_messages
        assert "RANGING" in log_messages

    def test_disabled_filter_logs(self, caplog):
        from backend.core.pattern_filter import PatternFilterConfig, RegimePatternFilter
        config = PatternFilterConfig(enabled=False, ranging_allowed_types=("reversal",), volatile_min_confidence=70)
        filt = RegimePatternFilter(config=config)
        with caplog.at_level(logging.INFO, logger="backend.core.pattern_filter"):
            filt.evaluate(_make_pattern("Marubozu", confidence=60), MarketRegime.RANGING)
        log_messages = " ".join(r.message for r in caplog.records)
        assert "disabled" in log_messages.lower()
        assert "Marubozu" in log_messages


class TestRegimePatternFilterChartPatterns:
    """Test filtering with ChartPatternResult specifically."""

    def test_chart_pattern_ranging_blocked(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Triangle Breakout", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is False
        assert result.pattern_type == "breakout"

    def test_chart_pattern_reversal_allowed_in_ranging(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Double Bottom", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.RANGING)
        assert result.allowed is True
        assert result.pattern_type == "reversal"

    def test_chart_pattern_volatile_high_confidence_allowed(self):
        from backend.core.pattern_filter import RegimePatternFilter
        filt = RegimePatternFilter()
        pattern = _make_chart_pattern("Head & Shoulders", confidence=80)
        result = filt.evaluate(pattern, MarketRegime.VOLATILE)
        assert result.allowed is True

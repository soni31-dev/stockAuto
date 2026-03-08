"""Tests for PatternConfig frozen dataclass and configurable thresholds.

Validates:
- PatternConfig.defaults() returns correct default values (AC #8)
- PatternConfig is frozen/immutable (AC #8)
- PatternDetector() with no args uses defaults (AC #11)
- PatternDetector(config=custom) uses custom values (AC #10)
- Custom config changes detection behavior (AC #10)
- from_database() loads values correctly (AC #9)
- from_database() falls back to defaults for missing params (AC #9)
- All existing tests pass unchanged with default config (AC #11)
"""

from dataclasses import FrozenInstanceError
from decimal import Decimal
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from backend.core.pattern_detector import (
    CandleData,
    Direction,
    PatternConfig,
    PatternDetector,
    PatternResult,
    # Module-level constants for comparison
    SMALL_BODY_MAX_RATIO,
    LONG_SHADOW_MIN_RATIO,
    SHORT_SHADOW_MAX_RATIO,
    DOJI_TOLERANCE,
    MARUBOZU_BODY_MIN_RATIO,
    HAMMER_CONFIDENCE,
    SHOOTING_STAR_CONFIDENCE,
    DOJI_CONFIDENCE,
    MARUBOZU_CONFIDENCE,
    BULLISH_ENGULFING_CONFIDENCE,
    BEARISH_ENGULFING_CONFIDENCE,
    PIERCING_PATTERN_CONFIDENCE,
    DARK_CLOUD_COVER_CONFIDENCE,
    PIERCING_PENETRATION_RATIO,
    MORNING_STAR_CONFIDENCE,
    EVENING_STAR_CONFIDENCE,
    THREE_WHITE_SOLDIERS_CONFIDENCE,
    THREE_BLACK_CROWS_CONFIDENCE,
    STAR_FIRST_BODY_MIN_RATIO,
    STAR_SMALL_BODY_RATIO,
    STAR_PENETRATION_RATIO,
    SOLDIERS_MIN_BODY_RATIO,
    DOUBLE_TOP_CONFIDENCE,
    DOUBLE_BOTTOM_CONFIDENCE,
    HEAD_AND_SHOULDERS_CONFIDENCE,
    TRIANGLE_BREAKOUT_CONFIDENCE,
    SWING_WINDOW_SIZE,
    PRICE_SIMILARITY_TOLERANCE,
    SHOULDER_HEIGHT_TOLERANCE,
    MIN_CHART_PATTERN_CANDLES,
    MAX_CHART_PATTERN_CANDLES,
    TRIANGLE_MIN_TOUCH_POINTS,
    FAKE_BREAKOUT_CONFIDENCE,
    FAKE_BREAKOUT_TOLERANCE,
)


class TestPatternConfigDefaults:
    """Tests for PatternConfig.defaults() classmethod."""

    def test_defaults_returns_pattern_config(self):
        config = PatternConfig.defaults()
        assert isinstance(config, PatternConfig)

    def test_defaults_single_candle_thresholds(self):
        config = PatternConfig.defaults()
        assert config.small_body_max_ratio == SMALL_BODY_MAX_RATIO
        assert config.long_shadow_min_ratio == LONG_SHADOW_MIN_RATIO
        assert config.short_shadow_max_ratio == SHORT_SHADOW_MAX_RATIO
        assert config.doji_tolerance == DOJI_TOLERANCE
        assert config.marubozu_body_min_ratio == MARUBOZU_BODY_MIN_RATIO

    def test_defaults_single_candle_confidence(self):
        config = PatternConfig.defaults()
        assert config.hammer_confidence == HAMMER_CONFIDENCE
        assert config.shooting_star_confidence == SHOOTING_STAR_CONFIDENCE
        assert config.doji_confidence == DOJI_CONFIDENCE
        assert config.marubozu_confidence == MARUBOZU_CONFIDENCE

    def test_defaults_dual_candle_confidence(self):
        config = PatternConfig.defaults()
        assert config.bullish_engulfing_confidence == BULLISH_ENGULFING_CONFIDENCE
        assert config.bearish_engulfing_confidence == BEARISH_ENGULFING_CONFIDENCE
        assert config.piercing_pattern_confidence == PIERCING_PATTERN_CONFIDENCE
        assert config.dark_cloud_cover_confidence == DARK_CLOUD_COVER_CONFIDENCE

    def test_defaults_dual_candle_thresholds(self):
        config = PatternConfig.defaults()
        assert config.piercing_penetration_ratio == PIERCING_PENETRATION_RATIO

    def test_defaults_triple_candle_confidence(self):
        config = PatternConfig.defaults()
        assert config.morning_star_confidence == MORNING_STAR_CONFIDENCE
        assert config.evening_star_confidence == EVENING_STAR_CONFIDENCE
        assert config.three_white_soldiers_confidence == THREE_WHITE_SOLDIERS_CONFIDENCE
        assert config.three_black_crows_confidence == THREE_BLACK_CROWS_CONFIDENCE

    def test_defaults_triple_candle_thresholds(self):
        config = PatternConfig.defaults()
        assert config.star_first_body_min_ratio == STAR_FIRST_BODY_MIN_RATIO
        assert config.star_small_body_ratio == STAR_SMALL_BODY_RATIO
        assert config.star_penetration_ratio == STAR_PENETRATION_RATIO
        assert config.soldiers_min_body_ratio == SOLDIERS_MIN_BODY_RATIO

    def test_defaults_chart_pattern_confidence(self):
        config = PatternConfig.defaults()
        assert config.double_top_confidence == DOUBLE_TOP_CONFIDENCE
        assert config.double_bottom_confidence == DOUBLE_BOTTOM_CONFIDENCE
        assert config.head_and_shoulders_confidence == HEAD_AND_SHOULDERS_CONFIDENCE
        assert config.triangle_breakout_confidence == TRIANGLE_BREAKOUT_CONFIDENCE

    def test_defaults_chart_pattern_thresholds(self):
        config = PatternConfig.defaults()
        assert config.swing_window_size == SWING_WINDOW_SIZE
        assert config.price_similarity_tolerance == PRICE_SIMILARITY_TOLERANCE
        assert config.shoulder_height_tolerance == SHOULDER_HEIGHT_TOLERANCE
        assert config.min_chart_pattern_candles == MIN_CHART_PATTERN_CANDLES
        assert config.max_chart_pattern_candles == MAX_CHART_PATTERN_CANDLES
        assert config.triangle_min_touch_points == TRIANGLE_MIN_TOUCH_POINTS

    def test_defaults_fake_breakout(self):
        config = PatternConfig.defaults()
        assert config.fake_breakout_confidence == FAKE_BREAKOUT_CONFIDENCE
        assert config.fake_breakout_tolerance == FAKE_BREAKOUT_TOLERANCE


class TestPatternConfigFrozen:
    """Tests that PatternConfig is immutable."""

    def test_cannot_modify_field(self):
        config = PatternConfig.defaults()
        with pytest.raises(FrozenInstanceError):
            config.hammer_confidence = 99

    def test_cannot_modify_decimal_field(self):
        config = PatternConfig.defaults()
        with pytest.raises(FrozenInstanceError):
            config.small_body_max_ratio = Decimal("0.99")

    def test_cannot_modify_int_field(self):
        config = PatternConfig.defaults()
        with pytest.raises(FrozenInstanceError):
            config.swing_window_size = 10


class TestPatternDetectorBackwardCompat:
    """Tests that PatternDetector() with no args works identically."""

    def test_no_args_creates_detector(self):
        detector = PatternDetector()
        assert hasattr(detector, "config")
        assert isinstance(detector.config, PatternConfig)

    def test_no_args_uses_defaults(self):
        detector = PatternDetector()
        expected = PatternConfig.defaults()
        assert detector.config == expected

    def test_detect_single_with_no_config(self):
        """PatternDetector() with no args produces same results as before."""
        detector = PatternDetector()
        candle = CandleData(
            open=Decimal("100.00"),
            high=Decimal("100.10"),
            low=Decimal("97.00"),
            close=Decimal("100.05"),
            volume=1000,
            symbol="RELIANCE",
            timeframe="5m",
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        results = detector.detect_single_patterns(candle)
        # This is a hammer-like candle — should detect Hammer
        hammers = [r for r in results if r.name == "Hammer"]
        assert len(hammers) == 1
        assert hammers[0].confidence == HAMMER_CONFIDENCE


class TestPatternDetectorCustomConfig:
    """Tests that PatternDetector(config=custom) uses custom values."""

    def test_custom_config_stored(self):
        custom = PatternConfig(
            small_body_max_ratio=Decimal("0.50"),
            long_shadow_min_ratio=Decimal("1.5"),
            short_shadow_max_ratio=Decimal("0.20"),
            doji_tolerance=Decimal("0.005"),
            marubozu_body_min_ratio=Decimal("0.85"),
            hammer_confidence=70,
            shooting_star_confidence=70,
            doji_confidence=50,
            marubozu_confidence=70,
            bullish_engulfing_confidence=75,
            bearish_engulfing_confidence=75,
            piercing_pattern_confidence=75,
            dark_cloud_cover_confidence=75,
            piercing_penetration_ratio=Decimal("0.6"),
            morning_star_confidence=80,
            evening_star_confidence=80,
            three_white_soldiers_confidence=80,
            three_black_crows_confidence=80,
            star_first_body_min_ratio=Decimal("0.40"),
            star_small_body_ratio=Decimal("0.25"),
            star_penetration_ratio=Decimal("0.6"),
            soldiers_min_body_ratio=Decimal("0.40"),
            double_top_confidence=85,
            double_bottom_confidence=85,
            head_and_shoulders_confidence=85,
            triangle_breakout_confidence=85,
            swing_window_size=3,
            price_similarity_tolerance=Decimal("0.02"),
            shoulder_height_tolerance=Decimal("0.03"),
            min_chart_pattern_candles=15,
            max_chart_pattern_candles=60,
            triangle_min_touch_points=3,
            fake_breakout_confidence=90,
            fake_breakout_tolerance=Decimal("0.003"),
        )
        detector = PatternDetector(config=custom)
        assert detector.config is custom
        assert detector.config.hammer_confidence == 70

    def test_custom_confidence_changes_result(self):
        """Custom hammer_confidence should appear in detection result."""
        custom = PatternConfig(
            hammer_confidence=99,
        )
        detector = PatternDetector(config=custom)
        # Hammer-like candle: long lower shadow, small body at top
        candle = CandleData(
            open=Decimal("100.00"),
            high=Decimal("100.10"),
            low=Decimal("97.00"),
            close=Decimal("100.05"),
            volume=1000,
            symbol="RELIANCE",
            timeframe="5m",
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        results = detector.detect_single_patterns(candle)
        hammers = [r for r in results if r.name == "Hammer"]
        assert len(hammers) == 1
        assert hammers[0].confidence == 99

    def test_custom_threshold_changes_detection(self):
        """Making threshold stricter should prevent detection."""
        # Default: small_body_max_ratio = 0.30
        # Make it 0.01 so nothing qualifies as small body → no hammer
        custom = PatternConfig(
            small_body_max_ratio=Decimal("0.01"),
        )
        detector = PatternDetector(config=custom)
        candle = CandleData(
            open=Decimal("100.00"),
            high=Decimal("100.10"),
            low=Decimal("97.00"),
            close=Decimal("100.05"),
            volume=1000,
            symbol="RELIANCE",
            timeframe="5m",
            timestamp=datetime(2026, 3, 8, 10, 0),
        )
        results = detector.detect_single_patterns(candle)
        hammers = [r for r in results if r.name == "Hammer"]
        assert len(hammers) == 0


class TestPatternConfigFromDatabase:
    """Tests for PatternConfig.from_database() classmethod."""

    def test_from_database_loads_values(self):
        """Mocked DB session returns custom values."""
        mock_session = MagicMock()
        # Simulate query result: list of rows with parameter_name, parameter_value, data_type
        mock_rows = [
            MagicMock(parameter_name="hammer_confidence", parameter_value="70", data_type="int"),
            MagicMock(parameter_name="small_body_max_ratio", parameter_value="0.40", data_type="float"),
            MagicMock(parameter_name="swing_window_size", parameter_value="3", data_type="int"),
        ]
        mock_session.execute.return_value.fetchall.return_value = mock_rows

        config = PatternConfig.from_database(mock_session)
        assert config.hammer_confidence == 70
        assert config.small_body_max_ratio == Decimal("0.40")
        assert config.swing_window_size == 3

    def test_from_database_falls_back_to_defaults(self):
        """Missing params in DB should use defaults."""
        mock_session = MagicMock()
        # Only one param in DB — rest should be defaults
        mock_rows = [
            MagicMock(parameter_name="hammer_confidence", parameter_value="70", data_type="int"),
        ]
        mock_session.execute.return_value.fetchall.return_value = mock_rows

        config = PatternConfig.from_database(mock_session)
        assert config.hammer_confidence == 70
        # Everything else should be default
        assert config.shooting_star_confidence == SHOOTING_STAR_CONFIDENCE
        assert config.small_body_max_ratio == SMALL_BODY_MAX_RATIO
        assert config.fake_breakout_confidence == FAKE_BREAKOUT_CONFIDENCE

    def test_from_database_empty_result(self):
        """Empty DB result should return all defaults."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        config = PatternConfig.from_database(mock_session)
        assert config == PatternConfig.defaults()

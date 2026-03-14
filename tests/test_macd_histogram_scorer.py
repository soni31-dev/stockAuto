"""Tests for MACD Histogram Acceleration Scorer — Story 13.3.

Tests acceleration scoring (increasing=15pts, flat=10pts, decreasing=5pts)
and crossover bonus (+5 if histogram crosses negative→positive).
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.indicators.macd_histogram_scorer import (
    MACDHistogramConfig,
    MACDHistogramResult,
    MACDHistogramScorer,
)


# ===========================================================================
# Task 1 — MACDHistogramConfig (AC #6)
# ===========================================================================

class TestMACDHistogramConfigDefaults:

    def test_defaults(self):
        cfg = MACDHistogramConfig.defaults()
        assert cfg.increasing_pts == 15
        assert cfg.flat_pts == 10
        assert cfg.decreasing_pts == 5
        assert cfg.crossover_bonus_pts == 5
        assert cfg.lookback == 3

    def test_frozen(self):
        cfg = MACDHistogramConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.increasing_pts = 20

    def test_from_database(self):
        rows = [
            SimpleNamespace(parameter_name="macd_histogram_increasing_pts", parameter_value="18"),
            SimpleNamespace(parameter_name="macd_histogram_flat_pts", parameter_value="12"),
            SimpleNamespace(parameter_name="macd_histogram_crossover_bonus_pts", parameter_value="7"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = MACDHistogramConfig.from_database(mock_session)
        assert cfg.increasing_pts == 18
        assert cfg.flat_pts == 12
        assert cfg.crossover_bonus_pts == 7
        assert cfg.decreasing_pts == 5  # default

    def test_from_database_error_fallback(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = MACDHistogramConfig.from_database(mock_session)
        assert cfg.increasing_pts == 15

    def test_from_database_empty_results(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        cfg = MACDHistogramConfig.from_database(mock_session)
        assert cfg.increasing_pts == 15  # defaults

    def test_from_database_invalid_value(self):
        rows = [
            SimpleNamespace(parameter_name="macd_histogram_increasing_pts", parameter_value="abc"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = MACDHistogramConfig.from_database(mock_session)
        assert cfg.increasing_pts == 15  # default


# ===========================================================================
# Task 2 — MACDHistogramResult (AC #8)
# ===========================================================================

class TestMACDHistogramResult:

    def test_field_access(self):
        result = MACDHistogramResult(
            symbol="RELIANCE", timeframe="5M",
            acceleration_score=15, crossover_score=5, total_score=20,
            histogram_value=0.5, acceleration_state="increasing",
            crossover_detected=True, trade_direction="LONG",
        )
        assert result.total_score == 20
        assert result.acceleration_state == "increasing"
        assert result.crossover_detected is True

    def test_frozen(self):
        result = MACDHistogramResult(
            symbol="X", timeframe="5M",
            acceleration_score=0, crossover_score=0, total_score=0,
            histogram_value=None, acceleration_state="none",
            crossover_detected=False, trade_direction="NONE",
        )
        with pytest.raises(AttributeError):
            result.total_score = 99


# ===========================================================================
# Task 3 — MACDHistogramScorer (AC #1-5, #7, #10)
# ===========================================================================

class TestIncreasingHistogram:
    """AC #1: Histogram increasing → 15 pts."""

    def test_increasing_long(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.8,
            previous_histogram_values=[0.3, 0.5, 0.6],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 15
        assert result.acceleration_state == "increasing"

    def test_increasing_from_small_values(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.2,
            previous_histogram_values=[0.05, 0.1, 0.15],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 15
        assert result.acceleration_state == "increasing"


class TestFlatHistogram:
    """AC #2: Histogram positive but flat → 10 pts."""

    def test_positive_flat(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.5,
            previous_histogram_values=[0.6, 0.55, 0.52],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 10
        assert result.acceleration_state == "flat"

    def test_positive_equal_to_earliest(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.5,
            previous_histogram_values=[0.5, 0.5, 0.5],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 10
        assert result.acceleration_state == "flat"


class TestDecreasingHistogram:
    """AC #3: Histogram negative or decreasing → 5 pts."""

    def test_negative_histogram(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=-0.3,
            previous_histogram_values=[-0.1, -0.15, -0.2],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 5
        assert result.acceleration_state == "decreasing"

    def test_zero_histogram(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.0,
            previous_histogram_values=[0.1, 0.05, 0.02],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 5
        assert result.acceleration_state == "decreasing"

    def test_negative_but_increasing(self):
        """Negative histogram even if increasing → decreasing (5 pts)."""
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=-0.1,
            previous_histogram_values=[-0.5, -0.3, -0.2],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 5
        assert result.acceleration_state == "decreasing"


class TestCrossoverBonus:
    """AC #4, #5: Crossover bonus +5 if aligned, 0 otherwise."""

    def test_bullish_crossover_long(self):
        """AC #4: Negative→positive crossover for LONG → +5 bonus."""
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.2,
            previous_histogram_values=[-0.3, -0.1, 0.05],
            trade_direction="LONG",
        )
        assert result.crossover_score == 5
        assert result.crossover_detected is True

    def test_bearish_crossover_short(self):
        """Positive→negative crossover for SHORT → +5 bonus."""
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=-0.2,
            previous_histogram_values=[0.3, 0.1, -0.05],
            trade_direction="SHORT",
        )
        assert result.crossover_score == 5
        assert result.crossover_detected is True

    def test_no_crossover(self):
        """AC #5: No crossover → 0 bonus."""
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.5,
            previous_histogram_values=[0.3, 0.4, 0.45],
            trade_direction="LONG",
        )
        assert result.crossover_score == 0
        assert result.crossover_detected is False

    def test_bullish_crossover_short_no_bonus(self):
        """Negative→positive for SHORT → no bonus (wrong direction)."""
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.2,
            previous_histogram_values=[-0.3, -0.1, 0.05],
            trade_direction="SHORT",
        )
        assert result.crossover_score == 0

    def test_crossover_total_score(self):
        """Crossover bonus adds to acceleration score."""
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.3,
            previous_histogram_values=[-0.2, -0.05, 0.1],
            trade_direction="LONG",
        )
        # Positive but flat (current 0.3 > earliest -0.2 → increasing,
        # but histogram is positive and increasing → 15pts)
        # Plus crossover bonus → total = acceleration + 5
        assert result.total_score == result.acceleration_score + 5


class TestNoneHistogram:
    """AC #7: None histogram → zero result."""

    def test_none_histogram(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(symbol="X", timeframe="5M", histogram_value=None)
        assert result.acceleration_score == 0
        assert result.crossover_score == 0
        assert result.total_score == 0
        assert result.acceleration_state == "none"
        assert result.histogram_value is None
        assert result.crossover_detected is False


class TestFallbackScoring:
    """AC #10: Fallback when no previous values."""

    def test_positive_no_history(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.5,
            previous_histogram_values=[],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 10  # flat
        assert result.acceleration_state == "flat"
        assert result.crossover_score == 0

    def test_negative_no_history(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=-0.3,
            previous_histogram_values=[],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 5  # decreasing
        assert result.acceleration_state == "decreasing"

    def test_none_previous_values(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.5,
            trade_direction="LONG",
        )
        assert result.acceleration_score == 10  # flat fallback
        assert result.crossover_score == 0


class TestCustomConfig:

    def test_custom_increasing_pts(self):
        cfg = MACDHistogramConfig(increasing_pts=20)
        scorer = MACDHistogramScorer(config=cfg)
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.8,
            previous_histogram_values=[0.3, 0.5, 0.6],
            trade_direction="LONG",
        )
        assert result.acceleration_score == 20

    def test_default_config_when_none(self):
        scorer = MACDHistogramScorer()
        assert scorer.config.increasing_pts == 15


class TestLookbackEnforced:
    """Verify lookback config slices previous values."""

    def test_lookback_slices_values(self):
        cfg = MACDHistogramConfig(lookback=3)
        scorer = MACDHistogramScorer(config=cfg)
        # 6 values: [0.8, 0.7, 0.6, 0.1, 0.2, 0.3] — last 3 are [0.1, 0.2, 0.3]
        # current=0.5 > earliest of last 3 (0.1) → increasing
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.5,
            previous_histogram_values=[0.8, 0.7, 0.6, 0.1, 0.2, 0.3],
            trade_direction="LONG",
        )
        assert result.acceleration_state == "increasing"
        assert result.acceleration_score == 15


class TestNoTradeDirection:

    def test_none_direction_no_crossover_bonus(self):
        scorer = MACDHistogramScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", histogram_value=0.2,
            previous_histogram_values=[-0.3, -0.1, 0.05],
            trade_direction="NONE",
        )
        assert result.crossover_score == 0


# ===========================================================================
# Task 4 — DimensionIntegrationEngine MACD normalizer update (AC #9)
# ===========================================================================

class TestMACDNormalizerUpdate:

    def test_macd_normalizer_max_is_20(self):
        from backend.core.dimension_integration_engine import _NORMALIZERS
        assert _NORMALIZERS["macd"]["max"] == 20

    def test_macd_20_normalizes_to_100(self):
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        engine = DimensionIntegrationEngine()
        result = engine.integrate(symbol="X", timeframe="5M", macd=20)
        assert result.dimension_breakdown["macd"] == 100.0

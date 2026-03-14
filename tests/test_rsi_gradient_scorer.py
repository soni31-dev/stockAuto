"""Tests for RSI Gradient Scorer — Story 13.2.

Tests zone scoring (50-60 optimal=15pts, 40-50/60-70 acceptable=10pts,
30-40 intermediate=7pts, <30/>70 extreme=5pts) and gradient bonus (+5 aligned).
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.indicators.rsi_gradient_scorer import (
    RSIGradientConfig,
    RSIGradientResult,
    RSIGradientScorer,
)


# ===========================================================================
# Task 1 — RSIGradientConfig (AC #7)
# ===========================================================================

class TestRSIGradientConfigDefaults:

    def test_defaults(self):
        cfg = RSIGradientConfig.defaults()
        assert cfg.optimal_min == 50
        assert cfg.optimal_max == 60
        assert cfg.optimal_pts == 15
        assert cfg.acceptable_pts == 10
        assert cfg.intermediate_pts == 7
        assert cfg.extreme_pts == 5
        assert cfg.gradient_bonus_pts == 5
        assert cfg.gradient_lookback == 3

    def test_frozen(self):
        cfg = RSIGradientConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.optimal_pts = 20

    def test_from_database(self):
        rows = [
            SimpleNamespace(parameter_name="rsi_gradient_optimal_min", parameter_value="48"),
            SimpleNamespace(parameter_name="rsi_gradient_optimal_max", parameter_value="62"),
            SimpleNamespace(parameter_name="rsi_gradient_optimal_pts", parameter_value="18"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = RSIGradientConfig.from_database(mock_session)
        assert cfg.optimal_min == 48
        assert cfg.optimal_max == 62
        assert cfg.optimal_pts == 18
        assert cfg.acceptable_pts == 10  # default

    def test_from_database_error_fallback(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = RSIGradientConfig.from_database(mock_session)
        assert cfg.optimal_pts == 15

    def test_from_database_invalid_value(self):
        rows = [
            SimpleNamespace(parameter_name="rsi_gradient_optimal_pts", parameter_value="abc"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = RSIGradientConfig.from_database(mock_session)
        assert cfg.optimal_pts == 15  # default


# ===========================================================================
# Task 2 — RSIGradientResult (AC #9)
# ===========================================================================

class TestRSIGradientResult:

    def test_field_access(self):
        result = RSIGradientResult(
            symbol="RELIANCE", timeframe="5M",
            zone_score=15, gradient_score=5, total_score=20,
            rsi_value=55.0, rsi_zone="optimal",
            gradient_direction="increasing", trade_direction="LONG",
        )
        assert result.total_score == 20
        assert result.rsi_zone == "optimal"
        assert result.gradient_direction == "increasing"

    def test_frozen(self):
        result = RSIGradientResult(
            symbol="X", timeframe="5M",
            zone_score=0, gradient_score=0, total_score=0,
            rsi_value=None, rsi_zone="none",
            gradient_direction="none", trade_direction="NONE",
        )
        with pytest.raises(AttributeError):
            result.total_score = 99


# ===========================================================================
# Task 3 — RSIGradientScorer (AC #1-6, #8)
# ===========================================================================

class TestOptimalZone:
    """AC #1: RSI 50-60 → 15 pts."""

    def test_rsi_55(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=55.0)
        assert result.zone_score == 15
        assert result.rsi_zone == "optimal"

    def test_rsi_50_boundary(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=50.0)
        assert result.zone_score == 15

    def test_rsi_60_boundary(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=60.0)
        assert result.zone_score == 15


class TestAcceptableZone:
    """AC #2: RSI 40-50 or 60-70 → 10 pts."""

    def test_rsi_45(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=45.0)
        assert result.zone_score == 10
        assert result.rsi_zone == "acceptable"

    def test_rsi_65(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=65.0)
        assert result.zone_score == 10
        assert result.rsi_zone == "acceptable"

    def test_rsi_40_boundary(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=40.0)
        assert result.zone_score == 10

    def test_rsi_70_boundary(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=70.0)
        assert result.zone_score == 10


class TestIntermediateZone:
    """AC #4: RSI 30-40 → 7 pts."""

    def test_rsi_35(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=35.0)
        assert result.zone_score == 7
        assert result.rsi_zone == "intermediate"

    def test_rsi_30_boundary(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=30.0)
        assert result.zone_score == 7


class TestExtremeZone:
    """AC #3: RSI <30 or >70 → 5 pts."""

    def test_rsi_20_oversold(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=20.0)
        assert result.zone_score == 5
        assert result.rsi_zone == "extreme"

    def test_rsi_80_overbought(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=80.0)
        assert result.zone_score == 5
        assert result.rsi_zone == "extreme"

    def test_rsi_29_99_just_below_30(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=29.99)
        assert result.zone_score == 5
        assert result.rsi_zone == "extreme"

    def test_rsi_70_01_just_above_70(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=70.01)
        assert result.zone_score == 5
        assert result.rsi_zone == "extreme"


class TestGradientBonus:
    """AC #5, #6: Gradient bonus +5 if aligned, 0 otherwise."""

    def test_increasing_long_bonus(self):
        scorer = RSIGradientScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=55.0,
            previous_rsi_values=[50.0, 52.0, 54.0],
            trade_direction="LONG",
        )
        assert result.gradient_score == 5
        assert result.gradient_direction == "increasing"
        assert result.total_score == 20  # 15 zone + 5 gradient

    def test_decreasing_short_bonus(self):
        scorer = RSIGradientScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=35.0,
            previous_rsi_values=[40.0, 38.0, 36.0],
            trade_direction="SHORT",
        )
        assert result.gradient_score == 5
        assert result.gradient_direction == "decreasing"

    def test_increasing_short_no_bonus(self):
        """AC #6: Gradient misalignment → no bonus."""
        scorer = RSIGradientScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=55.0,
            previous_rsi_values=[50.0, 52.0, 54.0],
            trade_direction="SHORT",
        )
        assert result.gradient_score == 0
        assert result.total_score == 15  # zone only

    def test_no_previous_values(self):
        scorer = RSIGradientScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=55.0,
            previous_rsi_values=[],
            trade_direction="LONG",
        )
        assert result.gradient_score == 0
        assert result.gradient_direction == "none"

    def test_flat_gradient_no_bonus(self):
        scorer = RSIGradientScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=55.0,
            previous_rsi_values=[55.0, 55.0, 55.0],
            trade_direction="LONG",
        )
        assert result.gradient_score == 0
        assert result.gradient_direction == "flat"


class TestNoneRSI:
    """AC #8: None RSI → zero result."""

    def test_none_rsi(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=None)
        assert result.zone_score == 0
        assert result.gradient_score == 0
        assert result.total_score == 0
        assert result.rsi_zone == "none"
        assert result.rsi_value is None


class TestCustomConfig:

    def test_custom_optimal_pts(self):
        cfg = RSIGradientConfig(optimal_pts=20)
        scorer = RSIGradientScorer(config=cfg)
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=55.0)
        assert result.zone_score == 20

    def test_default_config_when_none(self):
        scorer = RSIGradientScorer()
        assert scorer.config.optimal_pts == 15


class TestNoTradeDirection:

    def test_none_direction(self):
        scorer = RSIGradientScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=55.0,
            previous_rsi_values=[50.0, 52.0, 54.0],
            trade_direction="NONE",
        )
        assert result.gradient_score == 0


class TestGradientLookbackEnforced:
    """Review fix M1: Verify gradient_lookback slices previous values."""

    def test_lookback_slices_values(self):
        """Passing more values than lookback should only use last N."""
        cfg = RSIGradientConfig(gradient_lookback=3)
        scorer = RSIGradientScorer(config=cfg)
        # 6 values: [60, 58, 56, 50, 52, 54] — last 3 are [50, 52, 54]
        # current=55 > earliest of last 3 (50) → increasing
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=55.0,
            previous_rsi_values=[60.0, 58.0, 56.0, 50.0, 52.0, 54.0],
            trade_direction="LONG",
        )
        assert result.gradient_direction == "increasing"
        assert result.gradient_score == 5  # bonus granted

    def test_without_lookback_fix_would_be_decreasing(self):
        """Same data but lookback=6 would use first element (60) → decreasing."""
        cfg = RSIGradientConfig(gradient_lookback=6)
        scorer = RSIGradientScorer(config=cfg)
        result = scorer.score(
            symbol="X", timeframe="5M", rsi_value=55.0,
            previous_rsi_values=[60.0, 58.0, 56.0, 50.0, 52.0, 54.0],
            trade_direction="LONG",
        )
        assert result.gradient_direction == "decreasing"
        assert result.gradient_score == 0  # no bonus — direction mismatch


class TestFractionalBoundaries:
    """Review fix L1/L2: Fractional boundary tests."""

    def test_rsi_49_99_just_below_optimal(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=49.99)
        assert result.zone_score == 10
        assert result.rsi_zone == "acceptable"

    def test_rsi_39_99_just_below_acceptable(self):
        scorer = RSIGradientScorer()
        result = scorer.score(symbol="X", timeframe="5M", rsi_value=39.99)
        assert result.zone_score == 7
        assert result.rsi_zone == "intermediate"


class TestFromDatabaseExpanded:
    """Review fix L3: Test additional DB param mappings."""

    def test_from_database_gradient_bonus(self):
        rows = [
            SimpleNamespace(parameter_name="rsi_gradient_bonus_pts", parameter_value="8"),
            SimpleNamespace(parameter_name="rsi_gradient_intermediate_pts", parameter_value="9"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = RSIGradientConfig.from_database(mock_session)
        assert cfg.gradient_bonus_pts == 8
        assert cfg.intermediate_pts == 9
        assert cfg.optimal_pts == 15  # default unchanged


# ===========================================================================
# Task 4 — DimensionIntegrationEngine RSI normalizer update (AC #10)
# ===========================================================================

class TestRSINormalizerUpdate:

    def test_rsi_normalizer_max_is_20(self):
        from backend.core.dimension_integration_engine import _NORMALIZERS
        assert _NORMALIZERS["rsi"]["max"] == 20

    def test_rsi_20_normalizes_to_100(self):
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        engine = DimensionIntegrationEngine()
        result = engine.integrate(symbol="X", timeframe="5M", rsi=20)
        assert result.dimension_breakdown["rsi"] == 100.0

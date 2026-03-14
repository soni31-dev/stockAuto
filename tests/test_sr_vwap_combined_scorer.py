"""Tests for S/R + VWAP Combined Scorer — Story 13.4.

Tests combined scoring of S/R proximity (10pts), VWAP proximity (10pts),
and confluence bonus (+5pts), capped at max 15 pts.
"""

from unittest.mock import MagicMock
from types import SimpleNamespace

import pytest

from backend.core.indicators.sr_vwap_combined_scorer import (
    SRVWAPCombinedConfig,
    SRVWAPCombinedResult,
    SRVWAPCombinedScorer,
)


# ===========================================================================
# Task 1 — SRVWAPCombinedConfig (AC #8)
# ===========================================================================

class TestSRVWAPCombinedConfigDefaults:

    def test_defaults(self):
        cfg = SRVWAPCombinedConfig.defaults()
        assert cfg.sr_tolerance_pct == 0.003
        assert cfg.vwap_tolerance_pct == 0.003
        assert cfg.confluence_tolerance_pct == 0.005
        assert cfg.sr_proximity_pts == 10
        assert cfg.vwap_proximity_pts == 10
        assert cfg.confluence_bonus_pts == 5
        assert cfg.max_score == 15

    def test_frozen(self):
        cfg = SRVWAPCombinedConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.sr_tolerance_pct = 0.01

    def test_from_database(self):
        rows = [
            SimpleNamespace(parameter_name="sr_vwap_sr_tolerance_pct", parameter_value="0.005"),
            SimpleNamespace(parameter_name="sr_vwap_confluence_bonus_pts", parameter_value="7"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = SRVWAPCombinedConfig.from_database(mock_session)
        assert cfg.sr_tolerance_pct == 0.005
        assert cfg.confluence_bonus_pts == 7
        assert cfg.vwap_tolerance_pct == 0.003  # default

    def test_from_database_error_fallback(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = SRVWAPCombinedConfig.from_database(mock_session)
        assert cfg.sr_tolerance_pct == 0.003

    def test_from_database_empty_results(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        cfg = SRVWAPCombinedConfig.from_database(mock_session)
        assert cfg.sr_proximity_pts == 10  # defaults

    def test_from_database_invalid_value(self):
        rows = [
            SimpleNamespace(parameter_name="sr_vwap_sr_tolerance_pct", parameter_value="abc"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = SRVWAPCombinedConfig.from_database(mock_session)
        assert cfg.sr_tolerance_pct == 0.003  # default


# ===========================================================================
# Task 2 — SRVWAPCombinedResult (AC #12)
# ===========================================================================

class TestSRVWAPCombinedResult:

    def test_field_access(self):
        result = SRVWAPCombinedResult(
            symbol="RELIANCE", timeframe="5M",
            sr_score=10, vwap_score=10, confluence_score=5, total_score=15,
            price_near_sr=True, price_near_vwap=True, confluence_detected=True,
            nearest_sr_level=2500.0, vwap_value=2498.0, current_price=2499.5,
        )
        assert result.total_score == 15
        assert result.price_near_sr is True
        assert result.confluence_detected is True

    def test_frozen(self):
        result = SRVWAPCombinedResult(
            symbol="X", timeframe="5M",
            sr_score=0, vwap_score=0, confluence_score=0, total_score=0,
            price_near_sr=False, price_near_vwap=False, confluence_detected=False,
            nearest_sr_level=None, vwap_value=None, current_price=None,
        )
        with pytest.raises(AttributeError):
            result.total_score = 99


# ===========================================================================
# Task 3 — SRVWAPCombinedScorer (AC #1-7, #9-11)
# ===========================================================================

class TestSRProximity:
    """AC #1, #2: S/R proximity scoring."""

    def test_price_near_sr(self):
        """AC #1: Price within ±0.3% of S/R → 10 pts."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1002.0],  # 0.2% away
            vwap_value=None,
        )
        assert result.sr_score == 10
        assert result.price_near_sr is True

    def test_price_far_from_sr(self):
        """AC #2: Price NOT within ±0.3% → 0 pts."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1050.0],  # 5% away
            vwap_value=None,
        )
        assert result.sr_score == 0
        assert result.price_near_sr is False

    def test_price_exactly_at_sr(self):
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1000.0],
            vwap_value=None,
        )
        assert result.sr_score == 10
        assert result.price_near_sr is True

    def test_price_at_boundary_sr(self):
        """Price exactly at ±0.3% boundary → near S/R."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1003.0],  # exactly 0.3%
            vwap_value=None,
        )
        assert result.sr_score == 10
        assert result.price_near_sr is True

    def test_multiple_sr_levels_nearest_used(self):
        """First matching S/R level is used."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1050.0, 1001.0, 999.0],
            vwap_value=None,
        )
        assert result.sr_score == 10
        assert result.nearest_sr_level == 1001.0


class TestVWAPProximity:
    """AC #3, #4: VWAP proximity scoring."""

    def test_price_near_vwap(self):
        """AC #3: Price within ±0.3% of VWAP → 10 pts."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=None,
            vwap_value=1001.0,  # 0.1% away
        )
        assert result.vwap_score == 10
        assert result.price_near_vwap is True

    def test_price_far_from_vwap(self):
        """AC #4: Price NOT within ±0.3% → 0 pts."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=None,
            vwap_value=1050.0,  # 5% away
        )
        assert result.vwap_score == 0
        assert result.price_near_vwap is False

    def test_price_exactly_at_vwap(self):
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=None,
            vwap_value=1000.0,
        )
        assert result.vwap_score == 10
        assert result.price_near_vwap is True


class TestConfluenceBonus:
    """AC #5, #6: Confluence bonus when both S/R and VWAP align."""

    def test_confluence_detected(self):
        """AC #5: S/R within ±0.5% of VWAP, both scores > 0 → +5 pts."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1001.0],  # 0.1% from price, 0.1% from VWAP
            vwap_value=1002.0,   # 0.2% from price
        )
        assert result.sr_score == 10
        assert result.vwap_score == 10
        assert result.confluence_score == 5
        assert result.confluence_detected is True

    def test_no_confluence_sr_vwap_far(self):
        """AC #6: S/R and VWAP > ±0.5% apart → no confluence."""
        scorer = SRVWAPCombinedScorer()
        # Price=10000, S/R=9971 (0.29% from price), VWAP=10030 (0.30% from price)
        # Both near price, but S/R-VWAP distance = 59/10030 = 0.59% → no confluence
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=10000.0,
            sr_levels=[9971.0],
            vwap_value=10030.0,
        )
        assert result.sr_score == 10  # both score
        assert result.vwap_score == 10
        assert result.confluence_score == 0  # but no alignment
        assert result.confluence_detected is False

    def test_no_confluence_only_sr(self):
        """No confluence when only S/R scores (VWAP None)."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1001.0],
            vwap_value=None,
        )
        assert result.confluence_score == 0
        assert result.confluence_detected is False

    def test_no_confluence_only_vwap(self):
        """No confluence when only VWAP scores (no S/R)."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=None,
            vwap_value=1001.0,
        )
        assert result.confluence_score == 0
        assert result.confluence_detected is False

    def test_no_confluence_sr_vwap_aligned_but_price_far(self):
        """S/R and VWAP align with each other but price far from both → no bonus."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1050.0],  # 5% from price
            vwap_value=1051.0,   # 5.1% from price, but within 0.1% of S/R
        )
        assert result.sr_score == 0
        assert result.vwap_score == 0
        assert result.confluence_score == 0  # both scores are 0


class TestTotalScoreCap:
    """AC #7: Total capped at 15."""

    def test_both_near_with_confluence_capped(self):
        """S/R(10) + VWAP(10) + confluence(5) = 25, capped to 15."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1001.0],
            vwap_value=1001.5,
        )
        assert result.total_score == 15

    def test_both_near_no_confluence_capped(self):
        """S/R(10) + VWAP(10) = 20, capped to 15."""
        scorer = SRVWAPCombinedScorer()
        # Price=10000, S/R=9971 (0.29% away), VWAP=10030 (0.30% away)
        # S/R-VWAP distance = 59/10030 = 0.59% → no confluence
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=10000.0,
            sr_levels=[9971.0],
            vwap_value=10030.0,
        )
        assert result.sr_score == 10
        assert result.vwap_score == 10
        assert result.confluence_detected is False
        assert result.total_score == 15  # 10 + 10 capped

    def test_only_sr_not_capped(self):
        """S/R(10) only → 10, no cap needed."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1001.0],
            vwap_value=None,
        )
        assert result.total_score == 10


class TestNoneInputs:
    """AC #9: Graceful handling of None inputs."""

    def test_all_none(self):
        """Both VWAP None and S/R None → zero result."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=None, vwap_value=None,
        )
        assert result.total_score == 0
        assert result.sr_score == 0
        assert result.vwap_score == 0

    def test_price_none(self):
        """Current price None → zero result."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=None,
            sr_levels=[1000.0], vwap_value=1000.0,
        )
        assert result.total_score == 0

    def test_vwap_zero(self):
        """VWAP = 0 treated as None."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1001.0], vwap_value=0.0,
        )
        assert result.vwap_score == 0
        assert result.sr_score == 10  # S/R still works

    def test_sr_level_zero_skipped(self):
        """Zero S/R levels should be skipped."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[0.0, 1001.0],
            vwap_value=None,
        )
        assert result.sr_score == 10
        assert result.nearest_sr_level == 1001.0

    def test_empty_sr_levels(self):
        """Empty S/R list → no S/R score."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[], vwap_value=None,
        )
        assert result.sr_score == 0


class TestIndependentScoring:
    """AC #10, #11: Independent scoring."""

    def test_sr_scores_without_vwap(self):
        """AC #10: VWAP None but S/R available → sr_score = 10."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1001.0], vwap_value=None,
        )
        assert result.sr_score == 10
        assert result.vwap_score == 0
        assert result.total_score == 10

    def test_vwap_scores_without_sr(self):
        """AC #11: S/R empty but VWAP available → vwap_score = 10."""
        scorer = SRVWAPCombinedScorer()
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=None, vwap_value=1001.0,
        )
        assert result.vwap_score == 10
        assert result.sr_score == 0
        assert result.total_score == 10


class TestCustomConfig:

    def test_custom_tolerance(self):
        cfg = SRVWAPCombinedConfig(sr_tolerance_pct=0.01)  # 1%
        scorer = SRVWAPCombinedScorer(config=cfg)
        result = scorer.score(
            symbol="X", timeframe="5M", current_price=1000.0,
            sr_levels=[1008.0],  # 0.8% away — within 1% custom tolerance
            vwap_value=None,
        )
        assert result.sr_score == 10

    def test_default_config_when_none(self):
        scorer = SRVWAPCombinedScorer()
        assert scorer.config.sr_tolerance_pct == 0.003


# ===========================================================================
# Task 4 — DimensionIntegrationEngine sr_vwap normalizer verification (AC #13)
# ===========================================================================

class TestSRVWAPNormalizerUpdated:

    def test_sr_vwap_normalizer_max_is_20(self):
        from backend.core.dimension_integration_engine import _NORMALIZERS
        assert _NORMALIZERS["sr_vwap"]["max"] == 20

    def test_sr_vwap_20_normalizes_to_100(self):
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        engine = DimensionIntegrationEngine()
        result = engine.integrate(symbol="X", timeframe="5M", sr_vwap=20)
        assert result.dimension_breakdown["sr_vwap"] == 100.0

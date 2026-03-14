"""Tests for VWAP Pullback Detection with S/R Confluence Bonus (Story 9.3).

Tests VWAPPullbackConfig, VWAPPullbackResult, and VWAPPullbackScorer
covering pullback detection, S/R confluence, scoring, and edge cases.
"""

import logging
from dataclasses import FrozenInstanceError
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.indicators.vwap_pullback_scorer import (
    VWAPPullbackConfig,
    VWAPPullbackResult,
    VWAPPullbackScorer,
)


# ---------------------------------------------------------------------------
# Task 1: VWAPPullbackConfig tests
# ---------------------------------------------------------------------------

class TestVWAPPullbackConfig:
    """Tests for VWAPPullbackConfig frozen dataclass."""

    def test_defaults(self):
        cfg = VWAPPullbackConfig.defaults()
        assert cfg.pullback_tolerance_pct == 0.003
        assert cfg.sr_confluence_tolerance_pct == 0.005
        assert cfg.pullback_points == 10
        assert cfg.sr_confluence_bonus == 5
        assert cfg.max_score == 15

    def test_frozen_immutability(self):
        cfg = VWAPPullbackConfig.defaults()
        with pytest.raises(FrozenInstanceError):
            cfg.pullback_points = 20  # type: ignore[misc]

    def test_from_database_full(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="vwap_pullback_tolerance_pct", parameter_value="0.004"),
            MagicMock(parameter_name="vwap_sr_confluence_tolerance_pct", parameter_value="0.006"),
            MagicMock(parameter_name="vwap_pullback_points", parameter_value="12"),
            MagicMock(parameter_name="vwap_sr_confluence_bonus", parameter_value="3"),
            MagicMock(parameter_name="vwap_pullback_max_score", parameter_value="15"),
        ]
        cfg = VWAPPullbackConfig.from_database(session)
        assert cfg.pullback_tolerance_pct == 0.004
        assert cfg.sr_confluence_tolerance_pct == 0.006
        assert cfg.pullback_points == 12
        assert cfg.sr_confluence_bonus == 3
        assert cfg.max_score == 15

    def test_from_database_partial(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="vwap_pullback_points", parameter_value="8"),
        ]
        cfg = VWAPPullbackConfig.from_database(session)
        assert cfg.pullback_points == 8
        assert cfg.pullback_tolerance_pct == 0.003  # default

    def test_from_database_empty(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        cfg = VWAPPullbackConfig.from_database(session)
        assert cfg.pullback_points == 10  # all defaults

    def test_from_database_error_fallback(self):
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        cfg = VWAPPullbackConfig.from_database(session)
        assert cfg.pullback_points == 10  # defaults

    def test_from_database_invalid_value_uses_default(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="vwap_pullback_points", parameter_value="not_a_number"),
            MagicMock(parameter_name="vwap_sr_confluence_bonus", parameter_value="3"),
        ]
        cfg = VWAPPullbackConfig.from_database(session)
        assert cfg.pullback_points == 10  # default due to invalid
        assert cfg.sr_confluence_bonus == 3  # valid


# ---------------------------------------------------------------------------
# Task 2: VWAPPullbackResult tests
# ---------------------------------------------------------------------------

class TestVWAPPullbackResult:
    """Tests for VWAPPullbackResult frozen dataclass."""

    def test_create_with_all_fields(self):
        result = VWAPPullbackResult(
            symbol="RELIANCE", timeframe="5m",
            is_pullback=True, pullback_score=10,
            has_confluence=True, confluence_score=5,
            total_score=15, price_distance_pct=0.002,
            vwap_value=1000.0, matching_sr_level=Decimal("1002"),
        )
        assert result.symbol == "RELIANCE"
        assert result.total_score == 15
        assert result.matching_sr_level == Decimal("1002")

    def test_frozen_immutability(self):
        result = VWAPPullbackResult(
            symbol="TEST", timeframe="5m",
            is_pullback=False, pullback_score=0,
            has_confluence=False, confluence_score=0,
            total_score=0, price_distance_pct=None,
            vwap_value=None, matching_sr_level=None,
        )
        with pytest.raises(FrozenInstanceError):
            result.total_score = 10  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Task 3 / Task 6: Pullback detection tests
# ---------------------------------------------------------------------------

class TestPullbackDetection:
    """Tests for VWAP pullback detection (AC #1, #3)."""

    def test_price_within_tolerance_is_pullback(self):
        """Price within ±0.3% of VWAP → pullback (+10 pts)."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, price=1002 → 0.2% distance → pullback
        result = scorer.score("TEST", "5m", Decimal("1002"), 1000.0)
        assert result.is_pullback is True
        assert result.pullback_score == 10
        assert result.total_score == 10

    def test_price_outside_tolerance_no_pullback(self):
        """Price outside ±0.3% → no pullback (0 pts) (AC #3)."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, price=1010 → 1.0% distance → no pullback
        result = scorer.score("TEST", "5m", Decimal("1010"), 1000.0)
        assert result.is_pullback is False
        assert result.pullback_score == 0
        assert result.total_score == 0

    def test_price_below_vwap_pullback(self):
        """Price below VWAP within tolerance → pullback."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, price=998 → 0.2% distance → pullback
        result = scorer.score("TEST", "5m", Decimal("998"), 1000.0)
        assert result.is_pullback is True
        assert result.pullback_score == 10

    def test_price_exactly_at_vwap(self):
        """Price exactly at VWAP → always pullback (distance=0)."""
        scorer = VWAPPullbackScorer()
        result = scorer.score("TEST", "5m", Decimal("1000"), 1000.0)
        assert result.is_pullback is True
        assert result.price_distance_pct == pytest.approx(0.0)

    def test_boundary_exactly_at_tolerance_is_pullback(self):
        """Price at exactly ±0.3% of VWAP → pullback (inclusive, AC #1)."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, 0.3% = 3.0 → price=1003 is exactly at boundary
        result = scorer.score("TEST", "5m", Decimal("1003"), 1000.0)
        assert result.is_pullback is True
        assert result.pullback_score == 10
        assert result.price_distance_pct == pytest.approx(0.003)

    def test_boundary_just_outside_tolerance_no_pullback(self):
        """Price just outside ±0.3% → no pullback."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, price=1003.1 → 0.31% → no pullback
        result = scorer.score("TEST", "5m", Decimal("1003.1"), 1000.0)
        assert result.is_pullback is False
        assert result.pullback_score == 0


# ---------------------------------------------------------------------------
# Confluence tests
# ---------------------------------------------------------------------------

class TestConfluence:
    """Tests for S/R confluence bonus (AC #2, #4)."""

    def test_pullback_with_confluence(self):
        """Pullback + VWAP near S/R → +5 bonus (AC #2)."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, price=1002 (pullback), S/R at 1004 (0.4% from VWAP)
        result = scorer.score(
            "TEST", "5m", Decimal("1002"), 1000.0,
            sr_levels=[Decimal("1004")],
        )
        assert result.is_pullback is True
        assert result.has_confluence is True
        assert result.confluence_score == 5
        assert result.total_score == 15
        assert result.matching_sr_level == Decimal("1004")

    def test_pullback_without_sr_match(self):
        """Pullback + S/R too far → no confluence."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, S/R at 1020 (2.0% from VWAP)
        result = scorer.score(
            "TEST", "5m", Decimal("1002"), 1000.0,
            sr_levels=[Decimal("1020")],
        )
        assert result.is_pullback is True
        assert result.has_confluence is False
        assert result.confluence_score == 0
        assert result.total_score == 10

    def test_no_pullback_with_sr_match_no_bonus(self):
        """No pullback → no confluence bonus regardless of S/R (AC #3)."""
        scorer = VWAPPullbackScorer()
        # Price far from VWAP (no pullback), but S/R at VWAP
        result = scorer.score(
            "TEST", "5m", Decimal("1050"), 1000.0,
            sr_levels=[Decimal("1000")],
        )
        assert result.is_pullback is False
        assert result.has_confluence is False
        assert result.confluence_score == 0
        assert result.total_score == 0

    def test_multiple_sr_levels_first_match_only(self):
        """Multiple matching S/R → first match stored, bonus once (AC #4)."""
        scorer = VWAPPullbackScorer()
        # VWAP=1000, both S/R levels match
        result = scorer.score(
            "TEST", "5m", Decimal("1002"), 1000.0,
            sr_levels=[Decimal("1003"), Decimal("999")],
        )
        assert result.has_confluence is True
        assert result.confluence_score == 5  # not 10
        assert result.matching_sr_level == Decimal("1003")  # first match

    def test_pullback_empty_sr_list(self):
        """Pullback + empty S/R list → 10 pts, no confluence (AC #8)."""
        scorer = VWAPPullbackScorer()
        result = scorer.score("TEST", "5m", Decimal("1001"), 1000.0, sr_levels=[])
        assert result.is_pullback is True
        assert result.pullback_score == 10
        assert result.has_confluence is False
        assert result.confluence_score == 0
        assert result.total_score == 10

    def test_pullback_no_sr_argument(self):
        """Pullback + no sr_levels arg → 10 pts."""
        scorer = VWAPPullbackScorer()
        result = scorer.score("TEST", "5m", Decimal("1001"), 1000.0)
        assert result.total_score == 10

    def test_confluence_boundary_at_tolerance(self):
        """VWAP exactly at ±0.5% of S/R level → confluence (inclusive)."""
        scorer = VWAPPullbackScorer()
        # VWAP=199, S/R=200 → distance = |199-200|/200 = 1/200 = 0.005 = exactly 0.5%
        result = scorer.score(
            "TEST", "5m", Decimal("199"), 199.0,
            sr_levels=[Decimal("200")],
        )
        assert result.has_confluence is True
        assert result.price_distance_pct == pytest.approx(0.0)  # price exactly at VWAP

    def test_vwap_exactly_at_sr(self):
        """VWAP exactly at S/R → always confluence (AC #4)."""
        scorer = VWAPPullbackScorer()
        result = scorer.score(
            "TEST", "5m", Decimal("1000"), 1000.0,
            sr_levels=[Decimal("1000")],
        )
        assert result.has_confluence is True
        assert result.confluence_score == 5


# ---------------------------------------------------------------------------
# Score cap and edge cases
# ---------------------------------------------------------------------------

class TestScoreCap:
    """Tests for score capping (AC #9)."""

    def test_total_never_exceeds_max(self):
        """Total score capped at max_score (AC #9)."""
        # Use custom config with pullback=12 + confluence=8 = 20, but max=15
        cfg = VWAPPullbackConfig(
            pullback_tolerance_pct=0.003,
            sr_confluence_tolerance_pct=0.005,
            pullback_points=12,
            sr_confluence_bonus=8,
            max_score=15,
        )
        scorer = VWAPPullbackScorer(config=cfg)
        result = scorer.score(
            "TEST", "5m", Decimal("1001"), 1000.0,
            sr_levels=[Decimal("1001")],
        )
        assert result.total_score == 15  # capped

    def test_full_combo_equals_max(self):
        """Pullback (10) + confluence (5) = 15 = max."""
        scorer = VWAPPullbackScorer()
        result = scorer.score(
            "TEST", "5m", Decimal("1001"), 1000.0,
            sr_levels=[Decimal("1002")],
        )
        assert result.total_score == 15


class TestEdgeCases:
    """Tests for edge cases and null handling."""

    def test_vwap_none_returns_zero(self):
        """VWAP is None → total=0, is_pullback=False (AC #7)."""
        scorer = VWAPPullbackScorer()
        result = scorer.score("TEST", "5m", Decimal("1000"), None)
        assert result.total_score == 0
        assert result.is_pullback is False
        assert result.has_confluence is False
        assert result.price_distance_pct is None

    def test_vwap_none_logs_warning(self, caplog):
        """VWAP None → logs WARNING (AC #7)."""
        scorer = VWAPPullbackScorer()
        with caplog.at_level(logging.WARNING):
            scorer.score("TEST", "5m", Decimal("1000"), None)
        assert "VWAP unavailable" in caplog.text

    def test_vwap_zero_returns_zero(self):
        """VWAP is 0.0 → zero result (division by zero guard)."""
        scorer = VWAPPullbackScorer()
        result = scorer.score("TEST", "5m", Decimal("1000"), 0.0)
        assert result.total_score == 0
        assert result.is_pullback is False

    def test_vwap_zero_logs_warning(self, caplog):
        """VWAP 0.0 → logs WARNING."""
        scorer = VWAPPullbackScorer()
        with caplog.at_level(logging.WARNING):
            scorer.score("TEST", "5m", Decimal("1000"), 0.0)
        assert "VWAP is zero" in caplog.text

    def test_sr_level_zero_skipped(self):
        """Zero S/R level skipped (no division by zero)."""
        scorer = VWAPPullbackScorer()
        result = scorer.score(
            "TEST", "5m", Decimal("1001"), 1000.0,
            sr_levels=[Decimal("0"), Decimal("1002")],
        )
        # First S/R (0) skipped, second (1002) matches
        assert result.has_confluence is True
        assert result.matching_sr_level == Decimal("1002")

    def test_custom_config_values(self):
        """Non-default config values work correctly."""
        cfg = VWAPPullbackConfig(
            pullback_tolerance_pct=0.01,  # 1% tolerance
            sr_confluence_tolerance_pct=0.02,
            pullback_points=20,
            sr_confluence_bonus=10,
            max_score=30,
        )
        scorer = VWAPPullbackScorer(config=cfg)
        # Price at 1% distance from VWAP → pullback with wider tolerance
        result = scorer.score("TEST", "5m", Decimal("1010"), 1000.0)
        assert result.is_pullback is True
        assert result.pullback_score == 20

    def test_decimal_price_float_vwap_compatibility(self):
        """Decimal current_price + float vwap_value works correctly."""
        scorer = VWAPPullbackScorer()
        result = scorer.score("TEST", "5m", Decimal("100.50"), 100.45)
        assert result.price_distance_pct is not None
        assert result.price_distance_pct == pytest.approx(
            abs(100.50 - 100.45) / 100.45, rel=1e-6,
        )

    def test_symbol_timeframe_passthrough(self):
        """Symbol and timeframe are passed through to result."""
        scorer = VWAPPullbackScorer()
        result = scorer.score("INFY", "15m", Decimal("1500"), 1500.0)
        assert result.symbol == "INFY"
        assert result.timeframe == "15m"
        assert result.vwap_value == 1500.0

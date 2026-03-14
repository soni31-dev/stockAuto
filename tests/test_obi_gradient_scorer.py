"""Tests for OBIGradientScorer — Story 12.3.

Tests OBI gradient scoring with 3-component scoring (base + gradient + extreme),
stateful history, config loading, and edge cases.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.obi_gradient_scorer import (
    OBIGradientConfig,
    OBIGradientResult,
    OBIGradientScorer,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BASE_TS = 1000.0


def _ts(offset: float = 0.0) -> float:
    return _BASE_TS + offset


# ===========================================================================
# Task 5.1 — OBIGradientConfig (AC #8)
# ===========================================================================

class TestOBIGradientConfigDefaults:

    def test_defaults(self):
        cfg = OBIGradientConfig.defaults()
        assert cfg.strong_threshold == 0.3
        assert cfg.extreme_threshold == 0.6
        assert cfg.base_points == 15
        assert cfg.gradient_points == 10
        assert cfg.extreme_points == 5
        assert cfg.max_score == 30
        assert cfg.gradient_lookback_seconds == 5

    def test_frozen(self):
        cfg = OBIGradientConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.strong_threshold = 0.5

    def test_from_database(self):
        rows = [
            SimpleNamespace(parameter_name="obi_scoring_strong_threshold", parameter_value="0.4"),
            SimpleNamespace(parameter_name="obi_scoring_extreme_threshold", parameter_value="0.7"),
            SimpleNamespace(parameter_name="obi_scoring_base_points", parameter_value="20"),
            SimpleNamespace(parameter_name="obi_scoring_gradient_points", parameter_value="8"),
            SimpleNamespace(parameter_name="obi_scoring_extreme_points", parameter_value="3"),
            SimpleNamespace(parameter_name="obi_scoring_max_score", parameter_value="25"),
            SimpleNamespace(parameter_name="obi_scoring_gradient_lookback_seconds", parameter_value="10"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = OBIGradientConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.4
        assert cfg.extreme_threshold == 0.7
        assert cfg.base_points == 20
        assert cfg.gradient_points == 8
        assert cfg.extreme_points == 3
        assert cfg.max_score == 25
        assert cfg.gradient_lookback_seconds == 10

    def test_from_database_error_fallback(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = OBIGradientConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.3
        assert cfg.max_score == 30


# ===========================================================================
# Task 5.2 — LONG base score: OBI >= 0.3 → 15 pts (AC #1)
# ===========================================================================

class TestLongBaseScore:

    def test_long_base_score(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.5, _ts(), "LONG")
        assert result.base_score == 15
        assert result.obi_confirms_direction is True


# ===========================================================================
# Task 5.3 — SHORT base score: OBI <= -0.3 → 15 pts (AC #1)
# ===========================================================================

class TestShortBaseScore:

    def test_short_base_score(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", -0.5, _ts(), "SHORT")
        assert result.base_score == 15
        assert result.obi_confirms_direction is True


# ===========================================================================
# Task 5.4 — LONG no match: OBI < 0.3 → 0 pts (AC #6)
# ===========================================================================

class TestLongNoMatch:

    def test_long_no_match(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.2, _ts(), "LONG")
        assert result.total_score == 0
        assert result.reason == "no_direction_match"
        assert result.obi_confirms_direction is False


# ===========================================================================
# Task 5.5 — SHORT no match: OBI > -0.3 → 0 pts (AC #6)
# ===========================================================================

class TestShortNoMatch:

    def test_short_no_match(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", -0.2, _ts(), "SHORT")
        assert result.total_score == 0
        assert result.reason == "no_direction_match"


# ===========================================================================
# Task 5.6 — Gradient confirms LONG: OBI increasing → +10 pts (AC #2)
# ===========================================================================

class TestGradientConfirmsLong:

    def test_gradient_long(self):
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", 0.3, _ts(0), "LONG")
        result = scorer.update_and_score("SYM", 0.5, _ts(1), "LONG")
        assert result.gradient_confirms is True
        assert result.gradient_score == 10
        assert result.gradient_value == pytest.approx(0.2)


# ===========================================================================
# Task 5.7 — Gradient confirms SHORT: OBI decreasing → +10 pts (AC #2)
# ===========================================================================

class TestGradientConfirmsShort:

    def test_gradient_short(self):
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", -0.3, _ts(0), "SHORT")
        result = scorer.update_and_score("SYM", -0.5, _ts(1), "SHORT")
        assert result.gradient_confirms is True
        assert result.gradient_score == 10
        assert result.gradient_value == pytest.approx(-0.2)


# ===========================================================================
# Task 5.8 — Gradient does NOT confirm → 0 gradient pts (AC #2)
# ===========================================================================

class TestGradientNotConfirm:

    def test_gradient_flat(self):
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", 0.5, _ts(0), "LONG")
        result = scorer.update_and_score("SYM", 0.5, _ts(1), "LONG")
        assert result.gradient_confirms is False
        assert result.gradient_score == 0
        assert result.gradient_value == pytest.approx(0.0)

    def test_gradient_decreasing_for_long(self):
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", 0.5, _ts(0), "LONG")
        result = scorer.update_and_score("SYM", 0.3, _ts(1), "LONG")
        assert result.gradient_confirms is False
        assert result.gradient_score == 0


# ===========================================================================
# Task 5.9 — OBI extreme LONG: OBI >= 0.6 → +5 pts (AC #3)
# ===========================================================================

class TestExtremeLong:

    def test_extreme_long(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.7, _ts(), "LONG")
        assert result.is_extreme is True
        assert result.extreme_score == 5


# ===========================================================================
# Task 5.10 — OBI extreme SHORT: OBI <= -0.6 → +5 pts (AC #3)
# ===========================================================================

class TestExtremeShort:

    def test_extreme_short(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", -0.7, _ts(), "SHORT")
        assert result.is_extreme is True
        assert result.extreme_score == 5


# ===========================================================================
# Task 5.11 — Total score capped at 30 (AC #4)
# ===========================================================================

class TestScoreCap:

    def test_total_capped(self):
        scorer = OBIGradientScorer()
        # First call to build history
        scorer.update_and_score("SYM", 0.5, _ts(0), "LONG")
        # Second with extreme OBI and increasing gradient → 15+10+5=30
        result = scorer.update_and_score("SYM", 0.7, _ts(1), "LONG")
        assert result.total_score == 30
        assert result.base_score == 15
        assert result.gradient_score == 10
        assert result.extreme_score == 5


# ===========================================================================
# Task 5.12 — Result has all required fields (AC #5)
# ===========================================================================

class TestResultFields:

    def test_all_fields_present(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.5, _ts(), "LONG")
        assert hasattr(result, "symbol")
        assert hasattr(result, "obi_value")
        assert hasattr(result, "trade_direction")
        assert hasattr(result, "base_score")
        assert hasattr(result, "gradient_score")
        assert hasattr(result, "extreme_score")
        assert hasattr(result, "total_score")
        assert hasattr(result, "obi_confirms_direction")
        assert hasattr(result, "gradient_confirms")
        assert hasattr(result, "is_extreme")
        assert hasattr(result, "gradient_value")
        assert hasattr(result, "reason")
        assert result.symbol == "SYM"
        assert result.obi_value == 0.5
        assert result.trade_direction == "LONG"


# ===========================================================================
# Task 5.13 — Insufficient history → gradient=0 but base/extreme (AC #7)
# ===========================================================================

class TestInsufficientHistory:

    def test_first_call_no_gradient(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.7, _ts(), "LONG")
        assert result.base_score == 15
        assert result.gradient_score == 0
        assert result.gradient_confirms is False
        assert result.extreme_score == 5
        assert result.total_score == 20


# ===========================================================================
# Task 5.14 — Invalid trade direction → 0, reason="invalid_direction" (AC #9)
# ===========================================================================

class TestInvalidDirection:

    def test_none_direction(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.5, _ts(), "NONE")
        assert result.total_score == 0
        assert result.reason == "invalid_direction"

    def test_empty_direction(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.5, _ts(), "")
        assert result.total_score == 0
        assert result.reason == "invalid_direction"

    def test_garbage_direction(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.5, _ts(), "UP")
        assert result.total_score == 0
        assert result.reason == "invalid_direction"


# ===========================================================================
# Task 5.15 — Multi-symbol independence (AC #10)
# ===========================================================================

class TestMultiSymbol:

    def test_symbols_independent(self):
        scorer = OBIGradientScorer()
        scorer.update_and_score("A", 0.3, _ts(0), "LONG")
        scorer.update_and_score("B", -0.3, _ts(0), "SHORT")

        result_a = scorer.update_and_score("A", 0.5, _ts(1), "LONG")
        result_b = scorer.update_and_score("B", -0.5, _ts(1), "SHORT")

        assert result_a.gradient_confirms is True
        assert result_b.gradient_confirms is True
        assert result_a.gradient_value == pytest.approx(0.2)
        assert result_b.gradient_value == pytest.approx(-0.2)


# ===========================================================================
# Task 5.16 — Clear and clear_all operations (AC #11)
# ===========================================================================

class TestClearOperations:

    def test_clear_symbol(self):
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", 0.3, _ts(0), "LONG")
        scorer.clear("SYM")
        # After clear, first call again → no gradient
        result = scorer.update_and_score("SYM", 0.5, _ts(1), "LONG")
        assert result.gradient_confirms is False
        assert result.gradient_score == 0

    def test_clear_all(self):
        scorer = OBIGradientScorer()
        scorer.update_and_score("A", 0.3, _ts(0), "LONG")
        scorer.update_and_score("B", -0.3, _ts(0), "SHORT")
        scorer.clear_all()
        result_a = scorer.update_and_score("A", 0.5, _ts(1), "LONG")
        result_b = scorer.update_and_score("B", -0.5, _ts(1), "SHORT")
        assert result_a.gradient_score == 0
        assert result_b.gradient_score == 0


# ===========================================================================
# Task 5.17 — Custom config thresholds
# ===========================================================================

class TestCustomConfig:

    def test_custom_threshold(self):
        cfg = OBIGradientConfig(strong_threshold=0.5)
        scorer = OBIGradientScorer(config=cfg)
        # OBI=0.4 < 0.5 threshold → no match
        result = scorer.update_and_score("SYM", 0.4, _ts(), "LONG")
        assert result.total_score == 0
        assert result.reason == "no_direction_match"


# ===========================================================================
# Task 5.18 — Boundary: OBI exactly at strong_threshold (0.3) → base awarded
# ===========================================================================

class TestBoundaryStrongThreshold:

    def test_exactly_at_threshold(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.3, _ts(), "LONG")
        assert result.base_score == 15
        assert result.obi_confirms_direction is True


# ===========================================================================
# Task 5.19 — Boundary: OBI exactly at extreme_threshold (0.6) → extreme
# ===========================================================================

class TestBoundaryExtremeThreshold:

    def test_exactly_at_extreme(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.6, _ts(), "LONG")
        assert result.is_extreme is True
        assert result.extreme_score == 5


# ===========================================================================
# Task 5.20 — Case-insensitive trade_direction
# ===========================================================================

class TestCaseInsensitiveDirection:

    def test_lowercase_long(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", 0.5, _ts(), "long")
        assert result.trade_direction == "LONG"
        assert result.base_score == 15

    def test_mixed_case_short(self):
        scorer = OBIGradientScorer()
        result = scorer.update_and_score("SYM", -0.5, _ts(), "Short")
        assert result.trade_direction == "SHORT"
        assert result.base_score == 15


# ===========================================================================
# M3 review fix — Lookback window expiration
# ===========================================================================

class TestLookbackWindowExpiry:

    def test_old_entry_pruned_gradient_lost(self):
        """Entry >5s old is pruned; only 1 point remains → no gradient."""
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", 0.3, _ts(0), "LONG")
        # 6 seconds later → beyond 5-second lookback
        result = scorer.update_and_score("SYM", 0.5, _ts(6), "LONG")
        assert result.gradient_confirms is False
        assert result.gradient_score == 0
        assert result.base_score == 15  # base still awarded

    def test_entries_within_window_kept(self):
        """Entries within 5s window are retained for gradient."""
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", 0.3, _ts(0), "LONG")
        result = scorer.update_and_score("SYM", 0.5, _ts(4), "LONG")
        assert result.gradient_confirms is True
        assert result.gradient_score == 10


# ===========================================================================
# H2 review fix — Stale history pruned on non-match paths
# ===========================================================================

class TestStaleHistoryPruned:

    def test_prune_on_non_match_path(self):
        """History pruned even when direction doesn't match."""
        scorer = OBIGradientScorer()
        scorer.update_and_score("SYM", 0.5, _ts(0), "LONG")
        # Non-match call at t+6 should prune the t+0 entry
        scorer.update_and_score("SYM", 0.1, _ts(6), "LONG")
        # Now match again at t+7 — only 1 entry, no gradient
        result = scorer.update_and_score("SYM", 0.4, _ts(7), "LONG")
        assert result.gradient_confirms is False
        assert result.gradient_score == 0


# ===========================================================================
# Review fix — Partial DB config
# ===========================================================================

class TestPartialDBConfig:

    def test_only_threshold_in_db(self):
        rows = [
            SimpleNamespace(parameter_name="obi_scoring_strong_threshold", parameter_value="0.4"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = OBIGradientConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.4
        assert cfg.max_score == 30  # default

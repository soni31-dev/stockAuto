"""Tests for FII/DII Bias Classification (Story 8.2).

Tests cover: FIIDIIBias enum, FIIDIIBiasConfig, FIIDIIBiasResult,
FIIDIIBiasClassifier, FIIDIIBiasLog ORM model, alert formatting.
"""

from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Task 1: FIIDIIBias enum + FIIDIIBiasConfig tests
# ---------------------------------------------------------------------------
class TestFIIDIIBiasEnum:
    """Test FIIDIIBias enum values and string representation."""

    def test_all_six_values_exist(self):
        from backend.core.fii_dii_bias import FIIDIIBias

        assert FIIDIIBias.BULLISH_STRONG == "BULLISH_STRONG"
        assert FIIDIIBias.BULLISH == "BULLISH"
        assert FIIDIIBias.BEARISH_STRONG == "BEARISH_STRONG"
        assert FIIDIIBias.BEARISH == "BEARISH"
        assert FIIDIIBias.CHOPPY == "CHOPPY"
        assert FIIDIIBias.NEUTRAL == "NEUTRAL"

    def test_enum_is_str_subclass(self):
        from backend.core.fii_dii_bias import FIIDIIBias

        assert isinstance(FIIDIIBias.BULLISH, str)

    def test_enum_has_six_members(self):
        from backend.core.fii_dii_bias import FIIDIIBias

        assert len(FIIDIIBias) == 6


class TestFIIDIIBiasConfig:
    """Test FIIDIIBiasConfig frozen dataclass."""

    def test_defaults(self):
        from backend.core.fii_dii_bias import FIIDIIBiasConfig

        config = FIIDIIBiasConfig.defaults()
        assert config.lookback_days == 5
        assert config.strong_consecutive_days == 5
        assert config.strong_cumulative_cr == 5000.0
        assert config.persistence_days == 2
        assert config.choppy_divergence_pct == 0.60

    def test_frozen_immutability(self):
        from backend.core.fii_dii_bias import FIIDIIBiasConfig

        config = FIIDIIBiasConfig.defaults()
        with pytest.raises(AttributeError):
            config.lookback_days = 10  # type: ignore[misc]

    def test_from_database_with_all_params(self):
        from backend.core.fii_dii_bias import FIIDIIBiasConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="fii_bias_lookback_days", parameter_value="7", data_type="int"),
            MagicMock(parameter_name="fii_bias_strong_consecutive_days", parameter_value="6", data_type="int"),
            MagicMock(parameter_name="fii_bias_strong_cumulative_cr", parameter_value="6000.0", data_type="float"),
            MagicMock(parameter_name="fii_bias_persistence_days", parameter_value="3", data_type="int"),
            MagicMock(parameter_name="fii_bias_choppy_divergence_pct", parameter_value="0.70", data_type="float"),
        ]
        config = FIIDIIBiasConfig.from_database(mock_session)
        assert config.lookback_days == 7
        assert config.strong_consecutive_days == 6
        assert config.strong_cumulative_cr == 6000.0
        assert config.persistence_days == 3
        assert config.choppy_divergence_pct == 0.70

    def test_from_database_partial_params(self):
        from backend.core.fii_dii_bias import FIIDIIBiasConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="fii_bias_lookback_days", parameter_value="8", data_type="int"),
        ]
        config = FIIDIIBiasConfig.from_database(mock_session)
        assert config.lookback_days == 8
        # Others should be defaults
        assert config.strong_consecutive_days == 5
        assert config.persistence_days == 2

    def test_from_database_empty_returns_defaults(self):
        from backend.core.fii_dii_bias import FIIDIIBiasConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = FIIDIIBiasConfig.from_database(mock_session)
        assert config.lookback_days == 5

    def test_from_database_exception_returns_defaults(self):
        from backend.core.fii_dii_bias import FIIDIIBiasConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = FIIDIIBiasConfig.from_database(mock_session)
        assert config.lookback_days == 5

    def test_from_database_invalid_value_uses_default(self):
        from backend.core.fii_dii_bias import FIIDIIBiasConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="fii_bias_lookback_days", parameter_value="not_int", data_type="int"),
        ]
        config = FIIDIIBiasConfig.from_database(mock_session)
        assert config.lookback_days == 5  # fallback to default


# ---------------------------------------------------------------------------
# Task 2: FIIDIIBiasResult tests
# ---------------------------------------------------------------------------
class TestFIIDIIBiasResult:
    """Test FIIDIIBiasResult frozen dataclass."""

    def test_create_result(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasResult

        result = FIIDIIBiasResult(
            bias_date=date(2026, 3, 10),
            fii_bias=FIIDIIBias.BULLISH,
            dii_bias=FIIDIIBias.BULLISH,
            combined_bias=FIIDIIBias.BULLISH,
            fii_consecutive_days=4,
            fii_cumulative_net_cr=Decimal("3500.00"),
            dii_consecutive_days=3,
            dii_cumulative_net_cr=Decimal("2000.00"),
            is_confirmed=True,
            effective_bias=FIIDIIBias.BULLISH,
            error_reason=None,
        )
        assert result.bias_date == date(2026, 3, 10)
        assert result.combined_bias == FIIDIIBias.BULLISH
        assert result.fii_consecutive_days == 4
        assert result.is_confirmed is True
        assert result.effective_bias == FIIDIIBias.BULLISH
        assert result.error_reason is None

    def test_frozen_immutability(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasResult

        result = FIIDIIBiasResult(
            bias_date=date(2026, 3, 10),
            fii_bias=FIIDIIBias.NEUTRAL,
            dii_bias=FIIDIIBias.NEUTRAL,
            combined_bias=FIIDIIBias.NEUTRAL,
            fii_consecutive_days=0,
            fii_cumulative_net_cr=Decimal("0"),
            dii_consecutive_days=0,
            dii_cumulative_net_cr=Decimal("0"),
            is_confirmed=False,
            effective_bias=FIIDIIBias.NEUTRAL,
            error_reason=None,
        )
        with pytest.raises(AttributeError):
            result.combined_bias = FIIDIIBias.BULLISH  # type: ignore[misc]

    def test_result_with_error(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasResult

        result = FIIDIIBiasResult(
            bias_date=date(2026, 3, 10),
            fii_bias=FIIDIIBias.NEUTRAL,
            dii_bias=FIIDIIBias.NEUTRAL,
            combined_bias=FIIDIIBias.NEUTRAL,
            fii_consecutive_days=0,
            fii_cumulative_net_cr=Decimal("0"),
            dii_consecutive_days=0,
            dii_cumulative_net_cr=Decimal("0"),
            is_confirmed=False,
            effective_bias=FIIDIIBias.NEUTRAL,
            error_reason="INSUFFICIENT_DATA",
        )
        assert result.error_reason == "INSUFFICIENT_DATA"


# ---------------------------------------------------------------------------
# Task 3: FIIDIIBiasClassifier engine tests
# ---------------------------------------------------------------------------
def _make_row(fii_net, dii_net, data_date=None):
    """Helper to create mock FIIDIIData rows."""
    from datetime import date as d
    from decimal import Decimal

    row = MagicMock()
    row.fii_net_cr = Decimal(str(fii_net))
    row.dii_net_cr = Decimal(str(dii_net))
    row.data_date = data_date or d(2026, 3, 10)
    return row


class TestConsecutiveCounting:
    """Test _count_consecutive_positive and _count_consecutive_negative."""

    def test_all_positive(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        nets = [Decimal("100"), Decimal("200"), Decimal("300")]
        assert classifier._count_consecutive_positive(nets) == 3

    def test_all_negative(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        nets = [Decimal("-100"), Decimal("-200"), Decimal("-300")]
        assert classifier._count_consecutive_negative(nets) == 3

    def test_mixed_counts_from_end(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        nets = [Decimal("-100"), Decimal("200"), Decimal("300")]
        assert classifier._count_consecutive_positive(nets) == 2
        assert classifier._count_consecutive_negative(nets) == 0

    def test_single_day(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        assert classifier._count_consecutive_positive([Decimal("100")]) == 1
        assert classifier._count_consecutive_negative([Decimal("-100")]) == 1

    def test_empty_list(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        assert classifier._count_consecutive_positive([]) == 0
        assert classifier._count_consecutive_negative([]) == 0

    def test_zero_breaks_streak(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        nets = [Decimal("100"), Decimal("0"), Decimal("300")]
        assert classifier._count_consecutive_positive(nets) == 1


class TestDivergenceDetection:
    """Test _detect_divergence method."""

    def test_divergent_fii_positive_dii_negative(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(choppy_divergence_pct=0.60)
        classifier = FIIDIIBiasClassifier(config)
        from decimal import Decimal
        fii = [Decimal("100"), Decimal("200"), Decimal("300"), Decimal("400"), Decimal("500")]
        dii = [Decimal("-100"), Decimal("-200"), Decimal("-300"), Decimal("-400"), Decimal("-500")]
        assert classifier._detect_divergence(fii, dii) is True

    def test_same_direction_not_divergent(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        fii = [Decimal("100"), Decimal("200"), Decimal("300")]
        dii = [Decimal("100"), Decimal("200"), Decimal("300")]
        assert classifier._detect_divergence(fii, dii) is False

    def test_partial_divergence_below_threshold(self):
        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(choppy_divergence_pct=0.60)
        classifier = FIIDIIBiasClassifier(config)
        from decimal import Decimal
        # 2/5 = 40% divergent, below 60% threshold
        fii = [Decimal("100"), Decimal("200"), Decimal("-100"), Decimal("400"), Decimal("500")]
        dii = [Decimal("100"), Decimal("-200"), Decimal("100"), Decimal("400"), Decimal("500")]
        assert classifier._detect_divergence(fii, dii) is False


class TestSingleFlowClassification:
    """Test _classify_single_flow method.

    Signature: _classify_single_flow(consec_pos, consec_neg, cumulative)
    """

    def test_bullish_strong(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(strong_consecutive_days=5, strong_cumulative_cr=5000.0)
        classifier = FIIDIIBiasClassifier(config)
        from decimal import Decimal
        assert classifier._classify_single_flow(5, 0, Decimal("6000")) == FIIDIIBias.BULLISH_STRONG

    def test_bullish_by_consecutive(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        assert classifier._classify_single_flow(3, 0, Decimal("2000")) == FIIDIIBias.BULLISH

    def test_bullish_by_cumulative(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        # cumulative > 3000 → BULLISH even if consecutive < 3
        assert classifier._classify_single_flow(2, 0, Decimal("3500")) == FIIDIIBias.BULLISH

    def test_bearish_strong(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(strong_consecutive_days=5, strong_cumulative_cr=5000.0)
        classifier = FIIDIIBiasClassifier(config)
        from decimal import Decimal
        assert classifier._classify_single_flow(0, 5, Decimal("-6000")) == FIIDIIBias.BEARISH_STRONG

    def test_bearish_by_consecutive(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        assert classifier._classify_single_flow(0, 3, Decimal("-2000")) == FIIDIIBias.BEARISH

    def test_bearish_by_cumulative(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        assert classifier._classify_single_flow(0, 2, Decimal("-3500")) == FIIDIIBias.BEARISH

    def test_neutral_below_thresholds(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        assert classifier._classify_single_flow(1, 0, Decimal("500")) == FIIDIIBias.NEUTRAL

    def test_bullish_strong_needs_both_conditions(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(strong_consecutive_days=5, strong_cumulative_cr=5000.0)
        classifier = FIIDIIBiasClassifier(config)
        from decimal import Decimal
        # 5 positive consecutive but cumulative below strong threshold → BULLISH
        assert classifier._classify_single_flow(5, 0, Decimal("4000")) == FIIDIIBias.BULLISH

    def test_positive_streak_negative_cumulative_returns_bullish(self):
        """H1 regression: 3 positive days with negative overall cumulative must be BULLISH."""
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        # 3 consecutive positive days but cumulative is -500 (prior days very negative)
        assert classifier._classify_single_flow(3, 0, Decimal("-500")) == FIIDIIBias.BULLISH

    def test_negative_streak_positive_cumulative_returns_bearish(self):
        """H1 regression: 3 negative days with positive overall cumulative must be BEARISH."""
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        from decimal import Decimal
        # 3 consecutive negative days but cumulative is +500 (prior days very positive)
        assert classifier._classify_single_flow(0, 3, Decimal("500")) == FIIDIIBias.BEARISH


class TestCombineBiases:
    """Test _combine_biases method."""

    def test_both_bullish_takes_weaker(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier._combine_biases(FIIDIIBias.BULLISH_STRONG, FIIDIIBias.BULLISH, False)
        assert result == FIIDIIBias.BULLISH

    def test_both_bearish_takes_weaker(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier._combine_biases(FIIDIIBias.BEARISH_STRONG, FIIDIIBias.BEARISH, False)
        assert result == FIIDIIBias.BEARISH

    def test_divergent_returns_choppy(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier._combine_biases(FIIDIIBias.BULLISH, FIIDIIBias.BEARISH, True)
        assert result == FIIDIIBias.CHOPPY

    def test_one_directed_one_neutral(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier._combine_biases(FIIDIIBias.BULLISH, FIIDIIBias.NEUTRAL, False)
        assert result == FIIDIIBias.BULLISH

    def test_both_neutral(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier._combine_biases(FIIDIIBias.NEUTRAL, FIIDIIBias.NEUTRAL, False)
        assert result == FIIDIIBias.NEUTRAL

    def test_opposite_without_divergence_flag_still_choppy(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        # One bullish, one bearish but divergence flag False → still CHOPPY
        result = classifier._combine_biases(FIIDIIBias.BULLISH, FIIDIIBias.BEARISH, False)
        assert result == FIIDIIBias.CHOPPY

    def test_both_bullish_strong(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier._combine_biases(FIIDIIBias.BULLISH_STRONG, FIIDIIBias.BULLISH_STRONG, False)
        assert result == FIIDIIBias.BULLISH_STRONG

    def test_both_bearish_strong(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier._combine_biases(FIIDIIBias.BEARISH_STRONG, FIIDIIBias.BEARISH_STRONG, False)
        assert result == FIIDIIBias.BEARISH_STRONG


class TestPersistence:
    """Test anti-whipsaw persistence tracking."""

    def test_confirmed_after_n_days(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(persistence_days=2, lookback_days=5, strong_consecutive_days=5)
        classifier = FIIDIIBiasClassifier(config)

        # 5 positive days → BULLISH
        rows = [_make_row(1000, 500, date(2026, 3, d)) for d in range(6, 11)]

        # First classify → not yet confirmed (persistence_days=2)
        r1 = classifier.classify(rows)
        assert r1.is_confirmed is False
        assert r1.effective_bias == FIIDIIBias.NEUTRAL

        # Second classify → now confirmed
        r2 = classifier.classify(rows)
        assert r2.is_confirmed is True
        assert r2.effective_bias == r2.combined_bias

    def test_reset_on_bias_change(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(persistence_days=2, lookback_days=3, strong_consecutive_days=5)
        classifier = FIIDIIBiasClassifier(config)

        bullish_rows = [_make_row(1000, 500, date(2026, 3, d)) for d in range(8, 11)]
        bearish_rows = [_make_row(-1000, -500, date(2026, 3, d)) for d in range(8, 11)]

        # Two bullish → confirmed
        classifier.classify(bullish_rows)
        r2 = classifier.classify(bullish_rows)
        assert r2.is_confirmed is True

        # Switch to bearish → persistence resets
        r3 = classifier.classify(bearish_rows)
        assert r3.is_confirmed is False
        assert r3.effective_bias == FIIDIIBias.NEUTRAL

    def test_get_current_bias(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(persistence_days=2, lookback_days=3, strong_consecutive_days=5)
        classifier = FIIDIIBiasClassifier(config)

        assert classifier.get_current_bias() == FIIDIIBias.NEUTRAL

        rows = [_make_row(1000, 500, date(2026, 3, d)) for d in range(8, 11)]
        classifier.classify(rows)
        classifier.classify(rows)  # confirmed

        assert classifier.get_current_bias() != FIIDIIBias.NEUTRAL

    def test_reset_clears_state(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(persistence_days=2, lookback_days=3, strong_consecutive_days=5)
        classifier = FIIDIIBiasClassifier(config)

        rows = [_make_row(1000, 500, date(2026, 3, d)) for d in range(8, 11)]
        classifier.classify(rows)
        classifier.classify(rows)

        classifier.reset()
        assert classifier.get_current_bias() == FIIDIIBias.NEUTRAL

    def test_persistence_days_1_confirms_immediately(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(persistence_days=1, lookback_days=3, strong_consecutive_days=5)
        classifier = FIIDIIBiasClassifier(config)

        rows = [_make_row(1000, 500, date(2026, 3, d)) for d in range(8, 11)]
        r = classifier.classify(rows)
        assert r.is_confirmed is True


class TestClassifyIntegration:
    """Test full classify() method with various data patterns."""

    def test_insufficient_data_returns_neutral_with_error(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(lookback_days=5)
        classifier = FIIDIIBiasClassifier(config)

        # Only 2 rows, need 5
        rows = [_make_row(1000, 500, date(2026, 3, d)) for d in range(9, 11)]
        result = classifier.classify(rows)
        assert result.combined_bias == FIIDIIBias.NEUTRAL
        assert result.error_reason == "INSUFFICIENT_DATA"

    def test_empty_rows_returns_neutral(self):
        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        classifier = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults())
        result = classifier.classify([])
        assert result.combined_bias == FIIDIIBias.NEUTRAL
        assert result.error_reason == "INSUFFICIENT_DATA"

    def test_all_zeros_returns_neutral(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(lookback_days=5, persistence_days=1)
        classifier = FIIDIIBiasClassifier(config)
        rows = [_make_row(0, 0, date(2026, 3, d)) for d in range(6, 11)]
        result = classifier.classify(rows)
        assert result.combined_bias == FIIDIIBias.NEUTRAL

    def test_choppy_fii_dii_divergent(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(
            lookback_days=5,
            persistence_days=1,
            choppy_divergence_pct=0.60,
        )
        classifier = FIIDIIBiasClassifier(config)
        # FII positive, DII negative for all 5 days → divergent
        rows = [_make_row(1000, -1000, date(2026, 3, d)) for d in range(6, 11)]
        result = classifier.classify(rows)
        assert result.combined_bias == FIIDIIBias.CHOPPY

    def test_bullish_strong_classification(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(
            lookback_days=5,
            strong_consecutive_days=5,
            strong_cumulative_cr=5000.0,
            persistence_days=1,
        )
        classifier = FIIDIIBiasClassifier(config)
        # 5 consecutive positive days, cumulative 5*1500 = 7500 > 5000
        rows = [_make_row(1500, 1500, date(2026, 3, d)) for d in range(6, 11)]
        result = classifier.classify(rows)
        assert result.fii_bias == FIIDIIBias.BULLISH_STRONG

    def test_positive_streak_negative_cumulative_integration(self):
        """H1 regression: full classify with positive streak but negative cumulative."""
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(lookback_days=5, persistence_days=1)
        classifier = FIIDIIBiasClassifier(config)
        # First 2 days very negative, last 3 days positive
        # Cumulative: -2000 + -1500 + 500 + 600 + 700 = -1700 (negative)
        # But last 3 consecutive days are positive → should be BULLISH, not BEARISH
        rows = [
            _make_row(-2000, 100, date(2026, 3, 6)),
            _make_row(-1500, 100, date(2026, 3, 7)),
            _make_row(500, 100, date(2026, 3, 8)),
            _make_row(600, 100, date(2026, 3, 9)),
            _make_row(700, 100, date(2026, 3, 10)),
        ]
        result = classifier.classify(rows)
        assert result.fii_bias == FIIDIIBias.BULLISH

    def test_bias_date_uses_last_row_date(self):
        from datetime import date

        from backend.core.fii_dii_bias import FIIDIIBiasClassifier, FIIDIIBiasConfig

        config = FIIDIIBiasConfig(lookback_days=3, persistence_days=1)
        classifier = FIIDIIBiasClassifier(config)
        rows = [
            _make_row(100, 100, date(2026, 3, 8)),
            _make_row(100, 100, date(2026, 3, 9)),
            _make_row(100, 100, date(2026, 3, 10)),
        ]
        result = classifier.classify(rows)
        assert result.bias_date == date(2026, 3, 10)


# ---------------------------------------------------------------------------
# Task 4: FIIDIIBiasLog ORM model tests
# ---------------------------------------------------------------------------
class TestFIIDIIBiasLogModel:
    """Test FIIDIIBiasLog ORM model and save_bias_result."""

    def test_model_columns_exist(self):
        from backend.models.fii_dii_bias import FIIDIIBiasLog

        assert FIIDIIBiasLog.__tablename__ == "fii_dii_bias_log"
        cols = {c.name for c in FIIDIIBiasLog.__table__.columns}
        expected = {
            "id", "bias_date", "fii_bias", "dii_bias", "combined_bias",
            "effective_bias", "fii_consecutive_days", "fii_cumulative_net_cr",
            "dii_consecutive_days", "dii_cumulative_net_cr", "is_confirmed",
            "error_reason", "logged_at",
        }
        assert expected.issubset(cols)

    def test_bias_date_unique_constraint(self):
        from backend.models.fii_dii_bias import FIIDIIBiasLog

        col = FIIDIIBiasLog.__table__.columns["bias_date"]
        assert col.unique is True

    def test_save_bias_result_builds_upsert(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasResult
        from backend.models.fii_dii_bias import save_bias_result

        result = FIIDIIBiasResult(
            bias_date=date(2026, 3, 10),
            fii_bias=FIIDIIBias.BULLISH,
            dii_bias=FIIDIIBias.NEUTRAL,
            combined_bias=FIIDIIBias.BULLISH,
            fii_consecutive_days=3,
            fii_cumulative_net_cr=Decimal("3500"),
            dii_consecutive_days=0,
            dii_cumulative_net_cr=Decimal("500"),
            is_confirmed=True,
            effective_bias=FIIDIIBias.BULLISH,
            error_reason=None,
        )

        mock_session = MagicMock()
        save_bias_result(mock_session, result)
        mock_session.execute.assert_called_once()


# ---------------------------------------------------------------------------
# Task 6: Alert formatting tests
# ---------------------------------------------------------------------------
class TestFormatBiasAlert:
    """Test format_bias_alert and format_insufficient_data_alert."""

    def test_bias_change_alert_format(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasResult, format_bias_alert

        result = FIIDIIBiasResult(
            bias_date=date(2026, 3, 10),
            fii_bias=FIIDIIBias.BULLISH,
            dii_bias=FIIDIIBias.NEUTRAL,
            combined_bias=FIIDIIBias.BULLISH,
            fii_consecutive_days=4,
            fii_cumulative_net_cr=Decimal("3500"),
            dii_consecutive_days=2,
            dii_cumulative_net_cr=Decimal("1000"),
            is_confirmed=True,
            effective_bias=FIIDIIBias.BULLISH,
            error_reason=None,
        )
        alert = format_bias_alert(FIIDIIBias.NEUTRAL, result)
        assert "NEUTRAL" in alert
        assert "BULLISH" in alert
        assert "10-Mar-2026" in alert
        assert "3500" in alert
        assert "4" in alert

    def test_bias_change_alert_bearish(self):
        from datetime import date
        from decimal import Decimal

        from backend.core.fii_dii_bias import FIIDIIBias, FIIDIIBiasResult, format_bias_alert

        result = FIIDIIBiasResult(
            bias_date=date(2026, 3, 10),
            fii_bias=FIIDIIBias.BEARISH,
            dii_bias=FIIDIIBias.BEARISH,
            combined_bias=FIIDIIBias.BEARISH,
            fii_consecutive_days=3,
            fii_cumulative_net_cr=Decimal("-4000"),
            dii_consecutive_days=3,
            dii_cumulative_net_cr=Decimal("-2000"),
            is_confirmed=True,
            effective_bias=FIIDIIBias.BEARISH,
            error_reason=None,
        )
        alert = format_bias_alert(FIIDIIBias.BULLISH, result)
        assert "BULLISH" in alert
        assert "BEARISH" in alert
        assert "-4000" in alert

    def test_insufficient_data_alert(self):
        from backend.core.fii_dii_bias import format_insufficient_data_alert

        alert = format_insufficient_data_alert(2, 5)
        assert "2" in alert
        assert "5" in alert
        assert "NEUTRAL" in alert

    def test_insufficient_data_alert_singular(self):
        from backend.core.fii_dii_bias import format_insufficient_data_alert

        alert = format_insufficient_data_alert(1, 5)
        assert "1" in alert

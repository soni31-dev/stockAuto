"""Tests for FII/DII Confidence Score Adjustment (Story 8.3).

Covers:
- FIIDIIAdjustmentConfig: defaults, from_database, frozen immutability
- FIIDIIAdjustmentResult: creation, frozen immutability
- FIIDIIAdjuster: all 8 alignment combos, CHOPPY, NEUTRAL, override, errors
"""

from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock

import pytest

from backend.core.fii_dii_bias import FIIDIIBias


# ---------------------------------------------------------------------------
# Task 5.1 — Config tests
# ---------------------------------------------------------------------------

class TestFIIDIIAdjustmentConfig:
    """Tests for FIIDIIAdjustmentConfig frozen dataclass."""

    def test_defaults_returns_expected_values(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig.defaults()
        assert config.bullish_strong_points == 10
        assert config.bullish_points == 7
        assert config.bearish_strong_points == 10
        assert config.bearish_points == 7
        assert config.counter_penalty == -5
        assert config.choppy_penalty == -3
        assert config.choppy_position_size_multiplier == 0.80
        assert config.override_enabled is False

    def test_frozen_immutability(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig.defaults()
        with pytest.raises(FrozenInstanceError):
            config.bullish_strong_points = 99

    def test_from_database_loads_values(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        mock_rows = [
            MagicMock(parameter_name="fii_confidence_bullish_strong", parameter_value="12", data_type="int"),
            MagicMock(parameter_name="fii_confidence_bullish", parameter_value="8", data_type="int"),
            MagicMock(parameter_name="fii_confidence_bearish_strong", parameter_value="11", data_type="int"),
            MagicMock(parameter_name="fii_confidence_bearish", parameter_value="6", data_type="int"),
            MagicMock(parameter_name="fii_confidence_counter_penalty", parameter_value="-4", data_type="int"),
            MagicMock(parameter_name="fii_confidence_choppy_penalty", parameter_value="-2", data_type="int"),
            MagicMock(parameter_name="fii_choppy_position_size_multiplier", parameter_value="0.75", data_type="float"),
            MagicMock(parameter_name="fii_confidence_override_enabled", parameter_value="true", data_type="bool"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows

        config = FIIDIIAdjustmentConfig.from_database(session)
        assert config.bullish_strong_points == 12
        assert config.bullish_points == 8
        assert config.bearish_strong_points == 11
        assert config.bearish_points == 6
        assert config.counter_penalty == -4
        assert config.choppy_penalty == -2
        assert config.choppy_position_size_multiplier == 0.75
        assert config.override_enabled is True

    def test_from_database_error_returns_defaults(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        session = MagicMock()
        session.execute.side_effect = Exception("DB down")

        config = FIIDIIAdjustmentConfig.from_database(session)
        assert config == FIIDIIAdjustmentConfig.defaults()

    def test_from_database_empty_returns_defaults(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []

        config = FIIDIIAdjustmentConfig.from_database(session)
        assert config == FIIDIIAdjustmentConfig.defaults()

    def test_from_database_partial_uses_defaults_for_missing(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        mock_rows = [
            MagicMock(parameter_name="fii_confidence_bullish_strong", parameter_value="15", data_type="int"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows

        config = FIIDIIAdjustmentConfig.from_database(session)
        assert config.bullish_strong_points == 15
        # All others stay default
        assert config.bullish_points == 7
        assert config.counter_penalty == -5
        assert config.choppy_position_size_multiplier == 0.80
        assert config.override_enabled is False

    def test_from_database_override_enabled_parses_1(self):
        """L2: override_enabled should accept '1' as True."""
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        mock_rows = [
            MagicMock(parameter_name="fii_confidence_override_enabled", parameter_value="1", data_type="bool"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows

        config = FIIDIIAdjustmentConfig.from_database(session)
        assert config.override_enabled is True

    def test_from_database_override_enabled_parses_yes(self):
        """L2: override_enabled should accept 'yes' as True."""
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        mock_rows = [
            MagicMock(parameter_name="fii_confidence_override_enabled", parameter_value="yes", data_type="bool"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows

        config = FIIDIIAdjustmentConfig.from_database(session)
        assert config.override_enabled is True

    def test_from_database_invalid_value_uses_default(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentConfig

        mock_rows = [
            MagicMock(parameter_name="fii_confidence_bullish_strong", parameter_value="not_a_number", data_type="int"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows

        config = FIIDIIAdjustmentConfig.from_database(session)
        assert config.bullish_strong_points == 10  # default


# ---------------------------------------------------------------------------
# Task 5.7 — Result frozen immutability
# ---------------------------------------------------------------------------

class TestFIIDIIAdjustmentResult:
    """Tests for FIIDIIAdjustmentResult frozen dataclass."""

    def test_creation_with_all_fields(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentResult

        result = FIIDIIAdjustmentResult(
            adjustment_points=10,
            position_size_multiplier=1.0,
            bias_used=FIIDIIBias.BULLISH_STRONG,
            trade_direction="LONG",
            override_active=False,
            error_reason=None,
        )
        assert result.adjustment_points == 10
        assert result.position_size_multiplier == 1.0
        assert result.bias_used == FIIDIIBias.BULLISH_STRONG
        assert result.trade_direction == "LONG"
        assert result.override_active is False
        assert result.error_reason is None

    def test_frozen_immutability(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjustmentResult

        result = FIIDIIAdjustmentResult(
            adjustment_points=10,
            position_size_multiplier=1.0,
            bias_used=FIIDIIBias.BULLISH_STRONG,
            trade_direction="LONG",
            override_active=False,
            error_reason=None,
        )
        with pytest.raises(FrozenInstanceError):
            result.adjustment_points = 99


# ---------------------------------------------------------------------------
# Task 5.2 — Alignment tests: all 8 bias+direction combinations
# ---------------------------------------------------------------------------

class TestAlignmentCombinations:
    """Tests for all 8 bias+direction alignment combinations from AC #1."""

    def _make_adjuster(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig
        return FIIDIIAdjuster(FIIDIIAdjustmentConfig.defaults())

    # Aligned combinations (positive points)
    def test_long_bullish_strong_aligned(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH_STRONG, "LONG")
        assert result.adjustment_points == 10
        assert result.position_size_multiplier == 1.0

    def test_long_bullish_aligned(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH, "LONG")
        assert result.adjustment_points == 7
        assert result.position_size_multiplier == 1.0

    def test_short_bearish_strong_aligned(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BEARISH_STRONG, "SHORT")
        assert result.adjustment_points == 10
        assert result.position_size_multiplier == 1.0

    def test_short_bearish_aligned(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BEARISH, "SHORT")
        assert result.adjustment_points == 7
        assert result.position_size_multiplier == 1.0

    # Counter combinations (penalty)
    def test_short_bullish_strong_counter(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH_STRONG, "SHORT")
        assert result.adjustment_points == -5
        assert result.position_size_multiplier == 1.0

    def test_short_bullish_counter(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH, "SHORT")
        assert result.adjustment_points == -5
        assert result.position_size_multiplier == 1.0

    def test_long_bearish_strong_counter(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BEARISH_STRONG, "LONG")
        assert result.adjustment_points == -5
        assert result.position_size_multiplier == 1.0

    def test_long_bearish_counter(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BEARISH, "LONG")
        assert result.adjustment_points == -5
        assert result.position_size_multiplier == 1.0


# ---------------------------------------------------------------------------
# Task 5.3 — CHOPPY tests
# ---------------------------------------------------------------------------

class TestChoppyBias:
    """Tests for CHOPPY bias: penalty + reduced position size."""

    def _make_adjuster(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig
        return FIIDIIAdjuster(FIIDIIAdjustmentConfig.defaults())

    def test_choppy_long_penalty(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.CHOPPY, "LONG")
        assert result.adjustment_points == -3
        assert result.position_size_multiplier == 0.80

    def test_choppy_short_penalty(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.CHOPPY, "SHORT")
        assert result.adjustment_points == -3
        assert result.position_size_multiplier == 0.80

    def test_choppy_bias_used(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.CHOPPY, "LONG")
        assert result.bias_used == FIIDIIBias.CHOPPY


# ---------------------------------------------------------------------------
# Task 5.4 — NEUTRAL tests
# ---------------------------------------------------------------------------

class TestNeutralBias:
    """Tests for NEUTRAL bias: 0 adjustment, position_size = 1.0."""

    def _make_adjuster(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig
        return FIIDIIAdjuster(FIIDIIAdjustmentConfig.defaults())

    def test_neutral_long(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.NEUTRAL, "LONG")
        assert result.adjustment_points == 0
        assert result.position_size_multiplier == 1.0

    def test_neutral_short(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.NEUTRAL, "SHORT")
        assert result.adjustment_points == 0
        assert result.position_size_multiplier == 1.0

    def test_neutral_no_error(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.NEUTRAL, "LONG")
        assert result.error_reason is None
        assert result.override_active is False


# ---------------------------------------------------------------------------
# Task 5.5 — Override tests
# ---------------------------------------------------------------------------

class TestOverride:
    """Tests for override_enabled: 0 adjustment + override_active=True."""

    def test_override_returns_zero_adjustment(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig(override_enabled=True)
        adjuster = FIIDIIAdjuster(config)
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH_STRONG, "LONG")
        assert result.adjustment_points == 0
        assert result.override_active is True
        assert result.position_size_multiplier == 1.0

    def test_override_with_bearish_short(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig(override_enabled=True)
        adjuster = FIIDIIAdjuster(config)
        result = adjuster.calculate_adjustment(FIIDIIBias.BEARISH_STRONG, "SHORT")
        assert result.adjustment_points == 0
        assert result.override_active is True

    def test_override_with_choppy(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig(override_enabled=True)
        adjuster = FIIDIIAdjuster(config)
        result = adjuster.calculate_adjustment(FIIDIIBias.CHOPPY, "LONG")
        assert result.adjustment_points == 0
        assert result.override_active is True
        assert result.position_size_multiplier == 1.0


# ---------------------------------------------------------------------------
# Task 5.6 — Error tests
# ---------------------------------------------------------------------------

class TestErrorHandling:
    """Tests for error conditions and edge cases."""

    def _make_adjuster(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig
        return FIIDIIAdjuster(FIIDIIAdjustmentConfig.defaults())

    def test_none_bias_returns_zero_with_error(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(None, "LONG")
        assert result.adjustment_points == 0
        assert result.error_reason == "NO_BIAS_DATA"
        assert result.position_size_multiplier == 1.0

    def test_invalid_direction_returns_error(self):
        """M2 regression: invalid trade direction must return error, not counter penalty."""
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH, "INVALID")
        assert result.adjustment_points == 0
        assert result.error_reason == "INVALID_DIRECTION"
        assert result.position_size_multiplier == 1.0

    def test_lowercase_direction_returns_error(self):
        """M2 regression: lowercase 'long' is not valid."""
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH, "long")
        assert result.adjustment_points == 0
        assert result.error_reason == "INVALID_DIRECTION"

    def test_empty_direction_returns_error(self):
        """M2 regression: empty string is not valid."""
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH, "")
        assert result.adjustment_points == 0
        assert result.error_reason == "INVALID_DIRECTION"

    def test_result_fields_populated_on_success(self):
        adjuster = self._make_adjuster()
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH, "LONG")
        assert result.bias_used == FIIDIIBias.BULLISH
        assert result.trade_direction == "LONG"
        assert result.error_reason is None
        assert result.override_active is False


# ---------------------------------------------------------------------------
# Integration: custom config values
# ---------------------------------------------------------------------------

class TestCustomConfig:
    """Tests with custom (non-default) config values."""

    def test_custom_aligned_points(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig(bullish_strong_points=15)
        adjuster = FIIDIIAdjuster(config)
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH_STRONG, "LONG")
        assert result.adjustment_points == 15

    def test_custom_counter_penalty(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig(counter_penalty=-8)
        adjuster = FIIDIIAdjuster(config)
        result = adjuster.calculate_adjustment(FIIDIIBias.BULLISH, "SHORT")
        assert result.adjustment_points == -8

    def test_custom_choppy_multiplier(self):
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster, FIIDIIAdjustmentConfig

        config = FIIDIIAdjustmentConfig(choppy_position_size_multiplier=0.60)
        adjuster = FIIDIIAdjuster(config)
        result = adjuster.calculate_adjustment(FIIDIIBias.CHOPPY, "LONG")
        assert result.position_size_multiplier == 0.60

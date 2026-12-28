"""Tests for 6-Dimension Integration Engine — Story 13.1.

Tests the weighted integration of all 6 confidence dimensions:
Order Flow (30%), EMA (20%), RSI (15%), MACD (15%), S/R+VWAP (10%), FII/DII (10%).
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.dimension_integration_engine import (
    DimensionIntegrationEngine,
    DimensionIntegrationResult,
    DimensionWeightConfig,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_obi_gradient_result(total_score: int = 24) -> object:
    """OBIGradientResult with total_score (max 30)."""
    return SimpleNamespace(
        symbol="RELIANCE", obi_value=0.35, trade_direction="LONG",
        base_score=15, gradient_score=5, extreme_score=4,
        total_score=total_score,
        obi_confirms_direction=True, gradient_confirms=True,
        is_extreme=False, gradient_value=0.1, reason="",
    )


def _make_ema_gradient_result(total_score: int = 20) -> object:
    """EMAGradientResult with total_score (max 25)."""
    return SimpleNamespace(
        symbol="RELIANCE", timeframe="5M",
        alignment_score=15, slope_score=5,
        total_score=total_score,
        is_aligned=True, slope_pct=0.3, trade_direction="LONG",
    )


def _make_vwap_pullback_result(total_score: int = 16) -> object:
    """VWAPPullbackResult with total_score (max 20)."""
    return SimpleNamespace(
        symbol="RELIANCE", timeframe="5M",
        is_pullback=True, pullback_score=10,
        has_confluence=True, confluence_score=2,
        total_score=total_score,
        price_distance_pct=0.001, vwap_value=1050.0,
        matching_sr_level=Decimal("1048.00"),
    )


def _make_fii_dii_result(adjustment_points: int = 7) -> object:
    """FIIDIIAdjustmentResult with adjustment_points (range -5 to +10)."""
    return SimpleNamespace(
        adjustment_points=adjustment_points,
        position_size_multiplier=1.0,
        bias_used=None, trade_direction="LONG",
        override_active=False, error_reason=None,
    )


# ===========================================================================
# Task 1 — DimensionWeightConfig (AC #6, #9)
# ===========================================================================

class TestDimensionWeightConfigDefaults:

    def test_defaults_values(self):
        cfg = DimensionWeightConfig.defaults()
        assert cfg.order_flow_weight == 0.30
        assert cfg.ema_weight == 0.20
        assert cfg.rsi_weight == 0.15
        assert cfg.macd_weight == 0.15
        assert cfg.sr_vwap_weight == 0.10
        assert cfg.fii_dii_weight == 0.10

    def test_defaults_sum_to_one(self):
        cfg = DimensionWeightConfig.defaults()
        total = (
            cfg.order_flow_weight + cfg.ema_weight + cfg.rsi_weight
            + cfg.macd_weight + cfg.sr_vwap_weight + cfg.fii_dii_weight
        )
        assert abs(total - 1.0) < 1e-9

    def test_frozen(self):
        cfg = DimensionWeightConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.order_flow_weight = 0.50

    def test_custom_weights_normalized(self):
        """Weights that don't sum to 1.0 are auto-normalized."""
        cfg = DimensionWeightConfig(
            order_flow_weight=3.0, ema_weight=2.0,
            rsi_weight=1.5, macd_weight=1.5,
            sr_vwap_weight=1.0, fii_dii_weight=1.0,
        )
        total = (
            cfg.order_flow_weight + cfg.ema_weight + cfg.rsi_weight
            + cfg.macd_weight + cfg.sr_vwap_weight + cfg.fii_dii_weight
        )
        assert abs(total - 1.0) < 1e-9
        # Proportions preserved: 3/10 = 0.30
        assert abs(cfg.order_flow_weight - 0.30) < 1e-9

    def test_from_database(self):
        rows = [
            SimpleNamespace(parameter_name="dimension_weight_order_flow", parameter_value="0.35"),
            SimpleNamespace(parameter_name="dimension_weight_ema", parameter_value="0.20"),
            SimpleNamespace(parameter_name="dimension_weight_rsi", parameter_value="0.15"),
            SimpleNamespace(parameter_name="dimension_weight_macd", parameter_value="0.10"),
            SimpleNamespace(parameter_name="dimension_weight_sr_vwap", parameter_value="0.10"),
            SimpleNamespace(parameter_name="dimension_weight_fii_dii", parameter_value="0.10"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = DimensionWeightConfig.from_database(mock_session)
        assert cfg.order_flow_weight == 0.35
        assert cfg.macd_weight == 0.10

    def test_from_database_error_is_raised(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        with pytest.raises(Exception, match="DB down"):
            DimensionWeightConfig.from_database(mock_session)

    def test_from_database_invalid_value_fallback(self):
        rows = [
            SimpleNamespace(parameter_name="dimension_weight_order_flow", parameter_value="abc"),
            SimpleNamespace(parameter_name="dimension_weight_ema", parameter_value="0.25"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = DimensionWeightConfig.from_database(mock_session)
        # abc is invalid → default 0.30 used; ema overridden to 0.25
        # But total might not sum to 1.0 → auto-normalized
        total = (
            cfg.order_flow_weight + cfg.ema_weight + cfg.rsi_weight
            + cfg.macd_weight + cfg.sr_vwap_weight + cfg.fii_dii_weight
        )
        assert abs(total - 1.0) < 1e-9


# ===========================================================================
# Task 2 — DimensionIntegrationResult (AC #5, #7)
# ===========================================================================

class TestDimensionIntegrationResult:

    def test_field_access(self):
        result = DimensionIntegrationResult(
            symbol="RELIANCE", timeframe="5M",
            final_score=75,
            dimension_breakdown={"order_flow": 80.0, "ema": 70.0},
            dimension_weights={"order_flow": 0.30, "ema": 0.20},
            dimensions_available=2,
            dimensions_missing=("rsi", "macd", "sr_vwap", "fii_dii"),
            raw_scores={"order_flow": 24, "ema": 17},
        )
        assert result.final_score == 75
        assert result.dimensions_available == 2
        assert "rsi" in result.dimensions_missing

    def test_to_json_structure(self):
        result = DimensionIntegrationResult(
            symbol="RELIANCE", timeframe="5M",
            final_score=82,
            dimension_breakdown={"order_flow": 80.0},
            dimension_weights={"order_flow": 1.0},
            dimensions_available=1,
            dimensions_missing=(),
            raw_scores={"order_flow": 24},
        )
        j = result.to_json()
        assert isinstance(j, dict)
        assert j["final_score"] == 82
        assert "dimension_breakdown" in j
        assert "raw_scores" in j
        assert j["symbol"] == "RELIANCE"

    def test_frozen(self):
        result = DimensionIntegrationResult(
            symbol="RELIANCE", timeframe="5M",
            final_score=50,
            dimension_breakdown={}, dimension_weights={},
            dimensions_available=0, dimensions_missing=(),
            raw_scores={},
        )
        with pytest.raises(AttributeError):
            result.final_score = 99


# ===========================================================================
# Task 3 — DimensionIntegrationEngine (AC #1, #2, #3, #4, #8, #10)
# ===========================================================================

class TestIntegrationAllSixPresent:

    def test_weighted_formula(self):
        """AC #1: Verify weighted formula with all 6 dimensions."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="RELIANCE", timeframe="5M",
            order_flow=24,   # 24/30 * 100 = 80.0
            ema=20,          # 20/25 * 100 = 80.0
            rsi=16,          # 16/20 * 100 = 80.0
            macd=16,         # 16/20 * 100 = 80.0
            sr_vwap=12,      # 12/15 * 100 = 80.0
            fii_dii=7,       # (7+5)/15 * 100 = 80.0
        )
        # All normalized to 80.0 → final = 80.0 * (0.30 + 0.20 + 0.15 + 0.15 + 0.10 + 0.10) = 80
        assert result.final_score == 80
        assert result.dimensions_available == 6
        assert len(result.dimensions_missing) == 0


class TestNormalization:

    def test_obi_normalization(self):
        """AC #2: OBI max=30, so 30 → 100."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=30,
        )
        assert result.dimension_breakdown["order_flow"] == 100.0

    def test_ema_normalization(self):
        """EMA max=25, so 25 → 100."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            ema=25,
        )
        assert result.dimension_breakdown["ema"] == 100.0

    def test_fii_dii_normalization_positive(self):
        """FII/DII: +10 → 100, -5 → 0."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            fii_dii=10,
        )
        assert result.dimension_breakdown["fii_dii"] == 100.0

    def test_fii_dii_normalization_negative(self):
        """FII/DII: -5 → 0."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            fii_dii=-5,
        )
        assert result.dimension_breakdown["fii_dii"] == 0.0

    def test_fii_dii_normalization_zero(self):
        """FII/DII: 0 → (0+5)/15*100 = 33.33."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            fii_dii=0,
        )
        assert abs(result.dimension_breakdown["fii_dii"] - 33.33) < 0.1

    def test_score_clamped_above_max(self):
        """Raw score exceeding max is clamped to 100 normalized."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=35,  # exceeds max 30
        )
        assert result.dimension_breakdown["order_flow"] == 100.0


class TestCapAt100:

    def test_final_score_capped(self):
        """AC #3: Final score capped at 100."""
        engine = DimensionIntegrationEngine()
        # All dimensions at max → normalized 100 each → 100 * 1.0 = 100, not more
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=30, ema=25, rsi=20, macd=20, sr_vwap=20, fii_dii=10,
        )
        assert result.final_score <= 100
        assert result.final_score == 100


class TestMissingDimensions:

    def test_one_missing_redistributes(self):
        """AC #4: Missing dimension has its weight redistributed."""
        engine = DimensionIntegrationEngine()
        # FII/DII missing (weight=0.10), rest sum to 0.90
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=30, ema=25, rsi=20, macd=20, sr_vwap=20,
            # fii_dii=None (missing)
        )
        assert result.dimensions_available == 5
        assert "fii_dii" in result.dimensions_missing
        # All available at max → normalized 100 each → 100 * redistributed weights = 100
        assert result.final_score == 100

    def test_two_missing(self):
        """Two dimensions missing → 4 remaining."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=30, ema=25, rsi=20, macd=20,
            # sr_vwap and fii_dii missing
        )
        assert result.dimensions_available == 4
        assert "sr_vwap" in result.dimensions_missing
        assert "fii_dii" in result.dimensions_missing

    def test_all_missing(self):
        """AC #10: All dimensions missing → score 0."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(symbol="X", timeframe="5M")
        assert result.final_score == 0
        assert result.dimensions_available == 0
        assert len(result.dimensions_missing) == 6

    def test_weight_redistribution_math(self):
        """Verify redistributed weights sum to 1.0."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=15, ema=12,
        )
        total_weight = sum(result.dimension_weights.values())
        assert abs(total_weight - 1.0) < 1e-9


class TestFIIDIINegativeHandling:

    def test_negative_fii_dii(self):
        """FII/DII can be negative (-5 to +10)."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            fii_dii=-3,  # (-3+5)/15*100 = 13.33
        )
        assert abs(result.dimension_breakdown["fii_dii"] - 13.33) < 0.1
        assert result.raw_scores["fii_dii"] == -3


# ===========================================================================
# Task 4 — integrate_from_results() (AC #8)
# ===========================================================================

class TestIntegrateFromResults:

    def test_typed_results(self):
        """AC #8: Accept typed result objects."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate_from_results(
            symbol="RELIANCE", timeframe="5M",
            obi_gradient_result=_make_obi_gradient_result(24),
            ema_gradient_result=_make_ema_gradient_result(20),
            rsi_score=8,
            macd_score=8,
            vwap_pullback_result=_make_vwap_pullback_result(16),
            fii_dii_result=_make_fii_dii_result(7),
        )
        assert result.final_score > 0
        assert result.dimensions_available == 6

    def test_same_output_as_raw(self):
        """Typed results produce same output as raw values."""
        engine = DimensionIntegrationEngine()
        raw_result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=24, ema=20, rsi=8, macd=8, sr_vwap=16, fii_dii=7,
        )
        typed_result = engine.integrate_from_results(
            symbol="X", timeframe="5M",
            obi_gradient_result=_make_obi_gradient_result(24),
            ema_gradient_result=_make_ema_gradient_result(20),
            rsi_score=8, macd_score=8,
            vwap_pullback_result=_make_vwap_pullback_result(16),
            fii_dii_result=_make_fii_dii_result(7),
        )
        assert raw_result.final_score == typed_result.final_score
        assert raw_result.dimension_breakdown == typed_result.dimension_breakdown

    def test_partial_typed_results(self):
        """Some typed results, others None."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate_from_results(
            symbol="X", timeframe="5M",
            obi_gradient_result=_make_obi_gradient_result(24),
        )
        assert result.dimensions_available == 1
        assert "order_flow" in result.dimension_breakdown


# ===========================================================================
# Task 5 — Constructor config
# ===========================================================================

class TestConstructorConfig:

    def test_custom_config(self):
        cfg = DimensionWeightConfig(
            order_flow_weight=0.40, ema_weight=0.20,
            rsi_weight=0.10, macd_weight=0.10,
            sr_vwap_weight=0.10, fii_dii_weight=0.10,
        )
        engine = DimensionIntegrationEngine(config=cfg)
        assert engine.config.order_flow_weight == 0.40

    def test_default_config_when_none(self):
        engine = DimensionIntegrationEngine()
        assert engine.config.order_flow_weight == 0.30


# ===========================================================================
# Task 6 — Integration and boundary tests
# ===========================================================================

class TestNegativeNonFIIDII:

    def test_negative_order_flow_clamped_to_zero(self):
        """Negative raw score on non-FII/DII dimension clamps to 0."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=-5,
        )
        assert result.dimension_breakdown["order_flow"] == 0.0
        assert result.final_score == 0

    def test_negative_rsi_clamped_to_zero(self):
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            rsi=-2,
        )
        assert result.dimension_breakdown["rsi"] == 0.0


class TestNormalizerCoverage:

    def test_all_dimensions_have_normalizers(self):
        """All 6 dimensions have entries in _NORMALIZERS."""
        from backend.core.dimension_integration_engine import _NORMALIZERS, _DIMENSION_NAMES
        for dim in _DIMENSION_NAMES:
            assert dim in _NORMALIZERS, f"Missing normalizer for {dim}"
            assert "max" in _NORMALIZERS[dim], f"Missing 'max' in normalizer for {dim}"


class TestEndToEnd:

    def test_full_integration(self):
        """End-to-end: construct all 6 result objects, verify formula."""
        engine = DimensionIntegrationEngine()
        result = engine.integrate_from_results(
            symbol="RELIANCE", timeframe="5M",
            obi_gradient_result=_make_obi_gradient_result(24),   # 80.0 normalized
            ema_gradient_result=_make_ema_gradient_result(20),    # 80.0 normalized
            rsi_score=16,                                         # 16/20*100=80.0 normalized
            macd_score=16,                                        # 16/20*100=80.0 normalized
            vwap_pullback_result=_make_vwap_pullback_result(12),  # 12/15*100=80.0 normalized
            fii_dii_result=_make_fii_dii_result(7),               # (7+5)/15*100=80.0
        )
        assert result.final_score == 80
        assert result.dimensions_available == 6
        j = result.to_json()
        assert j["final_score"] == 80
        assert len(j["dimension_breakdown"]) == 6


class TestBoundaryScores:

    def test_all_zeroes(self):
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=0, ema=0, rsi=0, macd=0, sr_vwap=0, fii_dii=-5,
        )
        assert result.final_score == 0

    def test_all_max(self):
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=30, ema=25, rsi=20, macd=20, sr_vwap=20, fii_dii=10,
        )
        assert result.final_score == 100

    def test_mixed_scores(self):
        engine = DimensionIntegrationEngine()
        result = engine.integrate(
            symbol="X", timeframe="5M",
            order_flow=15, ema=12, rsi=10, macd=10, sr_vwap=9, fii_dii=2,
        )
        # order_flow: 15/30*100=50, ema: 12/25*100=48, rsi: 10/20*100=50
        # macd: 10/20*100=50, sr_vwap: 9/15*100=60, fii_dii: (2+5)/15*100=46.67
        # weighted: 50*0.30 + 48*0.20 + 50*0.15 + 50*0.15 + 60*0.10 + 46.67*0.10
        # = 15 + 9.6 + 7.5 + 7.5 + 6.0 + 4.667 = 50.27 → 50
        assert result.final_score == 50

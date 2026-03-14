"""Tests for market regime classification engine.

Story 6.4: Market Regime Classification and Storage.
"""

import dataclasses
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest


# --- Task 1: MarketRegimeConfig Tests ---


class TestMarketRegimeConfig:
    """Tests for MarketRegimeConfig frozen dataclass."""

    def test_defaults(self):
        from backend.core.market_regime import MarketRegimeConfig

        config = MarketRegimeConfig.defaults()
        assert config.adx_trending_threshold == 25
        assert config.adx_ranging_threshold == 20
        assert config.vwap_trending_max == 0.50
        assert config.vwap_ranging_min == 0.70
        assert config.atr_trending_max_multiplier == 1.5
        assert config.volatile_multiplier == 2.0
        assert config.persistence_checks == 2

    def test_frozen(self):
        from backend.core.market_regime import MarketRegimeConfig

        config = MarketRegimeConfig.defaults()
        with pytest.raises(dataclasses.FrozenInstanceError):
            config.adx_trending_threshold = 30

    def test_custom_values(self):
        from backend.core.market_regime import MarketRegimeConfig

        config = MarketRegimeConfig(
            adx_trending_threshold=30,
            adx_ranging_threshold=15,
            vwap_trending_max=0.45,
            vwap_ranging_min=0.75,
            atr_trending_max_multiplier=1.8,
            volatile_multiplier=2.5,
            persistence_checks=3,
        )
        assert config.adx_trending_threshold == 30
        assert config.adx_ranging_threshold == 15
        assert config.vwap_trending_max == 0.45
        assert config.vwap_ranging_min == 0.75
        assert config.atr_trending_max_multiplier == 1.8
        assert config.volatile_multiplier == 2.5
        assert config.persistence_checks == 3

    def test_from_database_success(self):
        from backend.core.market_regime import MarketRegimeConfig

        mock_session = MagicMock()
        mock_rows = [
            MagicMock(parameter_name="regime_adx_trending_threshold", parameter_value="30", data_type="int"),
            MagicMock(parameter_name="regime_adx_ranging_threshold", parameter_value="18", data_type="int"),
            MagicMock(parameter_name="regime_vwap_trending_max", parameter_value="0.45", data_type="float"),
            MagicMock(parameter_name="regime_vwap_ranging_min", parameter_value="0.75", data_type="float"),
            MagicMock(parameter_name="regime_atr_trending_max_multiplier", parameter_value="1.8", data_type="float"),
            MagicMock(parameter_name="regime_volatile_multiplier", parameter_value="2.5", data_type="float"),
            MagicMock(parameter_name="regime_persistence_checks", parameter_value="3", data_type="int"),
        ]
        mock_session.execute.return_value.fetchall.return_value = mock_rows

        config = MarketRegimeConfig.from_database(mock_session)
        assert config.adx_trending_threshold == 30
        assert config.adx_ranging_threshold == 18
        assert config.vwap_trending_max == 0.45
        assert config.vwap_ranging_min == 0.75
        assert config.atr_trending_max_multiplier == 1.8
        assert config.volatile_multiplier == 2.5
        assert config.persistence_checks == 3

    def test_from_database_error_returns_defaults(self):
        from backend.core.market_regime import MarketRegimeConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB error")

        config = MarketRegimeConfig.from_database(mock_session)
        assert config.adx_trending_threshold == 25
        assert config.persistence_checks == 2

    def test_from_database_empty_returns_defaults(self):
        from backend.core.market_regime import MarketRegimeConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        config = MarketRegimeConfig.from_database(mock_session)
        assert config.adx_trending_threshold == 25

    def test_from_database_partial_rows(self):
        from backend.core.market_regime import MarketRegimeConfig

        mock_session = MagicMock()
        mock_rows = [
            MagicMock(parameter_name="regime_adx_trending_threshold", parameter_value="30", data_type="int"),
        ]
        mock_session.execute.return_value.fetchall.return_value = mock_rows

        config = MarketRegimeConfig.from_database(mock_session)
        assert config.adx_trending_threshold == 30
        # Others should be defaults
        assert config.adx_ranging_threshold == 20
        assert config.volatile_multiplier == 2.0


# --- Task 2: MarketRegimeResult and Enum Tests ---


class TestMarketRegimeEnum:
    """Tests for MarketRegime string enum."""

    def test_enum_values(self):
        from backend.core.market_regime import MarketRegime

        assert MarketRegime.TRENDING == "TRENDING"
        assert MarketRegime.RANGING == "RANGING"
        assert MarketRegime.VOLATILE == "VOLATILE"
        assert MarketRegime.NEUTRAL == "NEUTRAL"

    def test_enum_is_str(self):
        from backend.core.market_regime import MarketRegime

        assert isinstance(MarketRegime.TRENDING, str)

    def test_enum_membership(self):
        from backend.core.market_regime import MarketRegime

        assert len(MarketRegime) == 4


class TestMarketRegimeResult:
    """Tests for MarketRegimeResult frozen dataclass."""

    def test_creation(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeResult

        ts = datetime(2026, 3, 11, 10, 0, 0, tzinfo=timezone.utc)
        result = MarketRegimeResult(
            symbol="NIFTY50",
            regime=MarketRegime.TRENDING,
            adx_value=30.0,
            vwap_consistency_pct=0.40,
            atr_value=100.0,
            atr_avg=80.0,
            is_confirmed=True,
            consecutive_count=2,
            timestamp=ts,
        )
        assert result.symbol == "NIFTY50"
        assert result.regime == MarketRegime.TRENDING
        assert result.adx_value == 30.0
        assert result.vwap_consistency_pct == 0.40
        assert result.atr_value == 100.0
        assert result.atr_avg == 80.0
        assert result.is_confirmed is True
        assert result.consecutive_count == 2
        assert result.timestamp == ts

    def test_frozen(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeResult

        ts = datetime(2026, 3, 11, 10, 0, 0, tzinfo=timezone.utc)
        result = MarketRegimeResult(
            symbol="NIFTY50",
            regime=MarketRegime.NEUTRAL,
            adx_value=None,
            vwap_consistency_pct=None,
            atr_value=None,
            atr_avg=None,
            is_confirmed=False,
            consecutive_count=0,
            timestamp=ts,
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            result.regime = MarketRegime.TRENDING

    def test_none_values(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeResult

        ts = datetime(2026, 3, 11, 10, 0, 0, tzinfo=timezone.utc)
        result = MarketRegimeResult(
            symbol="TEST",
            regime=MarketRegime.NEUTRAL,
            adx_value=None,
            vwap_consistency_pct=None,
            atr_value=None,
            atr_avg=None,
            is_confirmed=False,
            consecutive_count=0,
            timestamp=ts,
        )
        assert result.adx_value is None
        assert result.vwap_consistency_pct is None
        assert result.atr_value is None
        assert result.atr_avg is None


# --- Task 3: Classification Logic Tests ---


class TestClassifyRaw:
    """Tests for classify_raw pure classification without persistence."""

    def test_volatile_overrides_all(self):
        """VOLATILE: ATR > 2.0x ATR_avg — highest priority."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # ADX > 25 (trending) but ATR > 2.0x avg — VOLATILE wins
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=250.0, atr_avg=100.0,
        )
        assert result == MarketRegime.VOLATILE

    def test_volatile_exact_boundary(self):
        """ATR exactly at 2.0x avg is NOT volatile (must exceed)."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=15.0, vwap_consistency_pct=0.80,
            atr_value=200.0, atr_avg=100.0,
        )
        # ATR = 2.0 * avg exactly — not > 2.0x, should be RANGING (ADX<20, VWAP>70)
        assert result == MarketRegime.RANGING

    def test_trending(self):
        """TRENDING: ADX > 25, VWAP consistency < 50%, ATR < 1.5x avg."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result == MarketRegime.TRENDING

    def test_trending_requires_all_three_conditions(self):
        """TRENDING requires ADX>25 AND VWAP<50 AND ATR<1.5x avg."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # ADX > 25, VWAP < 50, but ATR >= 1.5x avg — NOT trending
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=160.0, atr_avg=100.0,
        )
        assert result != MarketRegime.TRENDING

    def test_trending_boundary_adx(self):
        """ADX exactly 25 is NOT trending (must exceed 25)."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=25.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result != MarketRegime.TRENDING

    def test_ranging(self):
        """RANGING: ADX < 20, VWAP consistency > 70%."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=15.0, vwap_consistency_pct=0.80,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result == MarketRegime.RANGING

    def test_ranging_boundary_adx(self):
        """ADX exactly 20 is NOT ranging (must be < 20)."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=20.0, vwap_consistency_pct=0.80,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result != MarketRegime.RANGING

    def test_ranging_boundary_vwap(self):
        """VWAP exactly 70% is NOT ranging (must exceed 70)."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=15.0, vwap_consistency_pct=0.70,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result != MarketRegime.RANGING

    def test_neutral_default(self):
        """NEUTRAL when no other classification matches."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # ADX=22 (not trending, not ranging), VWAP=60% (middle ground)
        result = classifier.classify_raw(
            adx_value=22.0, vwap_consistency_pct=0.60,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result == MarketRegime.NEUTRAL

    def test_missing_adx_returns_neutral(self):
        """Missing ADX defaults to NEUTRAL."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=None, vwap_consistency_pct=0.80,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result == MarketRegime.NEUTRAL

    def test_missing_vwap_returns_neutral(self):
        """Missing VWAP consistency defaults to NEUTRAL."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=None,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result == MarketRegime.NEUTRAL

    def test_missing_atr_value_returns_neutral(self):
        """Missing ATR value defaults to NEUTRAL."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=None, atr_avg=80.0,
        )
        assert result == MarketRegime.NEUTRAL

    def test_missing_atr_avg_returns_neutral(self):
        """Missing ATR average defaults to NEUTRAL."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=None,
        )
        assert result == MarketRegime.NEUTRAL

    def test_all_none_returns_neutral(self):
        """All None values default to NEUTRAL."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=None, vwap_consistency_pct=None,
            atr_value=None, atr_avg=None,
        )
        assert result == MarketRegime.NEUTRAL

    def test_volatile_overrides_trending(self):
        """VOLATILE overrides TRENDING when both conditions met."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # Trending conditions met BUT ATR > 2.0x avg
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=210.0, atr_avg=100.0,
        )
        assert result == MarketRegime.VOLATILE

    def test_volatile_overrides_ranging(self):
        """VOLATILE overrides RANGING when both conditions met."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # Ranging conditions met BUT ATR > 2.0x avg
        result = classifier.classify_raw(
            adx_value=15.0, vwap_consistency_pct=0.80,
            atr_value=210.0, atr_avg=100.0,
        )
        assert result == MarketRegime.VOLATILE

    def test_zero_atr_avg_not_volatile(self):
        """ATR avg = 0 should not cause division error or volatile classification."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify_raw(
            adx_value=22.0, vwap_consistency_pct=0.60,
            atr_value=0.0, atr_avg=0.0,
        )
        assert result == MarketRegime.NEUTRAL

    def test_trending_boundary_atr(self):
        """ATR exactly at 1.5x avg is NOT trending (must be < 1.5x)."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # ADX > 25, VWAP < 50, ATR = 1.5 * avg exactly — NOT trending
        result = classifier.classify_raw(
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=150.0, atr_avg=100.0,
        )
        assert result != MarketRegime.TRENDING

    def test_custom_config_thresholds(self):
        """Custom config thresholds are respected."""
        from backend.core.market_regime import (
            MarketRegime,
            MarketRegimeClassifier,
            MarketRegimeConfig,
        )

        config = MarketRegimeConfig(
            adx_trending_threshold=30,
            adx_ranging_threshold=15,
            vwap_trending_max=0.45,
            vwap_ranging_min=0.75,
            atr_trending_max_multiplier=1.8,
            volatile_multiplier=2.5,
            persistence_checks=2,
        )
        classifier = MarketRegimeClassifier(config)
        # ADX=28 would be trending with default 25, but not with threshold 30
        result = classifier.classify_raw(
            adx_value=28.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result == MarketRegime.NEUTRAL


# --- Task 4: Persistence / Anti-Whipsaw Tests ---


class TestClassifyWithPersistence:
    """Tests for classify() method with anti-whipsaw persistence."""

    def test_first_classification_not_confirmed(self):
        """First classification starts at count=1, not confirmed (persistence=2)."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result.regime == MarketRegime.TRENDING
        assert result.consecutive_count == 1
        assert result.is_confirmed is False

    def test_confirmation_after_persistence_checks(self):
        """Regime confirmed after persistence_checks consecutive identical classifications."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # First check
        result1 = classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result1.consecutive_count == 1
        assert result1.is_confirmed is False

        # Second check — same regime, should confirm
        result2 = classifier.classify(
            symbol="NIFTY50",
            adx_value=32.0, vwap_consistency_pct=0.45,
            atr_value=105.0, atr_avg=82.0,
        )
        assert result2.regime == MarketRegime.TRENDING
        assert result2.consecutive_count == 2
        assert result2.is_confirmed is True

    def test_regime_change_resets_count(self):
        """Regime change resets consecutive count to 1."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # First: TRENDING
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        # Second: still TRENDING — confirmed
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        # Third: switch to RANGING — resets
        result = classifier.classify(
            symbol="NIFTY50",
            adx_value=15.0, vwap_consistency_pct=0.80,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result.regime == MarketRegime.RANGING
        assert result.consecutive_count == 1
        assert result.is_confirmed is False

    def test_persistence_checks_one_immediate_confirm(self):
        """With persistence_checks=1, first classification is immediately confirmed."""
        from backend.core.market_regime import (
            MarketRegime,
            MarketRegimeClassifier,
            MarketRegimeConfig,
        )

        config = MarketRegimeConfig(
            adx_trending_threshold=25,
            adx_ranging_threshold=20,
            vwap_trending_max=0.50,
            vwap_ranging_min=0.70,
            atr_trending_max_multiplier=1.5,
            volatile_multiplier=2.0,
            persistence_checks=1,
        )
        classifier = MarketRegimeClassifier(config)
        result = classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result.is_confirmed is True
        assert result.consecutive_count == 1

    def test_multiple_symbols_independent(self):
        """Persistence tracking is independent per symbol."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # Symbol A: TRENDING
        classifier.classify(
            symbol="RELIANCE",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        # Symbol B: RANGING
        classifier.classify(
            symbol="TCS",
            adx_value=15.0, vwap_consistency_pct=0.80,
            atr_value=100.0, atr_avg=80.0,
        )
        # Symbol A: TRENDING again — should be count=2, confirmed
        result_a = classifier.classify(
            symbol="RELIANCE",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result_a.regime == MarketRegime.TRENDING
        assert result_a.consecutive_count == 2
        assert result_a.is_confirmed is True

        # Symbol B: RANGING again — should also be count=2, confirmed
        result_b = classifier.classify(
            symbol="TCS",
            adx_value=15.0, vwap_consistency_pct=0.80,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result_b.regime == MarketRegime.RANGING
        assert result_b.consecutive_count == 2
        assert result_b.is_confirmed is True

    def test_result_includes_indicator_values(self):
        """Result includes all indicator values passed to classify."""
        from backend.core.market_regime import MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        result = classifier.classify(
            symbol="NIFTY50",
            adx_value=30.5, vwap_consistency_pct=0.423,
            atr_value=105.7, atr_avg=82.1,
        )
        assert result.symbol == "NIFTY50"
        assert result.adx_value == 30.5
        assert result.vwap_consistency_pct == 0.423
        assert result.atr_value == 105.7
        assert result.atr_avg == 82.1
        assert result.timestamp is not None

    def test_count_increments_beyond_persistence(self):
        """Count keeps incrementing beyond persistence_checks."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        for i in range(5):
            result = classifier.classify(
                symbol="NIFTY50",
                adx_value=30.0, vwap_consistency_pct=0.40,
                atr_value=100.0, atr_avg=80.0,
            )
        assert result.consecutive_count == 5
        assert result.is_confirmed is True


class TestGetCurrentRegime:
    """Tests for get_current_regime method."""

    def test_default_neutral_for_unknown_symbol(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        assert classifier.get_current_regime("UNKNOWN") == MarketRegime.NEUTRAL

    def test_returns_confirmed_regime(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # Two trending checks → confirmed
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert classifier.get_current_regime("NIFTY50") == MarketRegime.TRENDING

    def test_returns_neutral_before_confirmation(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # One check only — not confirmed
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert classifier.get_current_regime("NIFTY50") == MarketRegime.NEUTRAL

    def test_retains_previous_confirmed_during_unconfirmed_transition(self):
        """After confirmed TRENDING, one RANGING check should not change get_current_regime."""
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # Confirm TRENDING (2 checks)
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert classifier.get_current_regime("NIFTY50") == MarketRegime.TRENDING

        # One RANGING check — not yet confirmed
        result = classifier.classify(
            symbol="NIFTY50",
            adx_value=15.0, vwap_consistency_pct=0.80,
            atr_value=100.0, atr_avg=80.0,
        )
        assert result.regime == MarketRegime.RANGING
        assert result.is_confirmed is False
        # get_current_regime should still return the PREVIOUS confirmed regime
        assert classifier.get_current_regime("NIFTY50") == MarketRegime.TRENDING


class TestResetPersistence:
    """Tests for reset_persistence method."""

    def test_reset_single_symbol(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        classifier.classify(
            symbol="NIFTY50",
            adx_value=30.0, vwap_consistency_pct=0.40,
            atr_value=100.0, atr_avg=80.0,
        )
        assert classifier.get_current_regime("NIFTY50") == MarketRegime.TRENDING

        classifier.reset_persistence("NIFTY50")
        assert classifier.get_current_regime("NIFTY50") == MarketRegime.NEUTRAL

    def test_reset_all_symbols(self):
        from backend.core.market_regime import MarketRegime, MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        for sym in ["A", "B"]:
            classifier.classify(
                symbol=sym,
                adx_value=30.0, vwap_consistency_pct=0.40,
                atr_value=100.0, atr_avg=80.0,
            )
            classifier.classify(
                symbol=sym,
                adx_value=30.0, vwap_consistency_pct=0.40,
                atr_value=100.0, atr_avg=80.0,
            )

        classifier.reset_persistence()
        assert classifier.get_current_regime("A") == MarketRegime.NEUTRAL
        assert classifier.get_current_regime("B") == MarketRegime.NEUTRAL

    def test_reset_nonexistent_symbol_no_error(self):
        from backend.core.market_regime import MarketRegimeClassifier

        classifier = MarketRegimeClassifier()
        # Should not raise
        classifier.reset_persistence("NONEXISTENT")


# --- Task 5: MarketRegimeLog ORM Model Tests ---


class TestMarketRegimeLogModel:
    """Tests for MarketRegimeLog SQLAlchemy model."""

    def test_model_creation(self):
        from backend.models.market_regime import MarketRegimeLog

        log = MarketRegimeLog(
            symbol="NIFTY50",
            regime="TRENDING",
            adx_value=30.0,
            vwap_consistency_pct=0.40,
            atr_value=100.0,
            atr_avg=80.0,
        )
        assert log.symbol == "NIFTY50"
        assert log.regime == "TRENDING"
        assert log.adx_value == 30.0
        assert log.vwap_consistency_pct == 0.40
        assert log.atr_value == 100.0
        assert log.atr_avg == 80.0

    def test_tablename(self):
        from backend.models.market_regime import MarketRegimeLog

        assert MarketRegimeLog.__tablename__ == "market_regime_log"

    def test_nullable_fields(self):
        from backend.models.market_regime import MarketRegimeLog

        log = MarketRegimeLog(
            symbol="NIFTY50",
            regime="NEUTRAL",
        )
        assert log.symbol == "NIFTY50"
        assert log.regime == "NEUTRAL"
        assert log.adx_value is None
        assert log.vwap_consistency_pct is None
        assert log.atr_value is None
        assert log.atr_avg is None


# --- Task 6: Logging and Notification Tests ---


class TestLogRegimeChange:
    """Tests for log_regime_change function."""

    def test_creates_log_record(self):
        from backend.core.market_regime import (
            MarketRegime,
            MarketRegimeResult,
            log_regime_change,
        )

        mock_session = MagicMock()
        ts = datetime(2026, 3, 11, 10, 0, 0, tzinfo=timezone.utc)
        result = MarketRegimeResult(
            symbol="NIFTY50",
            regime=MarketRegime.TRENDING,
            adx_value=30.0,
            vwap_consistency_pct=0.40,
            atr_value=100.0,
            atr_avg=80.0,
            is_confirmed=True,
            consecutive_count=2,
            timestamp=ts,
        )
        log_regime_change(mock_session, "NIFTY50", result)
        mock_session.add.assert_called_once()
        added_obj = mock_session.add.call_args[0][0]
        assert added_obj.symbol == "NIFTY50"
        assert added_obj.regime == "TRENDING"
        assert added_obj.adx_value == 30.0
        assert added_obj.vwap_consistency_pct == 0.40
        assert added_obj.atr_value == 100.0
        assert added_obj.atr_avg == 80.0

    def test_log_with_none_indicators(self):
        from backend.core.market_regime import (
            MarketRegime,
            MarketRegimeResult,
            log_regime_change,
        )

        mock_session = MagicMock()
        ts = datetime(2026, 3, 11, 10, 0, 0, tzinfo=timezone.utc)
        result = MarketRegimeResult(
            symbol="NIFTY50",
            regime=MarketRegime.NEUTRAL,
            adx_value=None,
            vwap_consistency_pct=None,
            atr_value=None,
            atr_avg=None,
            is_confirmed=True,
            consecutive_count=2,
            timestamp=ts,
        )
        log_regime_change(mock_session, "NIFTY50", result)
        mock_session.add.assert_called_once()
        added_obj = mock_session.add.call_args[0][0]
        assert added_obj.adx_value is None


class TestFormatRegimeAlert:
    """Tests for format_regime_alert function."""

    def test_format_with_all_values(self):
        from backend.core.market_regime import (
            MarketRegime,
            MarketRegimeResult,
            format_regime_alert,
        )

        ts = datetime(2026, 3, 11, 10, 0, 0, tzinfo=timezone.utc)
        result = MarketRegimeResult(
            symbol="NIFTY50",
            regime=MarketRegime.TRENDING,
            adx_value=30.5,
            vwap_consistency_pct=0.423,
            atr_value=105.70,
            atr_avg=82.10,
            is_confirmed=True,
            consecutive_count=2,
            timestamp=ts,
        )
        msg = format_regime_alert("NIFTY50", MarketRegime.NEUTRAL, MarketRegime.TRENDING, result)
        assert "REGIME CHANGE: NIFTY50" in msg
        assert "NEUTRAL" in msg
        assert "TRENDING" in msg
        assert "→" in msg
        assert "30.5" in msg
        assert "42.3%" in msg
        assert "105.70" in msg
        assert "82.10" in msg

    def test_format_with_none_values(self):
        from backend.core.market_regime import (
            MarketRegime,
            MarketRegimeResult,
            format_regime_alert,
        )

        ts = datetime(2026, 3, 11, 10, 0, 0, tzinfo=timezone.utc)
        result = MarketRegimeResult(
            symbol="NIFTY50",
            regime=MarketRegime.NEUTRAL,
            adx_value=None,
            vwap_consistency_pct=None,
            atr_value=None,
            atr_avg=None,
            is_confirmed=True,
            consecutive_count=2,
            timestamp=ts,
        )
        msg = format_regime_alert("NIFTY50", MarketRegime.TRENDING, MarketRegime.NEUTRAL, result)
        assert "REGIME CHANGE: NIFTY50" in msg
        assert "TRENDING" in msg
        assert "NEUTRAL" in msg
        # None values should render as N/A
        assert "N/A" in msg
        assert msg.count("N/A") == 4  # adx, vwap, atr, atr_avg all None

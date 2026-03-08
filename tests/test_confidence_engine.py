"""Tests for base confidence score calculation.

TDD tests for ConfidenceConfig, ConfidenceResult, and BaseConfidenceScorer.
"""

from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.pattern_detector import (
    CandleData,
    ChartPatternResult,
    Direction,
    PatternResult,
)
from backend.core.indicators.ema_engine import EMAResult


# --- Helpers ---

def _make_pattern(
    name: str = "Hammer",
    confidence: int = 55,
    direction: Direction = Direction.LONG,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
) -> PatternResult:
    return PatternResult(
        name=name,
        direction=direction,
        confidence=confidence,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=datetime(2026, 3, 8, 10, 0),
    )


def _make_chart_pattern(
    name: str = "Double Bottom",
    confidence: int = 80,
    symbol: str = "RELIANCE",
    timeframe: str = "15m",
) -> ChartPatternResult:
    return ChartPatternResult(
        name=name,
        direction=Direction.LONG,
        confidence=confidence,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=datetime(2026, 3, 8, 10, 0),
        support_level=Decimal("100"),
        resistance_level=Decimal("110"),
    )


def _make_ema_result(
    price_above_fast: bool = True,
    price_above_slow: bool = True,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
) -> EMAResult:
    return EMAResult(
        symbol=symbol,
        timeframe=timeframe,
        fast_ema=105.0,
        slow_ema=100.0,
        fast_period=20,
        slow_period=50,
        price_above_fast=price_above_fast,
        price_above_slow=price_above_slow,
    )


def _make_candle(
    close: float,
    volume: int = 100000,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
    timestamp: datetime | None = None,
) -> CandleData:
    return CandleData(
        open=Decimal(str(close)),
        high=Decimal(str(close + 1)),
        low=Decimal(str(close - 1)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp or datetime(2026, 3, 8, 10, 0),
    )


def _make_candle_sequence(
    closes: list[float],
    volumes: list[int] | None = None,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
) -> list[CandleData]:
    """Create a sequence of candles with incrementing timestamps."""
    if volumes is None:
        volumes = [100000] * len(closes)
    candles = []
    for i, (close, vol) in enumerate(zip(closes, volumes)):
        hour = 10 + (i * 5) // 60
        minute = (i * 5) % 60
        candles.append(_make_candle(
            close, vol, symbol, timeframe,
            datetime(2026, 3, 8, hour, minute),
        ))
    return candles


# ================================
# ConfidenceConfig Tests
# ================================

class TestConfidenceConfig:
    def test_defaults_returns_expected_values(self):
        from backend.core.confidence_engine import (
            ConfidenceConfig,
            DEFAULT_PATTERN_SCORES,
            DEFAULT_EMA_SCORES,
            DEFAULT_VOLUME_THRESHOLDS,
            DEFAULT_VOLUME_AVG_PERIOD,
            DEFAULT_MIN_CONFIDENCE,
        )

        config = ConfidenceConfig.defaults()
        assert config.pattern_scores == DEFAULT_PATTERN_SCORES
        assert config.ema_scores == DEFAULT_EMA_SCORES
        assert config.volume_thresholds == DEFAULT_VOLUME_THRESHOLDS
        assert config.volume_avg_period == DEFAULT_VOLUME_AVG_PERIOD
        assert config.min_confidence == DEFAULT_MIN_CONFIDENCE

    def test_frozen_immutability(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig.defaults()
        with pytest.raises(AttributeError):
            config.min_confidence = 99

    def test_get_pattern_score_known_types(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig.defaults()
        assert config.get_pattern_score("single") == 20
        assert config.get_pattern_score("dual") == 30
        assert config.get_pattern_score("triple") == 40
        assert config.get_pattern_score("chart") == 40

    def test_get_pattern_score_unknown_returns_zero(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig.defaults()
        assert config.get_pattern_score("unknown") == 0

    def test_get_ema_score_known_alignments(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig.defaults()
        assert config.get_ema_score("both") == 20
        assert config.get_ema_score("mixed") == 10
        assert config.get_ema_score("none") == 0

    def test_get_ema_score_unknown_returns_zero(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig.defaults()
        assert config.get_ema_score("unknown") == 0

    def test_from_database_loads_values(self):
        from backend.core.confidence_engine import ConfidenceConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="confidence_pattern_single", parameter_value="25", data_type="int"),
            MagicMock(parameter_name="confidence_pattern_dual", parameter_value="35", data_type="int"),
            MagicMock(parameter_name="confidence_pattern_triple", parameter_value="45", data_type="int"),
            MagicMock(parameter_name="confidence_pattern_chart", parameter_value="45", data_type="int"),
            MagicMock(parameter_name="confidence_ema_both", parameter_value="25", data_type="int"),
            MagicMock(parameter_name="confidence_ema_mixed", parameter_value="15", data_type="int"),
            MagicMock(parameter_name="confidence_volume_high_pct", parameter_value="2.0", data_type="float"),
            MagicMock(parameter_name="confidence_volume_high_score", parameter_value="15", data_type="int"),
            MagicMock(parameter_name="confidence_volume_normal_pct", parameter_value="1.2", data_type="float"),
            MagicMock(parameter_name="confidence_volume_normal_score", parameter_value="8", data_type="int"),
            MagicMock(parameter_name="confidence_volume_avg_period", parameter_value="30", data_type="int"),
            MagicMock(parameter_name="confidence_min_threshold", parameter_value="60", data_type="int"),
        ]
        config = ConfidenceConfig.from_database(mock_session)
        assert config.get_pattern_score("single") == 25
        assert config.get_pattern_score("dual") == 35
        assert config.get_ema_score("both") == 25
        assert config.volume_avg_period == 30
        assert config.min_confidence == 60

    def test_from_database_error_returns_defaults(self):
        from backend.core.confidence_engine import ConfidenceConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = ConfidenceConfig.from_database(mock_session)
        assert config == ConfidenceConfig.defaults()

    def test_from_database_empty_result_returns_defaults(self):
        from backend.core.confidence_engine import ConfidenceConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = ConfidenceConfig.from_database(mock_session)
        assert config == ConfidenceConfig.defaults()

    def test_from_database_partial_results_uses_defaults_for_missing(self):
        from backend.core.confidence_engine import ConfidenceConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="confidence_pattern_single", parameter_value="25", data_type="int"),
            MagicMock(parameter_name="confidence_min_threshold", parameter_value="60", data_type="int"),
        ]
        config = ConfidenceConfig.from_database(mock_session)
        assert config.get_pattern_score("single") == 25  # from DB
        assert config.get_pattern_score("dual") == 30  # default
        assert config.get_ema_score("both") == 20  # default
        assert config.min_confidence == 60  # from DB
        assert config.volume_avg_period == 20  # default


# ================================
# ConfidenceResult Tests
# ================================

class TestConfidenceResult:
    def test_creation_with_values(self):
        from backend.core.confidence_engine import ConfidenceResult

        result = ConfidenceResult(
            symbol="RELIANCE",
            timeframe="5m",
            pattern_score=20,
            ema_score=20,
            volume_score=10,
            total_score=50,
            max_possible=70,
            trade_allowed=True,
            pattern_name="Hammer",
            pattern_type="single",
        )
        assert result.total_score == 50
        assert result.trade_allowed is True
        assert result.max_possible == 70

    def test_threshold_boundary_below(self):
        from backend.core.confidence_engine import ConfidenceResult

        result = ConfidenceResult(
            symbol="RELIANCE",
            timeframe="5m",
            pattern_score=20,
            ema_score=20,
            volume_score=0,
            total_score=40,
            max_possible=70,
            trade_allowed=False,
            pattern_name="Hammer",
            pattern_type="single",
        )
        assert result.trade_allowed is False

    def test_frozen_immutability(self):
        from backend.core.confidence_engine import ConfidenceResult

        result = ConfidenceResult(
            symbol="RELIANCE", timeframe="5m",
            pattern_score=20, ema_score=20, volume_score=10,
            total_score=50, max_possible=70, trade_allowed=True,
            pattern_name="Hammer", pattern_type="single",
        )
        with pytest.raises(AttributeError):
            result.total_score = 99
        with pytest.raises(AttributeError):
            result.trade_allowed = False


# ================================
# BaseConfidenceScorer Tests
# ================================

class TestClassifyPattern:
    """Test pattern classification by confidence ranges."""

    def test_single_candlestick_low_confidence(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Doji", confidence=40)
        assert scorer.classify_pattern(pattern) == "single"

    def test_single_candlestick_high_confidence(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Marubozu", confidence=60)
        assert scorer.classify_pattern(pattern) == "single"

    def test_dual_candlestick(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Bullish Engulfing", confidence=65)
        assert scorer.classify_pattern(pattern) == "dual"

    def test_triple_candlestick(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Morning Star", confidence=75)
        assert scorer.classify_pattern(pattern) == "triple"

    def test_fake_breakout_high_confidence(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Fake Breakout", confidence=85)
        assert scorer.classify_pattern(pattern) == "triple"

    def test_chart_pattern_result(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_chart_pattern("Double Bottom", confidence=80)
        assert scorer.classify_pattern(pattern) == "chart"


class TestScorePattern:
    def test_single_gets_20(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_pattern(_make_pattern("Hammer", confidence=55)) == 20

    def test_dual_gets_30(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_pattern(_make_pattern("Bullish Engulfing", confidence=65)) == 30

    def test_triple_gets_40(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_pattern(_make_pattern("Morning Star", confidence=75)) == 40

    def test_chart_gets_40(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_pattern(_make_chart_pattern()) == 40


class TestScoreEMAAlignment:
    def test_both_above_gets_20(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        ema = _make_ema_result(price_above_fast=True, price_above_slow=True)
        assert scorer.score_ema_alignment(ema) == 20

    def test_fast_only_gets_10(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        ema = _make_ema_result(price_above_fast=True, price_above_slow=False)
        assert scorer.score_ema_alignment(ema) == 10

    def test_slow_only_gets_10(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        ema = _make_ema_result(price_above_fast=False, price_above_slow=True)
        assert scorer.score_ema_alignment(ema) == 10

    def test_neither_above_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        ema = _make_ema_result(price_above_fast=False, price_above_slow=False)
        assert scorer.score_ema_alignment(ema) == 0

    def test_none_ema_result_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_ema_alignment(None) == 0


class TestScoreVolume:
    def test_high_volume_above_150_pct(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # 20 candles at 100k volume + current candle at 200k (200% = >150%)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        assert scorer.score_volume(candles) == 10

    def test_normal_volume_above_100_pct(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # 20 candles at 100k + current at 120k (120% = >100% but ≤150%)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [120000],
        )
        assert scorer.score_volume(candles) == 5

    def test_low_volume_below_100_pct(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # 20 candles at 100k + current at 80k (80% = <100%)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [80000],
        )
        assert scorer.score_volume(candles) == 0

    def test_insufficient_data_single_candle_returns_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        candles = _make_candle_sequence([100.0], [100000])
        assert scorer.score_volume(candles) == 0

    def test_empty_candles_returns_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_volume([]) == 0

    def test_zero_avg_volume_returns_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        candles = _make_candle_sequence(
            [100.0] * 21,
            [0] * 20 + [100000],
        )
        assert scorer.score_volume(candles) == 0

    def test_exact_150_pct_gets_5_not_10(self):
        """Exactly 150% is NOT > 1.5, so gets 5 points."""
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [150000],
        )
        assert scorer.score_volume(candles) == 5


class TestCalculate:
    """Test full confidence calculation."""

    def test_max_score_70(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Morning Star", confidence=75)  # triple=40
        ema = _make_ema_result(True, True)  # both=20
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],  # >150%=10
        )
        result = scorer.calculate(pattern, ema, candles)
        assert result.pattern_score == 40
        assert result.ema_score == 20
        assert result.volume_score == 10
        assert result.total_score == 70
        assert result.max_possible == 70
        assert result.trade_allowed is True

    def test_threshold_boundary_49_blocked(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # single=20 + mixed=10 + high=10 = 40 (<50)
        pattern = _make_pattern("Hammer", confidence=55)
        ema = _make_ema_result(True, False)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        result = scorer.calculate(pattern, ema, candles)
        assert result.total_score == 40
        assert result.trade_allowed is False

    def test_threshold_boundary_50_allowed(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # dual=30 + both=20 + low=0 = 50 (>=50)
        pattern = _make_pattern("Bullish Engulfing", confidence=65)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [80000],
        )
        result = scorer.calculate(pattern, ema, candles)
        assert result.total_score == 50
        assert result.trade_allowed is True

    def test_none_ema_still_works(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Morning Star", confidence=75)  # triple=40
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],  # >150%=10
        )
        result = scorer.calculate(pattern, None, candles)
        assert result.ema_score == 0
        assert result.total_score == 50  # 40 + 0 + 10
        assert result.trade_allowed is True

    def test_result_has_pattern_info(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Hammer", confidence=55)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence([100.0] * 21, [100000] * 21)
        result = scorer.calculate(pattern, ema, candles)
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "5m"
        assert result.pattern_name == "Hammer"
        assert result.pattern_type == "single"

    def test_chart_pattern_input(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_chart_pattern("Double Bottom", confidence=80)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence([100.0] * 21, [100000] * 21)
        result = scorer.calculate(pattern, ema, candles)
        assert result.pattern_score == 40
        assert result.pattern_type == "chart"


class TestCalculateWithCustomConfig:
    """Test scorer with non-default config values."""

    def test_custom_pattern_scores_change_result(self):
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig

        config = ConfidenceConfig(
            pattern_scores=(("single", 10), ("dual", 20), ("triple", 30), ("chart", 30)),
        )
        scorer = BaseConfidenceScorer(config=config)
        pattern = _make_pattern("Hammer", confidence=55)  # single
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence([100.0] * 21, [100000] * 21)
        result = scorer.calculate(pattern, ema, candles)
        assert result.pattern_score == 10  # custom, not default 20

    def test_custom_min_confidence_threshold(self):
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig

        config = ConfidenceConfig(min_confidence=30)
        scorer = BaseConfidenceScorer(config=config)
        # single=20 + none=0 + low=0 = 20 — below default 50 but above custom 30
        pattern = _make_pattern("Hammer", confidence=55)
        candles = _make_candle_sequence([100.0] * 21, [100000] * 20 + [80000])
        result = scorer.calculate(pattern, None, candles)
        assert result.total_score == 20
        assert result.trade_allowed is False  # 20 < 30


class TestCalculateBatch:
    def test_multiple_entries(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        entries = [
            (_make_pattern("Hammer", confidence=55), _make_ema_result(True, True), _make_candle_sequence([100.0] * 21, [100000] * 21)),
            (_make_pattern("Morning Star", confidence=75), _make_ema_result(True, True), _make_candle_sequence([100.0] * 21, [100000] * 21)),
        ]
        results = scorer.calculate_batch(entries)
        assert len(results) == 2
        assert results[0].pattern_type == "single"
        assert results[1].pattern_type == "triple"

    def test_empty_input_returns_empty(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.calculate_batch([]) == []

    def test_error_in_one_does_not_crash_others(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        good_entry = (_make_pattern("Hammer", confidence=55), _make_ema_result(True, True), _make_candle_sequence([100.0] * 21, [100000] * 21))
        # Bad entry: None pattern will cause error
        bad_entry = (None, _make_ema_result(True, True), _make_candle_sequence([100.0] * 21, [100000] * 21))
        results = scorer.calculate_batch([good_entry, bad_entry, good_entry])
        assert len(results) == 2  # 2 good, 1 skipped

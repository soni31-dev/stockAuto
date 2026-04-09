"""Tests for base confidence score calculation with threshold enforcement.

TDD tests for ConfidenceConfig, ConfidenceResult, BaseConfidenceScorer,
and confidence level classification (BLOCKED/NORMAL/HIGH).
"""

import logging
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
        from backend.core.confidence_engine import ConfidenceResult, MAX_BASE_SCORE

        result = ConfidenceResult(
            symbol="RELIANCE",
            timeframe="5m",
            pattern_score=20,
            ema_score=20,
            volume_score=10,
            total_score=50,
            max_possible=MAX_BASE_SCORE,
            trade_allowed=True,
            pattern_name="Hammer",
            pattern_type="single",
        )
        assert result.total_score == 50
        assert result.trade_allowed is True
        assert result.max_possible == 90

    def test_threshold_boundary_below(self):
        from backend.core.confidence_engine import ConfidenceResult, MAX_BASE_SCORE

        result = ConfidenceResult(
            symbol="RELIANCE",
            timeframe="5m",
            pattern_score=20,
            ema_score=20,
            volume_score=0,
            total_score=40,
            max_possible=MAX_BASE_SCORE,
            trade_allowed=False,
            pattern_name="Hammer",
            pattern_type="single",
        )
        assert result.trade_allowed is False

    def test_frozen_immutability(self):
        from backend.core.confidence_engine import ConfidenceResult, MAX_BASE_SCORE

        result = ConfidenceResult(
            symbol="RELIANCE", timeframe="5m",
            pattern_score=20, ema_score=20, volume_score=10,
            total_score=50, max_possible=MAX_BASE_SCORE, trade_allowed=True,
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

    def test_max_score_without_rsi_macd(self):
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
        assert result.max_possible == 90
        assert result.rsi_score == 0
        assert result.macd_score == 0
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

    def test_threshold_boundary_60_allowed(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # triple=40 + both=20 + low=0 = 60 (>=60)
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [80000],
        )
        result = scorer.calculate(pattern, ema, candles)
        assert result.total_score == 60
        assert result.trade_allowed is True

    def test_threshold_boundary_59_blocked(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # dual=30 + both=20 + low=0 = 50 (<60)
        pattern = _make_pattern("Bullish Engulfing", confidence=65)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [80000],
        )
        result = scorer.calculate(pattern, ema, candles)
        assert result.total_score == 50
        assert result.trade_allowed is False

    def test_none_ema_still_works(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Morning Star", confidence=75)  # triple=40
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],  # >150%=10
        )
        rsi = _make_rsi_result(50.0)  # neutral=10
        result = scorer.calculate(pattern, None, candles, rsi_result=rsi)
        assert result.ema_score == 0
        assert result.total_score == 60  # 40 + 0 + 10 + 10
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


# ================================
# RSI Scoring Tests
# ================================

def _make_rsi_result(rsi_value: float | None = 50.0):
    from backend.core.indicators.rsi_engine import RSIResult
    return RSIResult(symbol="RELIANCE", timeframe="5m", rsi_value=rsi_value, rsi_period=14)


def _make_macd_result(histogram_increasing: bool = True):
    from backend.core.indicators.macd_engine import MACDResult
    return MACDResult(
        symbol="RELIANCE", timeframe="5m",
        macd_line=1.0, signal_line=0.5, histogram=0.5,
        histogram_increasing=histogram_increasing,
    )


class TestScoreRSI:
    def test_rsi_50_gets_10(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(50.0)) == 10

    def test_rsi_40_boundary_gets_10(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(40.0)) == 10

    def test_rsi_60_boundary_gets_10(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(60.0)) == 10

    def test_rsi_39_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(39.0)) == 0

    def test_rsi_61_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(61.0)) == 0

    def test_rsi_overbought_75_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(75.0)) == 0

    def test_rsi_oversold_25_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(25.0)) == 0

    def test_rsi_none_result_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(None) == 0

    def test_rsi_none_value_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_rsi(_make_rsi_result(None)) == 0


# ================================
# MACD Scoring Tests
# ================================

class TestScoreMACD:
    def test_histogram_increasing_gets_10(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_macd(_make_macd_result(histogram_increasing=True)) == 10

    def test_histogram_decreasing_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_macd(_make_macd_result(histogram_increasing=False)) == 0

    def test_macd_none_gets_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.score_macd(None) == 0


# ================================
# Calculate with RSI/MACD Tests
# ================================

class TestCalculateWithRSIMACD:
    def test_max_score_90(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Morning Star", confidence=75)  # triple=40
        ema = _make_ema_result(True, True)  # both=20
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],  # >150%=10
        )
        rsi = _make_rsi_result(50.0)  # neutral=10
        macd = _make_macd_result(True)  # increasing=10
        result = scorer.calculate(pattern, ema, candles, rsi, macd)
        assert result.total_score == 90
        assert result.max_possible == 90
        assert result.rsi_score == 10
        assert result.macd_score == 10

    def test_rsi_only(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Hammer", confidence=55)  # single=20
        ema = _make_ema_result(True, True)  # both=20
        candles = _make_candle_sequence([100.0] * 21, [100000] * 21)
        rsi = _make_rsi_result(50.0)  # neutral=10
        result = scorer.calculate(pattern, ema, candles, rsi_result=rsi)
        assert result.rsi_score == 10
        assert result.macd_score == 0
        assert result.total_score == 50  # 20+20+0+10+0

    def test_macd_only(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Hammer", confidence=55)  # single=20
        ema = _make_ema_result(True, True)  # both=20
        candles = _make_candle_sequence([100.0] * 21, [100000] * 21)
        macd = _make_macd_result(True)  # increasing=10
        result = scorer.calculate(pattern, ema, candles, macd_result=macd)
        assert result.rsi_score == 0
        assert result.macd_score == 10
        assert result.total_score == 50  # 20+20+0+0+10

    def test_backward_compat_no_rsi_macd(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Hammer", confidence=55)  # single=20
        ema = _make_ema_result(True, True)  # both=20
        candles = _make_candle_sequence([100.0] * 21, [100000] * 21)
        result = scorer.calculate(pattern, ema, candles)
        assert result.rsi_score == 0
        assert result.macd_score == 0
        assert result.total_score == 40  # 20+20+0+0+0

    def test_batch_with_rsi_macd_5_tuple(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        entries = [
            (
                _make_pattern("Morning Star", confidence=75),
                _make_ema_result(True, True),
                _make_candle_sequence([100.0] * 21, [100000] * 21),
                _make_rsi_result(50.0),
                _make_macd_result(True),
            ),
        ]
        results = scorer.calculate_batch(entries)
        assert len(results) == 1
        assert results[0].rsi_score == 10
        assert results[0].macd_score == 10

    def test_batch_backward_compat_3_tuple(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        entries = [
            (
                _make_pattern("Hammer", confidence=55),
                _make_ema_result(True, True),
                _make_candle_sequence([100.0] * 21, [100000] * 21),
            ),
        ]
        results = scorer.calculate_batch(entries)
        assert len(results) == 1
        assert results[0].rsi_score == 0
        assert results[0].macd_score == 0


# ================================
# Confidence Threshold Enforcement Tests (Story 3.7)
# ================================

class TestConfidenceConfigThresholdFields:
    """Test new ConfidenceConfig fields for threshold enforcement."""

    def test_defaults_include_high_threshold(self):
        from backend.core.confidence_engine import (
            ConfidenceConfig,
            DEFAULT_HIGH_CONFIDENCE,
        )

        config = ConfidenceConfig.defaults()
        assert config.high_threshold == DEFAULT_HIGH_CONFIDENCE
        assert config.high_threshold == 70

    def test_defaults_include_position_size_bonus(self):
        from backend.core.confidence_engine import (
            ConfidenceConfig,
            DEFAULT_POSITION_SIZE_BONUS,
        )

        config = ConfidenceConfig.defaults()
        assert config.position_size_bonus == DEFAULT_POSITION_SIZE_BONUS
        assert config.position_size_bonus == 0.20

    def test_custom_high_threshold(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig(high_threshold=80)
        assert config.high_threshold == 80

    def test_custom_position_size_bonus(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig(position_size_bonus=0.30)
        assert config.position_size_bonus == 0.30

    def test_from_database_loads_new_params(self):
        from backend.core.confidence_engine import ConfidenceConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="confidence_high_threshold", parameter_value="75", data_type="int"),
            MagicMock(parameter_name="confidence_position_size_bonus", parameter_value="0.25", data_type="float"),
            MagicMock(parameter_name="confidence_min_threshold", parameter_value="55", data_type="int"),
        ]
        config = ConfidenceConfig.from_database(mock_session)
        assert config.high_threshold == 75
        assert config.position_size_bonus == 0.25
        assert config.min_confidence == 55

    def test_from_database_partial_uses_defaults_for_new_fields(self):
        from backend.core.confidence_engine import ConfidenceConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="confidence_min_threshold", parameter_value="60", data_type="int"),
        ]
        config = ConfidenceConfig.from_database(mock_session)
        assert config.min_confidence == 60
        assert config.high_threshold == 70  # default
        assert config.position_size_bonus == 0.20  # default

    def test_frozen_immutability_new_fields(self):
        from backend.core.confidence_engine import ConfidenceConfig

        config = ConfidenceConfig.defaults()
        with pytest.raises(AttributeError):
            config.high_threshold = 80
        with pytest.raises(AttributeError):
            config.position_size_bonus = 0.5


class TestConfidenceResultThresholdFields:
    """Test new ConfidenceResult fields for threshold enforcement."""

    def test_default_confidence_level_is_normal(self):
        from backend.core.confidence_engine import ConfidenceResult, MAX_BASE_SCORE

        result = ConfidenceResult(
            symbol="RELIANCE", timeframe="5m",
            pattern_score=20, ema_score=20, volume_score=10,
            total_score=50, max_possible=MAX_BASE_SCORE, trade_allowed=True,
            pattern_name="Hammer", pattern_type="single",
        )
        assert result.confidence_level == "NORMAL"
        assert result.block_reason == ""
        assert result.position_size_modifier == 1.0

    def test_blocked_result_fields(self):
        from backend.core.confidence_engine import ConfidenceResult, MAX_BASE_SCORE

        result = ConfidenceResult(
            symbol="RELIANCE", timeframe="5m",
            pattern_score=20, ema_score=10, volume_score=0,
            total_score=30, max_possible=MAX_BASE_SCORE, trade_allowed=False,
            pattern_name="Hammer", pattern_type="single",
            confidence_level="BLOCKED",
            block_reason="CONFIDENCE_TOO_LOW",
            position_size_modifier=0.0,
        )
        assert result.confidence_level == "BLOCKED"
        assert result.block_reason == "CONFIDENCE_TOO_LOW"
        assert result.position_size_modifier == 0.0

    def test_high_result_fields(self):
        from backend.core.confidence_engine import ConfidenceResult, MAX_BASE_SCORE

        result = ConfidenceResult(
            symbol="RELIANCE", timeframe="5m",
            pattern_score=40, ema_score=20, volume_score=10,
            total_score=80, max_possible=MAX_BASE_SCORE, trade_allowed=True,
            pattern_name="Morning Star", pattern_type="triple",
            rsi_score=10,
            confidence_level="HIGH",
            position_size_modifier=1.2,
        )
        assert result.confidence_level == "HIGH"
        assert result.block_reason == ""
        assert result.position_size_modifier == 1.2

    def test_frozen_immutability_new_fields(self):
        from backend.core.confidence_engine import ConfidenceResult, MAX_BASE_SCORE

        result = ConfidenceResult(
            symbol="RELIANCE", timeframe="5m",
            pattern_score=20, ema_score=20, volume_score=10,
            total_score=50, max_possible=MAX_BASE_SCORE, trade_allowed=True,
            pattern_name="Hammer", pattern_type="single",
        )
        with pytest.raises(AttributeError):
            result.confidence_level = "HIGH"
        with pytest.raises(AttributeError):
            result.block_reason = "test"
        with pytest.raises(AttributeError):
            result.position_size_modifier = 0.5


class TestClassifyConfidenceLevel:
    """Test confidence level classification at boundary values."""

    def test_score_0_blocked(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(0) == "BLOCKED"

    def test_score_49_blocked(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(49) == "BLOCKED"

    def test_score_50_blocked(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(50) == "BLOCKED"

    def test_score_59_blocked(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(59) == "BLOCKED"

    def test_score_60_normal(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(60) == "NORMAL"

    def test_score_70_normal(self):
        """Score 70 is NORMAL — must be strictly >70 for HIGH."""
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(70) == "NORMAL"

    def test_score_71_high(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(71) == "HIGH"

    def test_score_90_high(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.classify_confidence_level(90) == "HIGH"

    def test_custom_thresholds(self):
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig

        config = ConfidenceConfig(min_confidence=30, high_threshold=60)
        scorer = BaseConfidenceScorer(config=config)
        assert scorer.classify_confidence_level(29) == "BLOCKED"
        assert scorer.classify_confidence_level(30) == "NORMAL"
        assert scorer.classify_confidence_level(60) == "NORMAL"
        assert scorer.classify_confidence_level(61) == "HIGH"


class TestGetBlockReason:
    def test_blocked_returns_confidence_too_low(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.get_block_reason("BLOCKED") == "CONFIDENCE_TOO_LOW"

    def test_normal_returns_empty(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.get_block_reason("NORMAL") == ""

    def test_high_returns_empty(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.get_block_reason("HIGH") == ""


class TestGetPositionSizeModifier:
    def test_blocked_returns_0(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.get_position_size_modifier("BLOCKED") == 0.0

    def test_normal_returns_1(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.get_position_size_modifier("NORMAL") == 1.0

    def test_high_returns_1_plus_bonus(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        assert scorer.get_position_size_modifier("HIGH") == 1.2

    def test_custom_bonus(self):
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig

        config = ConfidenceConfig(position_size_bonus=0.30)
        scorer = BaseConfidenceScorer(config=config)
        assert scorer.get_position_size_modifier("HIGH") == 1.3


class TestCalculateThresholdEnforcement:
    """Test full calculate() with confidence tier classification."""

    def test_blocked_score_40(self):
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
        assert result.confidence_level == "BLOCKED"
        assert result.block_reason == "CONFIDENCE_TOO_LOW"
        assert result.position_size_modifier == 0.0

    def test_normal_score_60(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # triple=40 + both=20 + low=0 = 60 (>=60 and <=70)
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [80000],
        )
        result = scorer.calculate(pattern, ema, candles)
        assert result.total_score == 60
        assert result.trade_allowed is True
        assert result.confidence_level == "NORMAL"
        assert result.block_reason == ""
        assert result.position_size_modifier == 1.0

    def test_normal_score_70(self):
        """Score 70 is NORMAL, not HIGH (requires >70)."""
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # triple=40 + both=20 + high=10 = 70
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        result = scorer.calculate(pattern, ema, candles)
        assert result.total_score == 70
        assert result.trade_allowed is True
        assert result.confidence_level == "NORMAL"
        assert result.block_reason == ""
        assert result.position_size_modifier == 1.0

    def test_high_score_80(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # triple=40 + both=20 + high=10 + rsi=10 = 80 (>70)
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        rsi = _make_rsi_result(50.0)
        result = scorer.calculate(pattern, ema, candles, rsi_result=rsi)
        assert result.total_score == 80
        assert result.trade_allowed is True
        assert result.confidence_level == "HIGH"
        assert result.block_reason == ""
        assert result.position_size_modifier == 1.2

    def test_high_score_90_max(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # triple=40 + both=20 + high=10 + rsi=10 + macd=10 = 90 (>70)
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        rsi = _make_rsi_result(50.0)
        macd = _make_macd_result(True)
        result = scorer.calculate(pattern, ema, candles, rsi, macd)
        assert result.total_score == 90
        assert result.confidence_level == "HIGH"
        assert result.position_size_modifier == 1.2

    def test_blocked_trade_logs_info(self, caplog):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        pattern = _make_pattern("Hammer", confidence=55)
        ema = _make_ema_result(True, False)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        with caplog.at_level(logging.INFO, logger="backend.core.confidence_engine"):
            result = scorer.calculate(pattern, ema, candles)

        assert result.trade_allowed is False
        assert any(
            "Trade blocked for RELIANCE on 5m: CONFIDENCE_TOO_LOW (score=40, threshold=60)"
            in record.message
            for record in caplog.records
        )

    def test_normal_trade_does_not_log(self, caplog):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        # triple=40 + both=20 + low=0 = 60 (>=60, NORMAL)
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [80000],
        )
        with caplog.at_level(logging.INFO, logger="backend.core.confidence_engine"):
            scorer.calculate(pattern, ema, candles)

        blocked_logs = [r for r in caplog.records if "Trade blocked" in r.message]
        assert len(blocked_logs) == 0


class TestCalculateThresholdCustomConfig:
    """Test threshold enforcement with custom config values."""

    def test_custom_high_threshold_80(self):
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig

        config = ConfidenceConfig(high_threshold=80)
        scorer = BaseConfidenceScorer(config=config)
        # triple=40 + both=20 + high=10 + rsi=10 = 80 — at threshold, not above
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        rsi = _make_rsi_result(50.0)
        result = scorer.calculate(pattern, ema, candles, rsi_result=rsi)
        assert result.total_score == 80
        assert result.confidence_level == "NORMAL"  # 80 is NOT > 80
        assert result.position_size_modifier == 1.0

    def test_custom_position_size_bonus_30(self):
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig

        config = ConfidenceConfig(position_size_bonus=0.30)
        scorer = BaseConfidenceScorer(config=config)
        # triple=40 + both=20 + high=10 + rsi=10 = 80 (>70)
        pattern = _make_pattern("Morning Star", confidence=75)
        ema = _make_ema_result(True, True)
        candles = _make_candle_sequence(
            [100.0] * 21,
            [100000] * 20 + [200000],
        )
        rsi = _make_rsi_result(50.0)
        result = scorer.calculate(pattern, ema, candles, rsi_result=rsi)
        assert result.total_score == 80
        assert result.confidence_level == "HIGH"
        assert result.position_size_modifier == 1.3  # 1.0 + 0.30


class TestBatchThresholdEnforcement:
    """Test batch calculation with mixed confidence levels."""

    def test_mixed_levels_in_batch(self):
        from backend.core.confidence_engine import BaseConfidenceScorer

        scorer = BaseConfidenceScorer()
        candles_low = _make_candle_sequence([100.0] * 21, [100000] * 20 + [80000])
        candles_high = _make_candle_sequence([100.0] * 21, [100000] * 20 + [200000])

        entries = [
            # single=20 + none=0 + low=0 = 20 → BLOCKED
            (
                _make_pattern("Hammer", confidence=55),
                None,
                candles_low,
                None,
                None,
            ),
            # triple=40 + both=20 + low=0 = 60 → NORMAL
            (
                _make_pattern("Morning Star", confidence=75),
                _make_ema_result(True, True),
                candles_low,
                None,
                None,
            ),
            # triple=40 + both=20 + high=10 + rsi=10 = 80 → HIGH
            (
                _make_pattern("Morning Star", confidence=75),
                _make_ema_result(True, True),
                candles_high,
                _make_rsi_result(50.0),
                None,
            ),
        ]
        results = scorer.calculate_batch(entries)
        assert len(results) == 3

        # Blocked
        assert results[0].confidence_level == "BLOCKED"
        assert results[0].trade_allowed is False
        assert results[0].block_reason == "CONFIDENCE_TOO_LOW"
        assert results[0].position_size_modifier == 0.0

        # Normal
        assert results[1].confidence_level == "NORMAL"
        assert results[1].trade_allowed is True
        assert results[1].block_reason == ""
        assert results[1].position_size_modifier == 1.0

        # High
        assert results[2].confidence_level == "HIGH"
        assert results[2].trade_allowed is True
        assert results[2].block_reason == ""
        assert results[2].position_size_modifier == 1.2


# ============================================================================
# Event Adjustment Integration Tests (Story 5.2)
# ============================================================================


class TestEventAdjustmentIntegration:
    """Test confidence engine integration with event-based threshold adjustments."""

    def setup_method(self):
        from backend.core.confidence_engine import BaseConfidenceScorer, ConfidenceConfig
        self.scorer = BaseConfidenceScorer(ConfidenceConfig.defaults())

    def _make_event_adjustment(
        self,
        total_adjustment: int = 15,
        trading_enabled: bool = True,
        active_events: tuple[str, ...] = ("RBI_POLICY",),
        details: tuple[tuple[str, int], ...] | None = None,
    ):
        from backend.services.event_adjustment_service import EventAdjustment
        if details is None:
            # Distribute total evenly across events for data consistency
            n = len(active_events)
            if n <= 1:
                details = tuple((e, total_adjustment) for e in active_events)
            else:
                per_event = total_adjustment // n
                remainder = total_adjustment - per_event * n
                details = tuple(
                    (e, per_event + (1 if i < remainder else 0))
                    for i, e in enumerate(active_events)
                )
        return EventAdjustment(
            total_confidence_adjustment=total_adjustment,
            trading_enabled=trading_enabled,
            active_events=active_events,
            details=details,
        )

    def test_calculate_without_event_adjustment_unchanged(self):
        """calculate() without event_adjustment works exactly as before (backward compat)."""
        pattern = _make_pattern(confidence=75)  # triple → 40
        ema = _make_ema_result(price_above_fast=True, price_above_slow=True)  # both → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [80000])  # low vol → 0

        result = self.scorer.calculate(pattern, ema, candles)
        assert result.total_score == 60  # 40+20+0
        assert result.trade_allowed is True
        assert result.confidence_level == "NORMAL"
        assert result.block_reason == ""
        assert result.event_adjusted_threshold is None
        assert result.event_active_events == ()

    def test_event_adjustment_raises_threshold(self):
        """Event adjustment raises threshold, blocking previously allowed scores (AC #1)."""
        pattern = _make_pattern(confidence=75)  # triple → 40
        ema = _make_ema_result(price_above_fast=True, price_above_slow=True)  # → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [80000])  # → 0
        # total = 60, base threshold = 60 → would be NORMAL
        # With +15 adjustment → threshold = 75, score 60 < 75 → BLOCKED

        adj = self._make_event_adjustment(total_adjustment=15)
        result = self.scorer.calculate(pattern, ema, candles, event_adjustment=adj)
        assert result.total_score == 60
        assert result.trade_allowed is False
        assert result.block_reason == "EVENT_CONFIDENCE_TOO_LOW"
        assert result.event_adjusted_threshold == 75
        assert "RBI_POLICY" in result.event_active_events

    def test_event_adjustment_zero_no_effect(self):
        """Zero adjustment has no effect on threshold."""
        pattern = _make_pattern(confidence=75)  # triple → 40
        ema = _make_ema_result(price_above_fast=True, price_above_slow=True)  # → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [80000])  # → 0
        # total = 60, threshold = 60 → NORMAL

        adj = self._make_event_adjustment(total_adjustment=0, active_events=())
        result = self.scorer.calculate(pattern, ema, candles, event_adjustment=adj)
        assert result.trade_allowed is True
        assert result.event_adjusted_threshold is None

    def test_event_trading_disabled_blocks_all(self):
        """trading_enabled=False blocks trades regardless of score (AC #4)."""
        pattern = _make_chart_pattern(confidence=95)  # chart → 40
        ema = _make_ema_result()  # → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [200000])  # → 10
        rsi = MagicMock()
        rsi.rsi_value = 50  # → 10
        macd = MagicMock()
        macd.histogram_increasing = True  # → 10
        # total = 90 — normally HIGH

        adj = self._make_event_adjustment(
            total_adjustment=0,
            trading_enabled=False,
            active_events=("UNION_BUDGET",),
        )
        result = self.scorer.calculate(pattern, ema, candles, rsi, macd, event_adjustment=adj)
        assert result.trade_allowed is False
        assert result.block_reason == "EVENT_TRADING_DISABLED"
        assert result.confidence_level == "BLOCKED"
        assert result.position_size_modifier == 0.0
        assert "UNION_BUDGET" in result.event_active_events

    def test_event_adjustment_cumulative(self):
        """Cumulative adjustment from multiple events (AC #2)."""
        pattern = _make_pattern(confidence=70)  # triple → 40
        ema = _make_ema_result()  # → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [200000])  # → 10
        # total = 70, base threshold = 60

        adj = self._make_event_adjustment(
            total_adjustment=25,
            active_events=("RBI_POLICY", "FO_EXPIRY"),
            details=(("RBI_POLICY", 15), ("FO_EXPIRY", 10)),
        )
        result = self.scorer.calculate(pattern, ema, candles, event_adjustment=adj)
        # threshold = 60 + 25 = 85, score 70 < 85 → BLOCKED
        assert result.trade_allowed is False
        assert result.block_reason == "EVENT_CONFIDENCE_TOO_LOW"
        assert result.event_adjusted_threshold == 85

    def test_event_adjustment_clamped_to_100(self):
        """Threshold clamped to 100 when adjustment too large (AC #3)."""
        pattern = _make_pattern(confidence=55)
        ema = _make_ema_result()
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [200000])

        adj = self._make_event_adjustment(total_adjustment=60)
        result = self.scorer.calculate(pattern, ema, candles, event_adjustment=adj)
        # threshold = min(60 + 60, 100) = 100
        assert result.event_adjusted_threshold == 100
        assert result.trade_allowed is False

    def test_event_adjustment_score_still_passes(self):
        """High score still passes even with event adjustment."""
        pattern = _make_chart_pattern(confidence=90)  # chart → 40
        ema = _make_ema_result()  # → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [200000])  # → 10
        rsi = MagicMock()
        rsi.rsi_value = 50  # → 10
        macd = MagicMock()
        macd.histogram_increasing = True  # → 10
        # total = 90

        adj = self._make_event_adjustment(total_adjustment=10, active_events=("FO_EXPIRY",))
        result = self.scorer.calculate(pattern, ema, candles, rsi, macd, event_adjustment=adj)
        # threshold = 60 + 10 = 70, score 90 > 70 → HIGH
        assert result.trade_allowed is True
        assert result.confidence_level == "HIGH"
        assert result.event_adjusted_threshold == 70

    def test_event_active_events_in_result(self):
        """ConfidenceResult includes active event types."""
        pattern = _make_pattern(confidence=55)
        ema = _make_ema_result()
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [200000])

        adj = self._make_event_adjustment(
            total_adjustment=10,
            active_events=("FO_EXPIRY", "US_FED_DECISION"),
        )
        result = self.scorer.calculate(pattern, ema, candles, event_adjustment=adj)
        assert result.event_active_events == ("FO_EXPIRY", "US_FED_DECISION")

    def test_batch_with_event_adjustment(self):
        """calculate_batch() applies event_adjustment to all entries."""
        pattern_low = _make_pattern(confidence=55)   # single → 20
        pattern_high = _make_chart_pattern()          # chart → 40
        ema = _make_ema_result()                      # → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [200000])  # → 10

        adj = self._make_event_adjustment(total_adjustment=15, active_events=("RBI_POLICY",))
        entries = [
            (pattern_low, ema, candles, None, None),   # total 50, threshold 75 → BLOCKED
            (pattern_high, ema, candles, _make_rsi_result(50.0), None),  # total 80, threshold 75 → HIGH (>70)
        ]
        results = self.scorer.calculate_batch(entries, event_adjustment=adj)
        assert len(results) == 2
        assert results[0].trade_allowed is False
        assert results[0].block_reason == "EVENT_CONFIDENCE_TOO_LOW"
        assert results[1].trade_allowed is True
        assert results[1].confidence_level == "HIGH"  # 80 > 70

    def test_batch_without_event_adjustment_unchanged(self):
        """calculate_batch() without event_adjustment works as before."""
        pattern = _make_pattern(confidence=75)  # triple → 40
        ema = _make_ema_result()  # → 20
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [80000])  # → 0
        # total = 60, threshold = 60 → NORMAL

        entries = [(pattern, ema, candles)]
        results = self.scorer.calculate_batch(entries)
        assert len(results) == 1
        assert results[0].trade_allowed is True
        assert results[0].event_adjusted_threshold is None

    def test_classify_with_threshold_override(self):
        """classify_confidence_level() accepts threshold_override."""
        assert self.scorer.classify_confidence_level(55, threshold_override=60) == "BLOCKED"
        assert self.scorer.classify_confidence_level(65, threshold_override=60) == "NORMAL"
        assert self.scorer.classify_confidence_level(75, threshold_override=60) == "HIGH"

    def test_get_block_reason_event_adjusted(self):
        """get_block_reason() returns EVENT_CONFIDENCE_TOO_LOW when event_adjusted=True."""
        assert self.scorer.get_block_reason("BLOCKED", event_adjusted=True) == "EVENT_CONFIDENCE_TOO_LOW"
        assert self.scorer.get_block_reason("BLOCKED", event_adjusted=False) == "CONFIDENCE_TOO_LOW"
        assert self.scorer.get_block_reason("NORMAL", event_adjusted=True) == ""

    def test_event_adjustment_clamped_logs_warning(self, caplog):
        """Warning is logged when threshold clamped to 100 (AC #3)."""
        import logging

        pattern = _make_pattern(confidence=55)
        ema = _make_ema_result()
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [200000])

        adj = self._make_event_adjustment(total_adjustment=60)
        with caplog.at_level(logging.WARNING, logger="backend.core.confidence_engine"):
            self.scorer.calculate(pattern, ema, candles, event_adjustment=adj)
        assert any("clamped to 100" in r.message for r in caplog.records)

    def test_negative_event_adjustment_lowers_threshold(self):
        """Negative adjustment lowers the effective threshold."""
        pattern = _make_pattern(confidence=55)  # single → 20
        ema = _make_ema_result(price_above_fast=False, price_above_slow=False)  # none → 0
        candles = _make_candle_sequence([100] * 21, [100000] * 20 + [80000])  # low vol → 0
        # total = 20, base threshold = 60 → BLOCKED normally
        # With -25 adjustment → threshold = max(0, 35), score 20 < 35 → still BLOCKED

        adj = self._make_event_adjustment(total_adjustment=-25, active_events=("BENIGN_EVENT",))
        result = self.scorer.calculate(pattern, ema, candles, event_adjustment=adj)
        assert result.event_adjusted_threshold == 35
        assert result.trade_allowed is False  # 20 < 35

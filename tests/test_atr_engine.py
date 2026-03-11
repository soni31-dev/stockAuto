"""Tests for ATR (Average True Range) volatility classification engine.

Story 6.3: ATR Volatility Classification.
Tests cover config, result, ATR math, ATR%, ATR average,
volatility classification, caching, and batch processing.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.indicators.atr_engine import (
    DEFAULT_ATR_AVERAGE_PERIOD,
    DEFAULT_ATR_ELEVATED_MULTIPLIER,
    DEFAULT_ATR_PCT_HIGH_THRESHOLD,
    DEFAULT_ATR_PCT_LOW_THRESHOLD,
    DEFAULT_ATR_PERIOD,
    DEFAULT_ATR_VOLATILE_MULTIPLIER,
    ATRCalculator,
    ATRConfig,
    ATRResult,
)
from backend.core.pattern_detector import CandleData


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_candle(
    high: float,
    low: float,
    close: float,
    timestamp: datetime,
    open_: float | None = None,
    volume: int = 1000,
    symbol: str = "RELIANCE",
    timeframe: str = "15m",
) -> CandleData:
    return CandleData(
        open=Decimal(str(open_ if open_ is not None else close)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp,
    )


def _make_candle_sequence(
    count: int,
    base_high: float = 105.0,
    base_low: float = 95.0,
    base_close: float = 100.0,
    high_step: float = 1.0,
    low_step: float = 1.0,
    close_step: float = 0.5,
    symbol: str = "RELIANCE",
    timeframe: str = "15m",
) -> list[CandleData]:
    base_ts = datetime(2026, 3, 8, 9, 15)
    candles = []
    for i in range(count):
        candles.append(
            _make_candle(
                high=base_high + i * high_step,
                low=base_low + i * low_step,
                close=base_close + i * close_step,
                timestamp=base_ts + timedelta(minutes=i * 5),
                symbol=symbol,
                timeframe=timeframe,
            )
        )
    return candles


# ===================================================================
# TestATRConfig
# ===================================================================


class TestATRConfig:
    def test_defaults(self):
        cfg = ATRConfig.defaults()
        assert cfg.period == 14
        assert cfg.average_period == 20
        assert cfg.volatile_multiplier == 2.0
        assert cfg.elevated_multiplier == 1.5
        assert cfg.pct_low_threshold == 0.5
        assert cfg.pct_high_threshold == 2.0

    def test_frozen(self):
        cfg = ATRConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.period = 10  # type: ignore[misc]

    def test_custom_values(self):
        cfg = ATRConfig(period=10, average_period=15, volatile_multiplier=2.5,
                        elevated_multiplier=1.8, pct_low_threshold=0.3, pct_high_threshold=3.0)
        assert cfg.period == 10
        assert cfg.average_period == 15
        assert cfg.volatile_multiplier == 2.5
        assert cfg.elevated_multiplier == 1.8
        assert cfg.pct_low_threshold == 0.3
        assert cfg.pct_high_threshold == 3.0

    def test_from_database_success(self):
        mock_session = MagicMock()
        mock_rows = [
            MagicMock(parameter_name="atr_period", parameter_value="10", data_type="int"),
            MagicMock(parameter_name="atr_average_period", parameter_value="25", data_type="int"),
            MagicMock(parameter_name="atr_volatile_multiplier", parameter_value="2.5", data_type="float"),
            MagicMock(parameter_name="atr_elevated_multiplier", parameter_value="1.8", data_type="float"),
            MagicMock(parameter_name="atr_pct_low_threshold", parameter_value="0.3", data_type="float"),
            MagicMock(parameter_name="atr_pct_high_threshold", parameter_value="3.0", data_type="float"),
        ]
        mock_session.execute.return_value.fetchall.return_value = mock_rows

        cfg = ATRConfig.from_database(mock_session)
        assert cfg.period == 10
        assert cfg.average_period == 25
        assert cfg.volatile_multiplier == 2.5
        assert cfg.elevated_multiplier == 1.8
        assert cfg.pct_low_threshold == 0.3
        assert cfg.pct_high_threshold == 3.0

    def test_from_database_error_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB error")

        cfg = ATRConfig.from_database(mock_session)
        assert cfg.period == DEFAULT_ATR_PERIOD
        assert cfg.average_period == DEFAULT_ATR_AVERAGE_PERIOD

    def test_from_database_empty_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        cfg = ATRConfig.from_database(mock_session)
        assert cfg.period == DEFAULT_ATR_PERIOD

    def test_from_database_partial_rows(self):
        mock_session = MagicMock()
        mock_rows = [
            MagicMock(parameter_name="atr_period", parameter_value="10", data_type="int"),
        ]
        mock_session.execute.return_value.fetchall.return_value = mock_rows

        cfg = ATRConfig.from_database(mock_session)
        assert cfg.period == 10
        assert cfg.average_period == DEFAULT_ATR_AVERAGE_PERIOD
        assert cfg.volatile_multiplier == DEFAULT_ATR_VOLATILE_MULTIPLIER


# ===================================================================
# TestATRResult
# ===================================================================


class TestATRResult:
    def test_creation_with_values(self):
        result = ATRResult(
            symbol="RELIANCE", timeframe="15m",
            atr_value=5.0, atr_pct=1.5, atr_avg=4.0,
            atr_period=14, volatility_class="NORMAL", volatility_level="NORMAL",
        )
        assert result.symbol == "RELIANCE"
        assert result.atr_value == 5.0
        assert result.atr_pct == 1.5
        assert result.atr_avg == 4.0
        assert result.volatility_class == "NORMAL"
        assert result.volatility_level == "NORMAL"

    def test_creation_with_none(self):
        result = ATRResult(
            symbol="RELIANCE", timeframe="15m",
            atr_value=None, atr_pct=None, atr_avg=None,
            atr_period=14, volatility_class=None, volatility_level=None,
        )
        assert result.atr_value is None
        assert result.atr_pct is None
        assert result.atr_avg is None
        assert result.volatility_class is None
        assert result.volatility_level is None

    def test_frozen(self):
        result = ATRResult(
            symbol="RELIANCE", timeframe="15m",
            atr_value=5.0, atr_pct=1.5, atr_avg=4.0,
            atr_period=14, volatility_class="NORMAL", volatility_level="NORMAL",
        )
        with pytest.raises(AttributeError):
            result.atr_value = 10.0  # type: ignore[misc]


# ===================================================================
# TestCalculateATR
# ===================================================================


class TestCalculateATR:
    def test_empty_data(self):
        calc = ATRCalculator()
        result = calc.calculate_atr([], [], [], 14)
        assert result == []

    def test_insufficient_data(self):
        # Need period + 1 candles; with period=14, need 15 candles minimum
        calc = ATRCalculator()
        result = calc.calculate_atr([100.0] * 10, [90.0] * 10, [95.0] * 10, 14)
        assert result == []

    def test_exact_minimum_data(self):
        """period + 1 candles should produce exactly 1 ATR value."""
        calc = ATRCalculator()
        count = 15  # period=14 + 1
        highs = [100.0 + i * 0.5 for i in range(count)]
        lows = [98.0 + i * 0.5 for i in range(count)]
        closes = [99.0 + i * 0.5 for i in range(count)]
        result = calc.calculate_atr(highs, lows, closes, 14)
        assert len(result) == 1
        assert result[0] > 0

    def test_normal_trending_data(self):
        """Trending data should produce positive ATR values."""
        calc = ATRCalculator()
        count = 30
        highs = [100.0 + i * 2.0 for i in range(count)]
        lows = [95.0 + i * 2.0 for i in range(count)]
        closes = [98.0 + i * 2.0 for i in range(count)]
        result = calc.calculate_atr(highs, lows, closes, 14)
        assert len(result) > 0
        for val in result:
            assert val > 0

    def test_all_equal_prices(self):
        """All equal prices → TR = 0 for all bars → ATR = 0."""
        calc = ATRCalculator()
        count = 20
        highs = [100.0] * count
        lows = [100.0] * count
        closes = [100.0] * count
        result = calc.calculate_atr(highs, lows, closes, 14)
        assert len(result) > 0
        for val in result:
            assert val == 0.0

    def test_output_length(self):
        """Output length = len(data) - period."""
        calc = ATRCalculator()
        count = 30
        highs = [100.0 + i for i in range(count)]
        lows = [95.0 + i for i in range(count)]
        closes = [98.0 + i for i in range(count)]
        result = calc.calculate_atr(highs, lows, closes, 14)
        # TR has count-1 values, first ATR uses first 14 TR values → remaining = count-1-14
        # Total ATR values = 1 (first) + (count - 1 - 14) = count - 14
        assert len(result) == count - 14

    def test_values_non_negative(self):
        """ATR should never be negative."""
        calc = ATRCalculator()
        count = 40
        highs = [100.0 + i * 0.3 for i in range(count)]
        lows = [95.0 + i * 0.3 for i in range(count)]
        closes = [97.0 + i * 0.3 for i in range(count)]
        result = calc.calculate_atr(highs, lows, closes, 14)
        for val in result:
            assert val >= 0.0

    def test_known_values(self):
        """Verify ATR math with known data.

        5 candles, period=3:
        Candle 0: H=102, L=98, C=100
        Candle 1: H=104, L=99, C=103 → TR = max(5, 4, 1) = 5
        Candle 2: H=106, L=100, C=105 → TR = max(6, 3, 3) = 6
        Candle 3: H=103, L=97, C=99 → TR = max(6, 2, 8) = 8
        Candle 4: H=105, L=98, C=102 → TR = max(7, 6, 1) = 7

        First ATR (period=3) = mean(TR[0:3]) = (5 + 6 + 8) / 3 = 6.333...
        Next ATR = (6.333 * 2 + 7) / 3 = (12.666 + 7) / 3 = 19.666 / 3 = 6.555...
        """
        calc = ATRCalculator()
        highs = [102.0, 104.0, 106.0, 103.0, 105.0]
        lows = [98.0, 99.0, 100.0, 97.0, 98.0]
        closes = [100.0, 103.0, 105.0, 99.0, 102.0]
        result = calc.calculate_atr(highs, lows, closes, 3)
        assert len(result) == 2  # 5 - 3 = 2
        assert abs(result[0] - 19.0 / 3) < 0.001  # 6.333...
        assert abs(result[1] - (19.0 / 3 * 2 + 7) / 3) < 0.001  # 6.555...

    def test_mismatched_lengths(self):
        """Mismatched input lengths should return empty."""
        calc = ATRCalculator()
        result = calc.calculate_atr([100.0, 101.0], [95.0], [98.0, 99.0], 1)
        assert result == []

    def test_period_zero(self):
        calc = ATRCalculator()
        result = calc.calculate_atr([100.0] * 5, [95.0] * 5, [98.0] * 5, 0)
        assert result == []


# ===================================================================
# TestATRPercentage
# ===================================================================


class TestATRPercentage:
    def test_normal_calculation(self):
        calc = ATRCalculator()
        result = calc.calculate_atr_pct(5.0, 1000.0)
        assert result is not None
        assert abs(result - 0.5) < 0.001

    def test_zero_close_returns_none(self):
        calc = ATRCalculator()
        result = calc.calculate_atr_pct(5.0, 0.0)
        assert result is None

    def test_high_volatility(self):
        calc = ATRCalculator()
        result = calc.calculate_atr_pct(25.0, 1000.0)
        assert result is not None
        assert abs(result - 2.5) < 0.001

    def test_low_volatility(self):
        calc = ATRCalculator()
        result = calc.calculate_atr_pct(2.0, 1000.0)
        assert result is not None
        assert abs(result - 0.2) < 0.001


# ===================================================================
# TestATRAverage
# ===================================================================


class TestATRAverage:
    def test_normal_calculation(self):
        calc = ATRCalculator()
        atr_values = [5.0, 6.0, 7.0, 8.0, 9.0]
        result = calc.calculate_atr_average(atr_values, 5)
        assert result is not None
        assert abs(result - 7.0) < 0.001

    def test_insufficient_data(self):
        calc = ATRCalculator()
        atr_values = [5.0, 6.0]
        result = calc.calculate_atr_average(atr_values, 5)
        assert result is None

    def test_exact_window(self):
        calc = ATRCalculator()
        atr_values = [4.0, 5.0, 6.0]
        result = calc.calculate_atr_average(atr_values, 3)
        assert result is not None
        assert abs(result - 5.0) < 0.001

    def test_uses_last_n_values(self):
        calc = ATRCalculator()
        atr_values = [1.0, 2.0, 3.0, 10.0, 20.0, 30.0]
        result = calc.calculate_atr_average(atr_values, 3)
        assert result is not None
        assert abs(result - 20.0) < 0.001  # mean of last 3: 10, 20, 30


# ===================================================================
# TestVolatilityClassification
# ===================================================================


class TestVolatilityClassification:
    """Tests for both classify_by_percentage and classify_by_level."""

    # --- classify_by_percentage ---

    def test_pct_low(self):
        calc = ATRCalculator()
        assert calc.classify_by_percentage(0.3) == "LOW"

    def test_pct_normal(self):
        calc = ATRCalculator()
        assert calc.classify_by_percentage(1.0) == "NORMAL"

    def test_pct_high(self):
        calc = ATRCalculator()
        assert calc.classify_by_percentage(2.5) == "HIGH"

    def test_pct_boundary_low(self):
        """ATR% exactly at low threshold → NORMAL (>= low threshold)."""
        calc = ATRCalculator()
        assert calc.classify_by_percentage(0.5) == "NORMAL"

    def test_pct_boundary_high(self):
        """ATR% exactly at high threshold → NORMAL (<= high threshold)."""
        calc = ATRCalculator()
        assert calc.classify_by_percentage(2.0) == "NORMAL"

    def test_pct_just_below_low(self):
        calc = ATRCalculator()
        assert calc.classify_by_percentage(0.499) == "LOW"

    def test_pct_just_above_high(self):
        calc = ATRCalculator()
        assert calc.classify_by_percentage(2.001) == "HIGH"

    def test_pct_custom_thresholds(self):
        cfg = ATRConfig(pct_low_threshold=1.0, pct_high_threshold=3.0)
        calc = ATRCalculator(config=cfg)
        assert calc.classify_by_percentage(0.5) == "LOW"
        assert calc.classify_by_percentage(2.0) == "NORMAL"
        assert calc.classify_by_percentage(3.5) == "HIGH"

    # --- classify_by_level ---

    def test_level_normal(self):
        calc = ATRCalculator()
        assert calc.classify_by_level(5.0, 5.0) == "NORMAL"  # 1.0× avg

    def test_level_elevated(self):
        calc = ATRCalculator()
        assert calc.classify_by_level(8.0, 5.0) == "ELEVATED"  # 1.6× avg

    def test_level_high(self):
        calc = ATRCalculator()
        assert calc.classify_by_level(11.0, 5.0) == "HIGH"  # 2.2× avg

    def test_level_boundary_elevated(self):
        """ATR exactly at elevated multiplier × avg → ELEVATED."""
        calc = ATRCalculator()
        # elevated_multiplier = 1.5, avg = 10 → threshold = 15
        assert calc.classify_by_level(15.0, 10.0) == "ELEVATED"

    def test_level_boundary_high(self):
        """ATR exactly at volatile multiplier × avg → HIGH."""
        calc = ATRCalculator()
        # volatile_multiplier = 2.0, avg = 10 → threshold = 20
        assert calc.classify_by_level(20.0, 10.0) == "HIGH"

    def test_level_just_below_elevated(self):
        calc = ATRCalculator()
        assert calc.classify_by_level(14.9, 10.0) == "NORMAL"

    def test_level_custom_multipliers(self):
        cfg = ATRConfig(elevated_multiplier=1.2, volatile_multiplier=1.8)
        calc = ATRCalculator(config=cfg)
        assert calc.classify_by_level(11.0, 10.0) == "NORMAL"  # 1.1×
        assert calc.classify_by_level(15.0, 10.0) == "ELEVATED"  # 1.5×
        assert calc.classify_by_level(19.0, 10.0) == "HIGH"  # 1.9×

    def test_level_zero_avg_returns_normal(self):
        """Zero ATR average should return NORMAL, not HIGH (0 >= 0 bug guard)."""
        calc = ATRCalculator()
        assert calc.classify_by_level(0.0, 0.0) == "NORMAL"


# ===================================================================
# TestATRCalculateForSymbol
# ===================================================================


class TestATRCalculateForSymbol:
    def test_normal_result(self):
        calc = ATRCalculator()
        candles = _make_candle_sequence(40, base_high=105.0, base_low=95.0, base_close=100.0)
        result = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "15m"
        assert result.atr_value is not None
        assert result.atr_value > 0
        assert result.atr_pct is not None
        assert result.atr_pct > 0
        assert result.atr_avg is not None
        assert result.atr_avg > 0
        assert result.volatility_class is not None
        assert result.volatility_class in ("LOW", "NORMAL", "HIGH")
        assert result.volatility_level is not None
        assert result.volatility_level in ("NORMAL", "ELEVATED", "HIGH")

    def test_insufficient_data(self):
        calc = ATRCalculator()
        candles = _make_candle_sequence(5)
        result = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.atr_value is None
        assert result.atr_pct is None
        assert result.atr_avg is None
        assert result.volatility_class is None
        assert result.volatility_level is None

    def test_empty_candles(self):
        calc = ATRCalculator()
        result = calc.calculate_for_symbol("RELIANCE", "15m", [])
        assert result.atr_value is None
        assert result.atr_pct is None
        assert result.atr_avg is None
        assert result.volatility_class is None
        assert result.volatility_level is None

    def test_sufficient_for_atr_but_not_average(self):
        """Enough data for ATR but not for ATR average."""
        calc = ATRCalculator(config=ATRConfig(period=5, average_period=20))
        candles = _make_candle_sequence(15)  # gives 15 - 5 = 10 ATR values, < 20 avg period
        result = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.atr_value is not None
        assert result.atr_pct is not None
        assert result.volatility_class is not None
        assert result.atr_avg is None
        assert result.volatility_level is None

    def test_with_atr_average(self):
        """Enough data for both ATR and ATR average."""
        calc = ATRCalculator(config=ATRConfig(period=5, average_period=10))
        candles = _make_candle_sequence(25)  # gives 25 - 5 = 20 ATR values, >= 10 avg period
        result = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.atr_value is not None
        assert result.atr_avg is not None
        assert result.volatility_level is not None
        assert result.volatility_level in ("NORMAL", "ELEVATED", "HIGH")

    def test_high_volatility_classification_end_to_end(self):
        """Integration: high-range candles should produce HIGH volatility_class."""
        # ATR% > 2.0 means ATR > 2% of close. With close ~100, need ATR > 2.
        # Use wide H-L range (15 points) to ensure high ATR relative to close.
        base_ts = datetime(2026, 3, 8, 9, 15)
        candles = []
        for i in range(40):
            close = 100.0 + i * 0.1
            candles.append(_make_candle(
                high=close + 8.0,
                low=close - 8.0,
                close=close,
                timestamp=base_ts + timedelta(minutes=i * 5),
            ))
        calc = ATRCalculator(config=ATRConfig(period=5, average_period=10))
        result = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.atr_value is not None
        assert result.atr_pct is not None
        assert result.atr_pct > 2.0
        assert result.volatility_class == "HIGH"

    def test_zero_volatility_classification_end_to_end(self):
        """Integration: all-equal prices → ATR=0, class=LOW, level=NORMAL (not HIGH)."""
        base_ts = datetime(2026, 3, 8, 9, 15)
        candles = []
        for i in range(40):
            candles.append(_make_candle(
                high=100.0, low=100.0, close=100.0,
                timestamp=base_ts + timedelta(minutes=i * 5),
            ))
        calc = ATRCalculator(config=ATRConfig(period=5, average_period=10))
        result = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.atr_value is not None
        assert result.atr_value == 0.0
        assert result.atr_pct == 0.0
        assert result.volatility_class == "LOW"
        assert result.atr_avg is not None
        assert result.atr_avg == 0.0
        assert result.volatility_level == "NORMAL"


# ===================================================================
# TestATRCache
# ===================================================================


class TestATRCache:
    def test_cache_hit(self):
        calc = ATRCalculator()
        candles = _make_candle_sequence(30)
        result1 = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        result2 = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result1 is result2

    def test_clear_cache(self):
        calc = ATRCalculator()
        candles = _make_candle_sequence(30)
        result1 = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        calc.clear_cache()
        result2 = calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result1 is not result2
        assert result1.atr_value == result2.atr_value


# ===================================================================
# TestATRBatch
# ===================================================================


class TestATRBatch:
    def test_multiple_symbols(self):
        calc = ATRCalculator()
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(30, symbol="RELIANCE"),
                "TCS": _make_candle_sequence(30, symbol="TCS"),
            },
        }
        results = calc.calculate_batch(candle_groups)
        assert len(results) == 2
        symbols = {r.symbol for r in results}
        assert symbols == {"RELIANCE", "TCS"}

    def test_error_resilience(self):
        """One symbol failure should not crash the batch."""
        calc = ATRCalculator()
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(30, symbol="RELIANCE"),
                "BAD": "not_a_list",  # type: ignore[dict-item]
            },
        }
        results = calc.calculate_batch(candle_groups)
        assert len(results) == 1
        assert results[0].symbol == "RELIANCE"

    def test_empty_input(self):
        calc = ATRCalculator()
        results = calc.calculate_batch({})
        assert results == []

    def test_empty_candles_in_batch(self):
        calc = ATRCalculator()
        candle_groups = {
            "15m": {
                "RELIANCE": [],
            },
        }
        results = calc.calculate_batch(candle_groups)
        assert len(results) == 1
        assert results[0].atr_value is None

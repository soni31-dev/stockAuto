"""Tests for MACD calculation engine.

TDD tests for MACDConfig, MACDResult, and MACDCalculator.
"""

from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.pattern_detector import CandleData


# --- Helpers ---

def _make_candle_sequence(
    closes: list[float],
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
) -> list[CandleData]:
    candles = []
    for i, close in enumerate(closes):
        hour = 10 + (i * 5) // 60
        minute = (i * 5) % 60
        candles.append(CandleData(
            open=Decimal(str(close)),
            high=Decimal(str(close + 1)),
            low=Decimal(str(close - 1)),
            close=Decimal(str(close)),
            volume=100000,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=datetime(2026, 3, 8, hour, minute),
        ))
    return candles


# ================================
# MACDConfig Tests
# ================================

class TestMACDConfig:
    def test_defaults_returns_expected_values(self):
        from backend.core.indicators.macd_engine import (
            MACDConfig, DEFAULT_MACD_FAST, DEFAULT_MACD_SLOW, DEFAULT_MACD_SIGNAL,
        )

        config = MACDConfig.defaults()
        assert config.fast_period == DEFAULT_MACD_FAST
        assert config.slow_period == DEFAULT_MACD_SLOW
        assert config.signal_period == DEFAULT_MACD_SIGNAL
        assert config.fast_period == 12
        assert config.slow_period == 26
        assert config.signal_period == 9

    def test_frozen_immutability(self):
        from backend.core.indicators.macd_engine import MACDConfig

        config = MACDConfig.defaults()
        with pytest.raises(AttributeError):
            config.fast_period = 10

    def test_from_database_loads_values(self):
        from backend.core.indicators.macd_engine import MACDConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="macd_fast_period", parameter_value="10", data_type="int"),
            MagicMock(parameter_name="macd_slow_period", parameter_value="20", data_type="int"),
            MagicMock(parameter_name="macd_signal_period", parameter_value="7", data_type="int"),
        ]
        config = MACDConfig.from_database(mock_session)
        assert config.fast_period == 10
        assert config.slow_period == 20
        assert config.signal_period == 7

    def test_from_database_error_returns_defaults(self):
        from backend.core.indicators.macd_engine import MACDConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = MACDConfig.from_database(mock_session)
        assert config == MACDConfig.defaults()

    def test_from_database_empty_returns_defaults(self):
        from backend.core.indicators.macd_engine import MACDConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = MACDConfig.from_database(mock_session)
        assert config == MACDConfig.defaults()

    def test_from_database_partial_uses_defaults(self):
        from backend.core.indicators.macd_engine import MACDConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="macd_fast_period", parameter_value="10", data_type="int"),
        ]
        config = MACDConfig.from_database(mock_session)
        assert config.fast_period == 10  # from DB
        assert config.slow_period == 26  # default
        assert config.signal_period == 9  # default


# ================================
# MACDResult Tests
# ================================

class TestMACDResult:
    def test_creation_with_values(self):
        from backend.core.indicators.macd_engine import MACDResult

        result = MACDResult(
            symbol="RELIANCE", timeframe="5m",
            macd_line=1.5, signal_line=1.0, histogram=0.5,
            histogram_increasing=True,
        )
        assert result.histogram == 0.5
        assert result.histogram_increasing is True

    def test_creation_with_none(self):
        from backend.core.indicators.macd_engine import MACDResult

        result = MACDResult(
            symbol="RELIANCE", timeframe="5m",
            macd_line=None, signal_line=None, histogram=None,
            histogram_increasing=False,
        )
        assert result.macd_line is None

    def test_frozen_immutability(self):
        from backend.core.indicators.macd_engine import MACDResult

        result = MACDResult(
            symbol="RELIANCE", timeframe="5m",
            macd_line=1.5, signal_line=1.0, histogram=0.5,
            histogram_increasing=True,
        )
        with pytest.raises(AttributeError):
            result.histogram_increasing = False


# ================================
# MACDCalculator Tests
# ================================

class TestCalculateMACD:
    def test_sufficient_data_returns_values(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        # Need at least slow_period (26) + signal_period (9) - 1 = 34 closes
        closes = [100.0 + i * 0.5 for i in range(40)]
        macd_line, signal_line, histogram = calc.calculate_macd(
            closes, 12, 26, 9,
        )
        assert len(macd_line) > 0
        assert len(signal_line) > 0
        assert len(histogram) > 0
        assert len(macd_line) == len(signal_line) == len(histogram)

    def test_insufficient_data_returns_empty(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        closes = [100.0] * 10  # Too few for slow_period=26
        macd_line, signal_line, histogram = calc.calculate_macd(
            closes, 12, 26, 9,
        )
        assert macd_line == []
        assert signal_line == []
        assert histogram == []

    def test_rising_prices_positive_macd(self):
        """Steadily rising prices → fast EMA > slow EMA → positive MACD."""
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        closes = [100.0 + i * 2.0 for i in range(50)]
        macd_line, _, _ = calc.calculate_macd(closes, 12, 26, 9)
        assert macd_line[-1] > 0

    def test_exact_minimum_data(self):
        """slow_period + signal_period - 1 = 34 closes should produce results."""
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        closes = [100.0 + i * 0.5 for i in range(34)]
        macd_line, signal_line, histogram = calc.calculate_macd(
            closes, 12, 26, 9,
        )
        assert len(macd_line) >= 1
        assert len(signal_line) >= 1
        assert len(histogram) >= 1

    def test_one_below_minimum_returns_empty(self):
        """33 closes is not enough for 12/26/9 MACD."""
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        closes = [100.0 + i * 0.5 for i in range(33)]
        macd_line, signal_line, histogram = calc.calculate_macd(
            closes, 12, 26, 9,
        )
        assert macd_line == []
        assert signal_line == []
        assert histogram == []

    def test_single_histogram_point_not_increasing(self):
        """With exactly 1 histogram value, histogram_increasing is False."""
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        closes = [100.0 + i * 0.5 for i in range(34)]
        candles = _make_candle_sequence(closes)
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result.histogram is not None
        assert result.histogram_increasing is False

    def test_histogram_values(self):
        """Histogram = MACD line - Signal line."""
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        closes = [100.0 + i * 0.5 for i in range(50)]
        macd_line, signal_line, histogram = calc.calculate_macd(
            closes, 12, 26, 9,
        )
        for m, s, h in zip(macd_line, signal_line, histogram):
            assert h == pytest.approx(m - s)


class TestMACDCalculateForSymbol:
    def test_returns_macd_result(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        candles = _make_candle_sequence([100.0 + i * 0.5 for i in range(50)])
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result.symbol == "RELIANCE"
        assert result.macd_line is not None
        assert result.signal_line is not None
        assert result.histogram is not None

    def test_histogram_increasing_flag(self):
        """Accelerating prices → histogram should be increasing."""
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        # Accelerating rise: each increment gets bigger → fast EMA pulls away from slow
        closes = [100.0 + i * 0.1 for i in range(40)]
        closes.extend([closes[-1] + (i + 1) * 2.0 for i in range(10)])
        candles = _make_candle_sequence(closes)
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result.histogram_increasing is True

    def test_histogram_decreasing_flag(self):
        """Falling prices → histogram should be decreasing."""
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        closes = [200.0 - i * 2.0 for i in range(50)]
        candles = _make_candle_sequence(closes)
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result.histogram_increasing is False

    def test_insufficient_data_returns_none(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        candles = _make_candle_sequence([100.0] * 10)
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result.macd_line is None
        assert result.histogram is None
        assert result.histogram_increasing is False

    def test_empty_candles_returns_none(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        result = calc.calculate_for_symbol("RELIANCE", "5m", [])
        assert result.macd_line is None
        assert result.histogram is None
        assert result.histogram_increasing is False


class TestMACDCache:
    def test_cache_hit(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        candles = _make_candle_sequence([100.0 + i for i in range(50)])
        r1 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        r2 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert r1 is r2

    def test_clear_cache(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        candles = _make_candle_sequence([100.0 + i for i in range(50)])
        r1 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        calc.clear_cache()
        r2 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert r1 is not r2


class TestMACDBatch:
    def test_multiple_symbols(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        candle_groups = {
            "5m": {
                "RELIANCE": _make_candle_sequence([100.0 + i for i in range(50)], "RELIANCE"),
                "TCS": _make_candle_sequence([200.0 + i for i in range(50)], "TCS"),
            },
        }
        results = calc.calculate_batch(candle_groups)
        assert len(results) == 2

    def test_error_resilience(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        candle_groups = {
            "5m": {
                "RELIANCE": _make_candle_sequence([100.0 + i for i in range(50)], "RELIANCE"),
                "BAD": [],
            },
        }
        results = calc.calculate_batch(candle_groups)
        # Empty candles returns valid result with None values
        assert len(results) == 2
        bad_result = [r for r in results if r.symbol == "BAD"][0]
        assert bad_result.macd_line is None

    def test_empty_input(self):
        from backend.core.indicators.macd_engine import MACDCalculator

        calc = MACDCalculator()
        assert calc.calculate_batch({}) == []

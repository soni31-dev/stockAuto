"""Tests for RSI calculation engine.

TDD tests for RSIConfig, RSIResult, and RSICalculator.
"""

from datetime import datetime
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.pattern_detector import CandleData


# --- Helpers ---

def _make_candle(
    close: float,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
    timestamp: datetime | None = None,
) -> CandleData:
    return CandleData(
        open=Decimal(str(close)),
        high=Decimal(str(close + 1)),
        low=Decimal(str(close - 1)),
        close=Decimal(str(close)),
        volume=100000,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp or datetime(2026, 3, 8, 10, 0),
    )


def _make_candle_sequence(
    closes: list[float],
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
) -> list[CandleData]:
    candles = []
    for i, close in enumerate(closes):
        hour = 10 + (i * 5) // 60
        minute = (i * 5) % 60
        candles.append(_make_candle(
            close, symbol, timeframe,
            datetime(2026, 3, 8, hour, minute),
        ))
    return candles


# ================================
# RSIConfig Tests
# ================================

class TestRSIConfig:
    def test_defaults_returns_expected_values(self):
        from backend.core.indicators.rsi_engine import RSIConfig, DEFAULT_RSI_PERIOD

        config = RSIConfig.defaults()
        assert config.period == DEFAULT_RSI_PERIOD
        assert config.period == 14

    def test_frozen_immutability(self):
        from backend.core.indicators.rsi_engine import RSIConfig

        config = RSIConfig.defaults()
        with pytest.raises(AttributeError):
            config.period = 20

    def test_from_database_loads_values(self):
        from backend.core.indicators.rsi_engine import RSIConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="rsi_period", parameter_value="20", data_type="int"),
        ]
        config = RSIConfig.from_database(mock_session)
        assert config.period == 20

    def test_from_database_error_returns_defaults(self):
        from backend.core.indicators.rsi_engine import RSIConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = RSIConfig.from_database(mock_session)
        assert config == RSIConfig.defaults()

    def test_from_database_empty_result_returns_defaults(self):
        from backend.core.indicators.rsi_engine import RSIConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = RSIConfig.from_database(mock_session)
        assert config == RSIConfig.defaults()


# ================================
# RSIResult Tests
# ================================

class TestRSIResult:
    def test_creation_with_value(self):
        from backend.core.indicators.rsi_engine import RSIResult

        result = RSIResult(symbol="RELIANCE", timeframe="5m", rsi_value=55.0, rsi_period=14)
        assert result.rsi_value == 55.0
        assert result.rsi_period == 14

    def test_creation_with_none(self):
        from backend.core.indicators.rsi_engine import RSIResult

        result = RSIResult(symbol="RELIANCE", timeframe="5m", rsi_value=None, rsi_period=14)
        assert result.rsi_value is None

    def test_frozen_immutability(self):
        from backend.core.indicators.rsi_engine import RSIResult

        result = RSIResult(symbol="RELIANCE", timeframe="5m", rsi_value=55.0, rsi_period=14)
        with pytest.raises(AttributeError):
            result.rsi_value = 60.0


# ================================
# RSICalculator Tests
# ================================

class TestCalculateRSI:
    def test_equal_gains_losses_gives_50(self):
        """Alternating +1/-1 changes should give RSI ≈ 50."""
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        # 15 closes: alternating up/down gives equal avg gain/loss
        closes = [100.0]
        for i in range(14):
            if i % 2 == 0:
                closes.append(closes[-1] + 1.0)
            else:
                closes.append(closes[-1] - 1.0)
        result = calc.calculate_rsi(closes, 14)
        assert len(result) >= 1
        assert result[0] == pytest.approx(50.0, abs=1.0)

    def test_all_gains_gives_100(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        closes = [float(i) for i in range(10, 26)]  # 16 values, all rising
        result = calc.calculate_rsi(closes, 14)
        assert len(result) >= 1
        assert result[0] == 100.0

    def test_all_losses_gives_0(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        closes = [float(i) for i in range(25, 9, -1)]  # 16 values, all falling
        result = calc.calculate_rsi(closes, 14)
        assert len(result) >= 1
        assert result[0] == 0.0

    def test_insufficient_data_returns_empty(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        # Need period+1 closes (15 for period=14), only provide 14
        assert calc.calculate_rsi([100.0] * 14, 14) == []

    def test_exact_minimum_data(self):
        """period+1 closes should return exactly 1 RSI value."""
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        closes = [float(i) for i in range(15)]  # 15 values for period=14
        result = calc.calculate_rsi(closes, 14)
        assert len(result) == 1

    def test_period_zero_returns_empty(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        assert calc.calculate_rsi([10.0, 11.0, 12.0], 0) == []

    def test_negative_period_returns_empty(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        assert calc.calculate_rsi([10.0, 11.0], -1) == []

    def test_output_length(self):
        """Output length = len(closes) - period."""
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        closes = [100.0 + i for i in range(30)]
        result = calc.calculate_rsi(closes, 14)
        assert len(result) == 16  # 30 - 14 = 16

    def test_rsi_values_in_range_0_100(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        closes = [100.0 + (i % 5) * 0.5 - 1.0 for i in range(30)]
        result = calc.calculate_rsi(closes, 14)
        for val in result:
            assert 0.0 <= val <= 100.0


class TestRSICalculateForSymbol:
    def test_returns_rsi_result(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        closes = [100.0 + i for i in range(20)]
        candles = _make_candle_sequence(closes)
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "5m"
        assert result.rsi_value is not None
        assert result.rsi_period == 14

    def test_insufficient_data_returns_none_rsi(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        candles = _make_candle_sequence([100.0] * 10)
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result.rsi_value is None

    def test_empty_candles_returns_none(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        result = calc.calculate_for_symbol("RELIANCE", "5m", [])
        assert result.rsi_value is None


class TestRSICache:
    def test_cache_hit(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        candles = _make_candle_sequence([100.0 + i for i in range(20)])
        r1 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        r2 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert r1 is r2

    def test_clear_cache(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        candles = _make_candle_sequence([100.0 + i for i in range(20)])
        r1 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        calc.clear_cache()
        r2 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert r1 is not r2


class TestRSIBatch:
    def test_multiple_symbols(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        candle_groups = {
            "5m": {
                "RELIANCE": _make_candle_sequence([100.0 + i for i in range(20)], "RELIANCE", "5m"),
                "TCS": _make_candle_sequence([200.0 + i for i in range(20)], "TCS", "5m"),
            },
        }
        results = calc.calculate_batch(candle_groups)
        assert len(results) == 2

    def test_error_resilience(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        candle_groups = {
            "5m": {
                "RELIANCE": _make_candle_sequence([100.0 + i for i in range(20)], "RELIANCE", "5m"),
                "BAD": [],
            },
        }
        results = calc.calculate_batch(candle_groups)
        # Empty candles returns valid result with None rsi_value
        assert len(results) == 2
        bad_result = [r for r in results if r.symbol == "BAD"][0]
        assert bad_result.rsi_value is None

    def test_empty_input(self):
        from backend.core.indicators.rsi_engine import RSICalculator

        calc = RSICalculator()
        assert calc.calculate_batch({}) == []

"""Tests for timeframe-specific EMA configuration and calculation.

TDD tests for EMAConfig, EMAResult, and EMACalculator.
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
    """Create a sequence of candles with incrementing timestamps."""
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
# EMAConfig Tests
# ================================

class TestEMAConfig:
    def test_defaults_returns_expected_values(self):
        from backend.core.indicators.ema_engine import (
            DEFAULT_EMA_PERIODS,
            EMAConfig,
        )

        config = EMAConfig.defaults()
        assert config.periods == DEFAULT_EMA_PERIODS
        assert config.periods == (("5m", (20, 50)), ("15m", (13, 26)), ("1h", (9, 21)))

    def test_frozen_immutability(self):
        from backend.core.indicators.ema_engine import EMAConfig

        config = EMAConfig.defaults()
        with pytest.raises(AttributeError):
            config.periods = (("1m", (5, 10)),)

    def test_get_periods_known_timeframes(self):
        from backend.core.indicators.ema_engine import EMAConfig

        config = EMAConfig.defaults()
        assert config.get_periods("5m") == (20, 50)
        assert config.get_periods("15m") == (13, 26)
        assert config.get_periods("1h") == (9, 21)

    def test_get_periods_unknown_timeframe_returns_zero(self):
        from backend.core.indicators.ema_engine import EMAConfig

        config = EMAConfig.defaults()
        assert config.get_periods("1m") == (0, 0)
        assert config.get_periods("unknown") == (0, 0)

    def test_custom_config(self):
        from backend.core.indicators.ema_engine import EMAConfig

        config = EMAConfig(periods=(("1d", (10, 30)),))
        assert config.get_periods("1d") == (10, 30)

    def test_from_database_loads_values(self):
        from backend.core.indicators.ema_engine import EMAConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="ema_5m_fast", parameter_value="25", data_type="int"),
            MagicMock(parameter_name="ema_5m_slow", parameter_value="60", data_type="int"),
            MagicMock(parameter_name="ema_15m_fast", parameter_value="15", data_type="int"),
            MagicMock(parameter_name="ema_15m_slow", parameter_value="30", data_type="int"),
            MagicMock(parameter_name="ema_1h_fast", parameter_value="12", data_type="int"),
            MagicMock(parameter_name="ema_1h_slow", parameter_value="24", data_type="int"),
        ]
        config = EMAConfig.from_database(mock_session)
        assert config.get_periods("5m") == (25, 60)
        assert config.get_periods("15m") == (15, 30)
        assert config.get_periods("1h") == (12, 24)
        # Verify ordering matches default (5m, 15m, 1h) not alphabetical (1h, 15m, 5m)
        assert config.periods[0][0] == "5m"
        assert config.periods[1][0] == "15m"
        assert config.periods[2][0] == "1h"

    def test_from_database_error_returns_defaults(self):
        from backend.core.indicators.ema_engine import EMAConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = EMAConfig.from_database(mock_session)
        assert config == EMAConfig.defaults()

    def test_from_database_empty_result_returns_defaults(self):
        from backend.core.indicators.ema_engine import EMAConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = EMAConfig.from_database(mock_session)
        assert config == EMAConfig.defaults()

    def test_from_database_partial_results_uses_defaults_for_missing(self):
        from backend.core.indicators.ema_engine import EMAConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="ema_5m_fast", parameter_value="25", data_type="int"),
            MagicMock(parameter_name="ema_5m_slow", parameter_value="60", data_type="int"),
        ]
        config = EMAConfig.from_database(mock_session)
        assert config.get_periods("5m") == (25, 60)   # from DB
        assert config.get_periods("15m") == (13, 26)   # default
        assert config.get_periods("1h") == (9, 21)     # default


# ================================
# EMAResult Tests
# ================================

class TestEMAResult:
    def test_creation_with_values(self):
        from backend.core.indicators.ema_engine import EMAResult

        result = EMAResult(
            symbol="RELIANCE",
            timeframe="5m",
            fast_ema=123.45,
            slow_ema=120.30,
            fast_period=20,
            slow_period=50,
            price_above_fast=True,
            price_above_slow=True,
        )
        assert result.symbol == "RELIANCE"
        assert result.fast_ema == 123.45
        assert result.slow_ema == 120.30
        assert result.price_above_fast is True
        assert result.price_above_slow is True

    def test_creation_with_none(self):
        from backend.core.indicators.ema_engine import EMAResult

        result = EMAResult(
            symbol="RELIANCE",
            timeframe="5m",
            fast_ema=None,
            slow_ema=None,
            fast_period=20,
            slow_period=50,
            price_above_fast=False,
            price_above_slow=False,
        )
        assert result.fast_ema is None
        assert result.slow_ema is None

    def test_frozen_immutability(self):
        from backend.core.indicators.ema_engine import EMAResult

        result = EMAResult(
            symbol="RELIANCE", timeframe="5m",
            fast_ema=100.0, slow_ema=99.0,
            fast_period=20, slow_period=50,
            price_above_fast=True, price_above_slow=True,
        )
        with pytest.raises(AttributeError):
            result.fast_ema = 200.0
        with pytest.raises(AttributeError):
            result.price_above_fast = False


# ================================
# EMACalculator Tests
# ================================

class TestEMACalculatorInit:
    def test_default_config(self):
        from backend.core.indicators.ema_engine import EMACalculator, EMAConfig

        calc = EMACalculator()
        assert calc.config == EMAConfig.defaults()

    def test_custom_config(self):
        from backend.core.indicators.ema_engine import EMACalculator, EMAConfig

        config = EMAConfig(periods=(("1h", (10, 30)),))
        calc = EMACalculator(config=config)
        assert calc.config == config


class TestCalculateEMA:
    """Test the core EMA calculation with hand-verified values."""

    def test_known_values_5_period(self):
        """Hand-calculated 5-period EMA verification."""
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0]
        result = calc.calculate_ema(closes, 5)

        # SMA seed = (10+11+12+13+14) / 5 = 12.0
        # multiplier = 2/6 = 0.33333...
        # EMA[0] = 12.0
        # EMA[1] = (15 - 12.0) * 0.33333 + 12.0 = 13.0
        # EMA[2] = (16 - 13.0) * 0.33333 + 13.0 = 14.0
        assert len(result) == 3
        assert result[0] == pytest.approx(12.0)
        assert result[1] == pytest.approx(13.0)
        assert result[2] == pytest.approx(14.0)

    def test_insufficient_data_returns_empty(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        assert calc.calculate_ema([10.0, 11.0], 5) == []

    def test_exact_period_length_returns_sma_only(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        result = calc.calculate_ema([10.0, 11.0, 12.0], 3)
        assert len(result) == 1
        assert result[0] == pytest.approx(11.0)  # SMA = (10+11+12)/3

    def test_period_one_returns_all_closes(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [10.0, 15.0, 20.0]
        result = calc.calculate_ema(closes, 1)
        # period=1: SMA seed = first close, multiplier = 2/2 = 1.0
        # Each subsequent value = (close - prev) * 1.0 + prev = close
        assert len(result) == 3
        assert result == pytest.approx(closes)

    def test_period_zero_returns_empty(self):
        """period=0 should return empty list, not ZeroDivisionError."""
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        assert calc.calculate_ema([10.0, 11.0, 12.0], 0) == []

    def test_negative_period_returns_empty(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        assert calc.calculate_ema([10.0, 11.0], -1) == []

    def test_large_dataset_correct_length(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [float(i) for i in range(100)]
        result = calc.calculate_ema(closes, 20)
        # Output length = len(closes) - period + 1 = 81
        assert len(result) == 81


class TestCalculateForSymbol:
    """Test per-symbol EMA calculation with real CandleData."""

    def test_5m_with_enough_data(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        # Need at least 50 candles for slow EMA (period=50)
        closes = [100.0 + i * 0.5 for i in range(55)]
        candles = _make_candle_sequence(closes, "RELIANCE", "5m")
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)

        assert result.symbol == "RELIANCE"
        assert result.timeframe == "5m"
        assert result.fast_period == 20
        assert result.slow_period == 50
        assert result.fast_ema is not None
        assert result.slow_ema is not None

    def test_insufficient_data_for_slow_ema(self):
        """Enough for fast (20) but not slow (50)."""
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [100.0 + i for i in range(25)]  # 25 candles: enough for 20, not 50
        candles = _make_candle_sequence(closes, "RELIANCE", "5m")
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)

        assert result.fast_ema is not None
        assert result.slow_ema is None

    def test_insufficient_data_for_both(self):
        """Not enough data for either EMA."""
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [100.0, 101.0, 102.0]  # 3 candles: not enough for 20 or 50
        candles = _make_candle_sequence(closes, "RELIANCE", "5m")
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)

        assert result.fast_ema is None
        assert result.slow_ema is None

    def test_price_above_both_emas(self):
        """Rising prices → price above both EMAs."""
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        # Steadily rising prices — last close will be above both EMAs
        closes = [100.0 + i * 2.0 for i in range(55)]
        candles = _make_candle_sequence(closes, "RELIANCE", "5m")
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)

        assert result.price_above_fast is True
        assert result.price_above_slow is True

    def test_price_below_both_emas(self):
        """Falling prices → price below both EMAs."""
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        # Steadily falling prices — last close will be below both EMAs
        closes = [200.0 - i * 2.0 for i in range(55)]
        candles = _make_candle_sequence(closes, "RELIANCE", "5m")
        result = calc.calculate_for_symbol("RELIANCE", "5m", candles)

        assert result.price_above_fast is False
        assert result.price_above_slow is False

    def test_15m_uses_correct_periods(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [100.0 + i for i in range(30)]
        candles = _make_candle_sequence(closes, "RELIANCE", "15m")
        result = calc.calculate_for_symbol("RELIANCE", "15m", candles)

        assert result.fast_period == 13
        assert result.slow_period == 26
        assert result.fast_ema is not None
        assert result.slow_ema is not None

    def test_1h_uses_correct_periods(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [100.0 + i for i in range(25)]
        candles = _make_candle_sequence(closes, "RELIANCE", "1h")
        result = calc.calculate_for_symbol("RELIANCE", "1h", candles)

        assert result.fast_period == 9
        assert result.slow_period == 21
        assert result.fast_ema is not None
        assert result.slow_ema is not None


class TestEMACache:
    """Test internal caching of EMA results."""

    def test_cache_hit_returns_same_result(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [100.0 + i for i in range(55)]
        candles = _make_candle_sequence(closes, "RELIANCE", "5m")

        result1 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        result2 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result1 is result2  # Same object from cache

    def test_different_timestamp_recalculates(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes1 = [100.0 + i for i in range(55)]
        candles1 = _make_candle_sequence(closes1, "RELIANCE", "5m")

        closes2 = [200.0 + i for i in range(55)]
        candles2 = []
        for i, close in enumerate(closes2):
            hour = 11 + (i * 5) // 60  # Different timestamps
            minute = (i * 5) % 60
            candles2.append(_make_candle(
                close, "RELIANCE", "5m",
                datetime(2026, 3, 8, hour, minute),
            ))

        result1 = calc.calculate_for_symbol("RELIANCE", "5m", candles1)
        result2 = calc.calculate_for_symbol("RELIANCE", "5m", candles2)
        assert result1 is not result2
        assert result1.fast_ema != result2.fast_ema

    def test_clear_cache(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        closes = [100.0 + i for i in range(55)]
        candles = _make_candle_sequence(closes, "RELIANCE", "5m")

        result1 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        calc.clear_cache()
        result2 = calc.calculate_for_symbol("RELIANCE", "5m", candles)
        assert result1 is not result2  # Recalculated after cache clear
        assert result1.fast_ema == result2.fast_ema  # Same values though


class TestCalculateBatch:
    """Test batch EMA calculation."""

    def test_multiple_timeframes_and_symbols(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        candle_groups = {
            "5m": {
                "RELIANCE": _make_candle_sequence(
                    [100.0 + i for i in range(55)], "RELIANCE", "5m"
                ),
            },
            "15m": {
                "TCS": _make_candle_sequence(
                    [200.0 + i for i in range(30)], "TCS", "15m"
                ),
            },
        }
        results = calc.calculate_batch(candle_groups)
        assert len(results) == 2
        symbols = {r.symbol for r in results}
        assert symbols == {"RELIANCE", "TCS"}

    def test_empty_input_returns_empty(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        results = calc.calculate_batch({})
        assert results == []

    def test_error_in_one_symbol_does_not_crash_others(self):
        from backend.core.indicators.ema_engine import EMACalculator

        calc = EMACalculator()
        candle_groups = {
            "5m": {
                "RELIANCE": _make_candle_sequence(
                    [100.0 + i for i in range(55)], "RELIANCE", "5m"
                ),
                "BAD": [],  # Empty candles — will cause error
                "TCS": _make_candle_sequence(
                    [200.0 + i for i in range(55)], "TCS", "5m"
                ),
            },
        }
        results = calc.calculate_batch(candle_groups)
        symbols = {r.symbol for r in results}
        assert "RELIANCE" in symbols
        assert "TCS" in symbols

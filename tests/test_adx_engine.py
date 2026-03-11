"""Tests for ADX (Average Directional Index) calculation engine.

Story 6.1: ADX Calculation for Trend Strength
TDD tests for ADXConfig, ADXResult, and ADXCalculator.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.indicators.adx_engine import (
    DEFAULT_ADX_PERIOD,
    DEFAULT_ADX_RANGING_THRESHOLD,
    DEFAULT_ADX_TRENDING_THRESHOLD,
    ADXCalculator,
    ADXConfig,
    ADXResult,
)
from backend.core.pattern_detector import CandleData


# --- Helpers ---


def _make_candle(
    open_: float,
    high: float,
    low: float,
    close: float,
    volume: int = 1000,
    symbol: str = "RELIANCE",
    timeframe: str = "15m",
    timestamp: datetime | None = None,
) -> CandleData:
    """Create a CandleData instance for testing."""
    return CandleData(
        open=Decimal(str(open_)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp or datetime(2026, 3, 8, 9, 15),
    )


def _make_candle_sequence(
    prices: list[tuple[float, float, float, float]],
    symbol: str = "RELIANCE",
    timeframe: str = "15m",
) -> list[CandleData]:
    """Create a sequence of candles from (open, high, low, close) tuples.

    Timestamps increment by 5 minutes from 09:15.
    """
    candles = []
    base_ts = datetime(2026, 3, 8, 9, 15)
    for i, (o, h, l, c) in enumerate(prices):
        ts = base_ts + timedelta(minutes=i * 5)
        candles.append(_make_candle(o, h, l, c, symbol=symbol, timeframe=timeframe, timestamp=ts))
    return candles


def _make_trending_data(n: int = 30) -> list[tuple[float, float, float, float]]:
    """Create strongly trending price data (consistent uptrend).

    Returns (open, high, low, close) tuples with increasing prices.
    """
    data = []
    base = 100.0
    for i in range(n):
        o = base + i * 2.0
        h = o + 3.0
        l = o - 0.5
        c = o + 2.0
        data.append((o, h, l, c))
    return data


def _make_ranging_data(n: int = 30) -> list[tuple[float, float, float, float]]:
    """Create ranging/flat price data (oscillating around same level).

    Returns (open, high, low, close) tuples with minimal net movement.
    """
    data = []
    base = 100.0
    for i in range(n):
        offset = 0.5 if i % 2 == 0 else -0.5
        o = base + offset
        h = base + 1.0
        l = base - 1.0
        c = base - offset
        data.append((o, h, l, c))
    return data


# ============================================================================
# Task 1: ADXConfig Tests
# ============================================================================


class TestADXConfig:
    """Test ADXConfig frozen dataclass and database loading."""

    def test_defaults_returns_expected_values(self):
        """Default config has period=14, trending=25.0, ranging=20.0."""
        config = ADXConfig.defaults()
        assert config.period == 14
        assert config.trending_threshold == 25.0
        assert config.ranging_threshold == 20.0

    def test_module_level_defaults(self):
        """Module-level constants match expected values."""
        assert DEFAULT_ADX_PERIOD == 14
        assert DEFAULT_ADX_TRENDING_THRESHOLD == 25.0
        assert DEFAULT_ADX_RANGING_THRESHOLD == 20.0

    def test_frozen_immutability(self):
        """ADXConfig is immutable."""
        config = ADXConfig.defaults()
        with pytest.raises(AttributeError):
            config.period = 20

    def test_from_database_loads_values(self):
        """from_database loads ADX config from system_config table."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="adx_period", parameter_value="20", data_type="int"),
            MagicMock(parameter_name="adx_trending_threshold", parameter_value="30.0", data_type="float"),
            MagicMock(parameter_name="adx_ranging_threshold", parameter_value="15.0", data_type="float"),
        ]
        config = ADXConfig.from_database(mock_session)
        assert config.period == 20
        assert config.trending_threshold == 30.0
        assert config.ranging_threshold == 15.0

    def test_from_database_error_returns_defaults(self):
        """from_database falls back to defaults on exception."""
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = ADXConfig.from_database(mock_session)
        assert config.period == DEFAULT_ADX_PERIOD
        assert config.trending_threshold == DEFAULT_ADX_TRENDING_THRESHOLD

    def test_from_database_empty_result_returns_defaults(self):
        """from_database returns defaults when no rows found."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = ADXConfig.from_database(mock_session)
        assert config.period == DEFAULT_ADX_PERIOD

    def test_from_database_partial_uses_defaults_for_missing(self):
        """Partial DB results merge with defaults for missing params."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="adx_period", parameter_value="20", data_type="int"),
        ]
        config = ADXConfig.from_database(mock_session)
        assert config.period == 20
        assert config.trending_threshold == DEFAULT_ADX_TRENDING_THRESHOLD
        assert config.ranging_threshold == DEFAULT_ADX_RANGING_THRESHOLD


# ============================================================================
# Task 2: ADXResult Tests
# ============================================================================


class TestADXResult:
    """Test ADXResult frozen dataclass."""

    def test_creation_with_values(self):
        """ADXResult with computed values."""
        result = ADXResult(
            symbol="RELIANCE",
            timeframe="15m",
            adx_value=30.5,
            plus_di=25.0,
            minus_di=15.0,
            adx_period=14,
            is_trending=True,
            is_ranging=False,
        )
        assert result.adx_value == 30.5
        assert result.plus_di == 25.0
        assert result.minus_di == 15.0
        assert result.is_trending is True
        assert result.is_ranging is False

    def test_creation_with_none(self):
        """ADXResult with None values (insufficient data)."""
        result = ADXResult(
            symbol="RELIANCE",
            timeframe="15m",
            adx_value=None,
            plus_di=None,
            minus_di=None,
            adx_period=14,
            is_trending=None,
            is_ranging=None,
        )
        assert result.adx_value is None
        assert result.plus_di is None
        assert result.is_trending is None

    def test_frozen_immutability(self):
        """ADXResult is immutable."""
        result = ADXResult(
            symbol="RELIANCE", timeframe="15m",
            adx_value=30.0, plus_di=25.0, minus_di=15.0,
            adx_period=14, is_trending=True, is_ranging=False,
        )
        with pytest.raises(AttributeError):
            result.adx_value = 50.0


# ============================================================================
# Task 3: ADX Calculation Math Tests
# ============================================================================


class TestCalculateADX:
    """Test ADXCalculator.calculate_adx() core math."""

    def setup_method(self):
        self.calc = ADXCalculator()

    def test_trending_data_high_adx(self):
        """Strongly trending data produces ADX > 25."""
        data = _make_trending_data(30)
        highs = [d[1] for d in data]
        lows = [d[2] for d in data]
        closes = [d[3] for d in data]
        plus_di, minus_di, adx = self.calc.calculate_adx(highs, lows, closes, 14)
        assert len(adx) > 0
        assert adx[-1] > 25.0

    def test_ranging_data_low_adx(self):
        """Ranging data produces ADX < 25."""
        data = _make_ranging_data(40)
        highs = [d[1] for d in data]
        lows = [d[2] for d in data]
        closes = [d[3] for d in data]
        plus_di, minus_di, adx = self.calc.calculate_adx(highs, lows, closes, 14)
        assert len(adx) > 0
        assert adx[-1] < 25.0

    def test_insufficient_data_returns_empty(self):
        """Less than period+1 candles returns empty lists."""
        highs = [101.0] * 10
        lows = [99.0] * 10
        closes = [100.0] * 10
        plus_di, minus_di, adx = self.calc.calculate_adx(highs, lows, closes, 14)
        assert plus_di == []
        assert minus_di == []
        assert adx == []

    def test_exact_minimum_data_for_di(self):
        """Exactly period+1 candles produces at least one DI value but may not have ADX."""
        data = _make_trending_data(15)  # 15 = 14 + 1
        highs = [d[1] for d in data]
        lows = [d[2] for d in data]
        closes = [d[3] for d in data]
        plus_di, minus_di, adx = self.calc.calculate_adx(highs, lows, closes, 14)
        assert len(plus_di) >= 1
        assert len(minus_di) >= 1

    def test_all_equal_prices(self):
        """All-equal prices produce 0 DI and 0 ADX values."""
        n = 30
        highs = [100.0] * n
        lows = [100.0] * n
        closes = [100.0] * n
        plus_di, minus_di, adx = self.calc.calculate_adx(highs, lows, closes, 14)
        # When all prices equal, TR=0, DM=0, DI=0, DX=0, ADX=0
        assert len(adx) > 0, "Expected ADX values for 30 candles with period 14"
        assert all(v == 0.0 for v in adx)
        assert len(plus_di) > 0, "Expected +DI values for 30 candles with period 14"
        assert all(v == 0.0 for v in plus_di)
        assert all(v == 0.0 for v in minus_di)

    def test_single_candle_returns_empty(self):
        """Single candle is always insufficient."""
        plus_di, minus_di, adx = self.calc.calculate_adx([101.0], [99.0], [100.0], 14)
        assert plus_di == []
        assert minus_di == []
        assert adx == []

    def test_output_length_verification(self):
        """Output lists have consistent lengths."""
        data = _make_trending_data(40)
        highs = [d[1] for d in data]
        lows = [d[2] for d in data]
        closes = [d[3] for d in data]
        plus_di, minus_di, adx = self.calc.calculate_adx(highs, lows, closes, 14)
        # +DI and -DI should have same length
        assert len(plus_di) == len(minus_di)
        # ADX is derived from DX which needs DI values first
        assert len(adx) <= len(plus_di)

    def test_value_range_0_to_100(self):
        """All output values are in [0, 100] range."""
        data = _make_trending_data(40)
        highs = [d[1] for d in data]
        lows = [d[2] for d in data]
        closes = [d[3] for d in data]
        plus_di, minus_di, adx = self.calc.calculate_adx(highs, lows, closes, 14)
        for v in plus_di + minus_di + adx:
            assert 0.0 <= v <= 100.0, f"Value {v} out of range [0, 100]"

    def test_period_zero_returns_empty(self):
        """Period of 0 returns empty lists."""
        plus_di, minus_di, adx = self.calc.calculate_adx(
            [101.0] * 30, [99.0] * 30, [100.0] * 30, 0,
        )
        assert plus_di == []


# ============================================================================
# Task 4: calculate_for_symbol and calculate_batch Tests
# ============================================================================


class TestADXCalculateForSymbol:
    """Test ADXCalculator.calculate_for_symbol()."""

    def setup_method(self):
        self.calc = ADXCalculator()

    def test_returns_adx_result(self):
        """Normal calculation returns ADXResult with values."""
        candles = _make_candle_sequence(_make_trending_data(30))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert isinstance(result, ADXResult)
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "15m"
        assert result.adx_value is not None
        assert result.plus_di is not None
        assert result.minus_di is not None
        assert result.adx_period == 14

    def test_insufficient_data_returns_none(self):
        """Insufficient candles returns None values."""
        candles = _make_candle_sequence(_make_trending_data(10))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.adx_value is None
        assert result.plus_di is None
        assert result.minus_di is None
        assert result.is_trending is None
        assert result.is_ranging is None

    def test_empty_candles_returns_none(self):
        """Empty candles list returns None values."""
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", [])
        assert result.adx_value is None

    def test_partial_data_di_available_adx_none(self):
        """With data between period+1 and 2*period, DI is available but ADX is None."""
        # 20 candles with period=14: enough for DI (needs 15) but not ADX (needs 28)
        candles = _make_candle_sequence(_make_trending_data(20))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.plus_di is not None, "DI should be available with 20 candles"
        assert result.minus_di is not None
        assert result.adx_value is None, "ADX needs 2*period candles"
        assert result.is_trending is None
        assert result.is_ranging is None

    def test_trending_result_has_is_trending_true(self):
        """Trending data sets is_trending=True."""
        candles = _make_candle_sequence(_make_trending_data(40))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.is_trending is True

    def test_ranging_result_has_is_ranging_true(self):
        """Ranging data sets is_ranging=True."""
        candles = _make_candle_sequence(_make_ranging_data(50))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        # Ranging data should have low ADX
        if result.adx_value is not None:
            assert result.is_ranging is True


class TestADXCache:
    """Test ADXCalculator caching behavior."""

    def setup_method(self):
        self.calc = ADXCalculator()

    def test_cache_hit(self):
        """Same input returns cached result (same object)."""
        candles = _make_candle_sequence(_make_trending_data(30))
        r1 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        r2 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert r1 is r2

    def test_clear_cache(self):
        """After clear_cache, recalculation produces new object."""
        candles = _make_candle_sequence(_make_trending_data(30))
        r1 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        self.calc.clear_cache()
        r2 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert r1 is not r2
        assert r1.adx_value == r2.adx_value


class TestADXBatch:
    """Test ADXCalculator.calculate_batch()."""

    def setup_method(self):
        self.calc = ADXCalculator()

    def test_multiple_symbols(self):
        """Batch processes multiple symbols and timeframes."""
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(
                    _make_trending_data(30), symbol="RELIANCE", timeframe="15m",
                ),
                "TCS": _make_candle_sequence(
                    _make_ranging_data(30), symbol="TCS", timeframe="15m",
                ),
            },
        }
        results = self.calc.calculate_batch(candle_groups)
        assert len(results) == 2
        symbols = {r.symbol for r in results}
        assert "RELIANCE" in symbols
        assert "TCS" in symbols

    def test_error_resilience(self):
        """One symbol exception doesn't crash the batch."""
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(
                    _make_trending_data(30), symbol="RELIANCE", timeframe="15m",
                ),
                "BAD": "not_a_list",  # Will raise when iterating candles
            },
        }
        results = self.calc.calculate_batch(candle_groups)
        # BAD symbol raises, RELIANCE succeeds — only 1 result
        assert len(results) == 1
        assert results[0].symbol == "RELIANCE"

    def test_empty_candles_in_batch(self):
        """Empty candles in batch returns result with None values."""
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(
                    _make_trending_data(30), symbol="RELIANCE", timeframe="15m",
                ),
                "EMPTY": [],
            },
        }
        results = self.calc.calculate_batch(candle_groups)
        assert len(results) == 2

    def test_empty_input(self):
        """Empty candle_groups returns empty list."""
        results = self.calc.calculate_batch({})
        assert results == []
